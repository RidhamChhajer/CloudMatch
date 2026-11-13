"""One coordinator: immutable plans, explicit approval, bounded parts and safe attempts."""
import hashlib
import hmac
import json
from uuid import uuid4
from pydantic import ValidationError
from sqlalchemy import select
from .core import BrokerError
from .database import Task, Plan, Part, Attempt, Asset, TaskAsset, AuditEvent, serialize, now, coordinator_health
from .schemas import TaskSubmission, WorkflowGraph, WorkloadInput
from .planner import build_workflow_plans, rank_workflow_plans
from .operations import templates
from .analysis import load_programs, analyze



def exclusion_summary(rejected):
    grouped = {}
    for item in rejected:
        key = (item["candidate_id"], item["reason"])
        entry = grouped.setdefault(key, {"candidate_id": item["candidate_id"], "reason": item["reason"], "node_ids": []})
        entry["node_ids"].append(item["node_id"])
    return [{**entry, "affected_parts": len(entry["node_ids"])} for entry in grouped.values()]


class Coordinator:
    def __init__(self, session, settings, signals, registry, project_id=None, assets=None, actor=None):
        self.db, self.settings, self.signals, self.registry = session, settings, signals, registry
        self.project_id = project_id
        self.assets = assets
        self.actor = actor or ("operator", "local")

    def audit(self, project_id, action):
        self.db.add(AuditEvent(issuer=self.actor[0], subject=self.actor[1], project_id=project_id, action=action))

    def get(self, model, identifier):
        row = self.db.get(model, identifier)
        if not row:
            raise BrokerError("not_found", "Record not found", 404)
        if self.project_id is not None:
            if model is Task and row.project_id != self.project_id:
                raise BrokerError("not_found", "Record not found", 404)
            if model in (Plan, Part):
                self.get(Task, row.task_id)
            elif model is Attempt:
                self.get(Part, row.part_id)
        return row

    def parts(self, identifier):
        return list(self.db.scalars(select(Part).where(Part.task_id == identifier).order_by(Part.position)))

    def submit(self, specification):
        if self.project_id is None:
            if self.settings.auth_mode == "local_key":
                self.project_id = "local"
            else:
                raise BrokerError("project_required", "Sign in to a project before submitting work", 403)
        if specification.allowed_countries and self.settings.worker_country_code not in specification.allowed_countries:
            raise BrokerError("broker_residency", f"Broker/control-plane country is {self.settings.worker_country_code or 'unconfigured'}; policy allows {', '.join(specification.allowed_countries)}. An operator must provide a compatible broker location; changing compute region alone does not resolve this policy", 422)
        assets = list(self.db.scalars(select(Asset).where(Asset.id.in_(specification.asset_ids), Asset.project_id == self.project_id).order_by(Asset.id).with_for_update()))
        if len(assets) != len(specification.asset_ids) or any(asset.status == "deleted" for asset in assets):
            raise BrokerError("not_found", "One or more attached assets are unavailable in this project", 404)
        if specification.allowed_countries and any(asset.country_code not in specification.allowed_countries for asset in assets):
            raise BrokerError("asset_residency", "Attached assets have unknown or disallowed storage countries", 422)
        analysis = analyze(specification, assets, load_programs(self.settings.config_dir))
        analysis["requirements_review"] = {
            "optimization": specification.optimization, "time_value_usd_per_hour": specification.time_value_usd_per_hour,
            "maximum_compute_usd": specification.maximum_compute_usd, "maximum_total_usd": specification.maximum_total_usd, "deadline_seconds": specification.deadline_seconds,
            "allowed_countries": specification.allowed_countries, "broker_country": self.settings.worker_country_code or None,
            "description_evaluation": "The objective is descriptive text, not an enforced policy. Only structured fields are evaluated; compliance, fastest-provider claims and other prose requirements are not inferred.",
        }
        snapshot = specification.model_dump(mode="json")
        task = Task(project_id=self.project_id, name=specification.name, specification=snapshot, analysis=analysis,
            status=analysis["status"], options={}, headers=[], row_count=0,
            input_bytes=sum(asset.size_bytes for asset in assets),
            input_sha256=hashlib.sha256(json.dumps(snapshot, sort_keys=True, allow_nan=False).encode()).hexdigest())
        self.db.add(task); self.db.flush()
        self.db.add_all(TaskAsset(task_id=task.id, asset_id=asset.id) for asset in assets)
        self.db.commit()
        return self.detail(task.id)

    def detail(self, identifier):
        task = self.get(Task, identifier)
        parts = self.parts(identifier)
        attempts = list(self.db.scalars(select(Attempt).join(Part).where(Part.task_id == identifier).order_by(Attempt.created_at)))
        plans = [serialize(p) for p in self.db.scalars(select(Plan).where(Plan.task_id == identifier).order_by(Plan.created_at.desc(), Plan.snapshot["recommendation_rank"].as_integer()))]
        return {**serialize(task), "parts": [{**serialize(part), "attempts": [serialize(a) for a in attempts if a.part_id == part.id]} for part in parts],
            "plans": plans, "current_comparison_id": plans[0]["snapshot"].get("comparison_id") if plans else None,
            "completed_parts": sum(p.status == "succeeded" for p in parts), "result_available": task.status == "succeeded" and task.result is not None}

    def observations(self, identifier):
        self.get(Task,identifier)
        values=self.db.scalars(select(Attempt).join(Part).where(Part.task_id==identifier,Attempt.native.is_(True),Attempt.status=="succeeded").order_by(Attempt.finished_at.desc()).limit(32))
        return {"observations":[{"attempt_id":a.id,"candidate_id":a.candidate_id,"started_at":a.started_at,"finished_at":a.finished_at,"basis":"Provider-confirmed native elapsed, not pure application runtime"} for a in values]}

    def compare(self, identifier):
        task = self.get(Task, identifier)
        if task.specification is None:
            raise BrokerError("historical_read_only", "Earlier CSV tasks are read-only. Submit a workflow task instead.", 409)
        return self.compare_workflow(task)

    def compare_workflow(self, task, *, persist=True, variant="primary"):
        if persist and (task.approved_plan_id or task.status == "cancelled"):
            raise BrokerError("invalid_state", "Approved or cancelled work cannot be replanned", 409)
        if not task.analysis or task.analysis["status"] != "ready_to_compare":
            raise BrokerError("needs_information", "Resolve the analysis questions before comparing destinations", 409)
        try:
            specification = TaskSubmission(**task.specification)
        except ValidationError:
            raise BrokerError("invalid_saved_contract", "Saved workload no longer satisfies validation; review estimates/timeouts and submit a corrected task. History is preserved.", 422) from None
        native = all(node["executable"].get("protocol") == "native-v1" for node in task.analysis["graph"]["nodes"])
        if self.assets and not native:
            self.assets.check_countries(specification.allowed_countries)
        graph = WorkflowGraph.model_validate(task.analysis["graph"])
        attached = list(self.db.scalars(select(Asset).join(TaskAsset, Asset.id == TaskAsset.asset_id).where(TaskAsset.task_id == task.id)))
        if self.assets:
            for asset in attached:
                self.assets.storage_origin(asset)
        if specification.allowed_countries and any(asset.country_code not in specification.allowed_countries for asset in attached):
            raise BrokerError("asset_residency", "An input's storage country does not satisfy the task's policy", 422)
        current = analyze(specification, attached, load_programs(self.settings.config_dir))
        if current.get("graph_sha256") != task.analysis["graph_sha256"] or current["facts"] != task.analysis["facts"]:
            raise BrokerError("analysis_changed", "The approved program or inspected inputs changed. Submit a fresh task for analysis.", 409)
        if variant == "intact":
            if not specification.intact_alternative:
                raise BrokerError("invalid_plan", "No equivalent intact executable was supplied", 409)
            specification = specification.model_copy(update={"container": specification.intact_alternative, "workflow": None, "intact_alternative": None, "equivalent_work_confirmed": False})
            graph = WorkflowGraph.model_validate(analyze(specification, [], {})["graph"])
        elif variant != "primary":
            raise BrokerError("invalid_plan", "Unknown execution variant", 409)
        unknown_data_nodes = {node for data in specification.external_data for node in data.node_ids} - {node.id for node in graph.nodes}
        if unknown_data_nodes:
            raise BrokerError("invalid_data_binding", "External data refers to unknown nodes: " + ", ".join(sorted(unknown_data_nodes)), 422)
        if sum(len(data.node_ids) if data.node_ids else len(graph.nodes) for data in specification.external_data)>512:
            raise BrokerError("data_binding_limit", "Limit external-data declarations to 512 part bindings per comparison", 422)
        choices, rejected = {}, []
        parallelism = min(2, self.settings.maximum_active_attempts)
        from datetime import datetime, timezone
        from statistics import median
        data_price_freshness = [(d.id,target,0 <= (datetime.now(timezone.utc)-datetime.fromisoformat(rate.observed_at.replace("Z","+00:00"))).total_seconds() <= 30*86400) for d in specification.external_data for target,rate in sorted(d.tariffs.items())]
        observations=[]
        for value in specification.profile_attempt_ids:
            attempt=self.get(Attempt,value)
            if attempt.status!="succeeded" or not attempt.native or not attempt.started_at or not attempt.finished_at:
                continue
            part=self.get(Part,attempt.part_id)
            approved=self.get(Plan,attempt.plan_id).snapshot
            assignment=next((row for row in approved.get("assignments",[]) if row["node_id"]==part.node_key),{})
            ended=datetime.fromisoformat(attempt.finished_at.replace("Z","+00:00"))
            elapsed=(ended-datetime.fromisoformat(attempt.started_at.replace("Z","+00:00"))).total_seconds()
            if elapsed>0 and 0 <= (datetime.now(timezone.utc)-ended).total_seconds() <= 30*86400:
                observations.append({"id":attempt.id,"candidate_id":attempt.candidate_id,"allocation":assignment.get("allocated_resources"),"context":assignment.get("profile_context_fingerprint"),"elapsed":elapsed})
        workers = {worker["id"]: worker for worker in templates(self.registry)}
        for node in graph.nodes:
            choices[node.id] = []
            request = WorkloadInput(name=node.label, container_image=node.executable.image, cpu_cores=node.executable.resources.cpu_cores, memory_gb=node.executable.resources.memory_gb, command=node.executable.command, protocol=node.executable.protocol, timeout_seconds=node.executable.resources.timeout_seconds, estimated_seconds=node.estimated_seconds)
            local_sources = [data for data in specification.external_data if not data.node_ids or node.id in data.node_ids]
            for signal in self.signals.candidates(request):
                price = signal["provenance"]["cost"]
                reason = None
                if specification.allowed_countries and signal["country_code"] not in specification.allowed_countries:
                    reason = "Destination violates the task's country restriction"
                elif node.executable.resources.gpu_count:
                    reason = "No verified GPU executor is supported"
                elif signal.get("rejection_reason"):
                    reason = signal["rejection_reason"]
                elif price["source"] != "public_price_api" or price["stale"]:
                    reason = "No fresh public CPU/memory price; sample data cannot enable a recommendation"
                if reason:
                    rejected.append({"node_id": node.id, "candidate_id": signal["id"], "reason": reason})
                    continue
                worker = workers.get(signal["id"])
                compatible = bool(worker and (native or worker["protocol"] == "artifact-v1" and worker["image"] == node.executable.image)
                    and worker["cpu_cores"] == node.executable.resources.cpu_cores and worker["memory_gb"] == node.executable.resources.memory_gb)
                if signal["provider"] == "ibm" and worker and native:
                    compatible = worker["cpu_cores"] == request.cpu_cores and worker["memory_gb"] >= request.memory_gb
                    # IBM uses decimal GB. Quote the full allocated profile, including RAM rounded up above the request.
                    signal = next(s for s in self.signals.candidates(request.model_copy(update={"memory_gb": worker["memory_gb"]})) if s["id"] == signal["id"])
                allocated = signal.get("allocated_resources") or {"cpu_cores": request.cpu_cores, "memory_gb": worker["memory_gb"] if worker and compatible else request.memory_gb}
                if compatible and native:
                    try:
                        self.registry.real[signal["id"]].validate(request)
                    except (BrokerError, ValueError):
                        compatible = False
                profile_context=hashlib.sha256(json.dumps({"executable":node.executable.model_dump(mode="json"),"worker":worker,"data":[d.model_dump(mode="json") for d in specification.external_data],"candidate_id":signal["id"]},sort_keys=True).encode()).hexdigest()
                observed=[(row["id"],row["elapsed"]) for row in observations if row["candidate_id"]==signal["id"] and row["allocation"]==allocated and row["context"]==profile_context]
                profile=None if not observed else {"attempt_ids":[row[0] for row in observed],"median_seconds":median(row[1] for row in observed),"minimum_seconds":min(row[1] for row in observed),"maximum_seconds":max(row[1] for row in observed),"basis":"Provider-confirmed elapsed as observed by coordinator, includes polling overhead; exact image/command/allocated shape, same workspace"}
                choices[node.id].append({"id": signal["id"], "provider": signal["provider"], "region": signal["region"],
                    "connection_id": worker.get("connection_id") if worker else None, "connection_revision": worker.get("connection_revision") if worker else None,
                    "profile_context_fingerprint":profile_context, "profile_evidence": profile, "modeled_duration_seconds": profile["median_seconds"] if profile else None, "cost_per_second": signal["cost"] / 60, "slots": max(1, min(8, self.settings.destination_concurrency.get(signal["id"], 2))),
                    "billing_floor_seconds": 1 if signal["provider"] == "azure" else 60, "execution_ready": compatible,
                    "storage_local": bool(local_sources) and all(data.provider == signal["provider"] and data.region == signal["region"] for data in local_sources) if native else bool(self.settings.artifact_bucket) and signal["provider"] == "aws" and signal["region"] == self.settings.artifact_region,
                    "execution_fingerprint": hashlib.sha256(json.dumps({"worker": worker, "allocated_resources": allocated, "profile": profile, "data_price_freshness": data_price_freshness, "cost": signal["cost"], "slots": max(1, min(8, self.settings.destination_concurrency.get(signal["id"], 2))), "parallelism": parallelism}, sort_keys=True).encode()).hexdigest(),
                    "requested_resources": {"cpu_cores": request.cpu_cores, "memory_gb": request.memory_gb}, "allocated_resources": allocated,
                    "evidence": {**price, "provider_timeout_seconds": worker.get("provider_timeout_seconds") if worker and native else None, "billing_floor_basis": "conservative planning assumption, not verified IBM invoice minimum" if signal["provider"] == "ibm" else "provider billing floor", "executor": "configured_definition_matches" if compatible else "not_verified_for_this_program_and_resource_shape"}})
        if not persist:
            return specification, graph, choices, rejected
        exclusions = exclusion_summary(rejected)
        snapshots = build_workflow_plans(graph, choices, specification, ttl=self.settings.plan_ttl_seconds, parallelism=parallelism, startup=self.settings.worker_startup_seconds)
        for snapshot in snapshots:
            snapshot["variant"] = "primary"
        if specification.intact_alternative:
            alt_spec, alt_graph, alt_choices, alt_rejected = self.compare_workflow(task, persist=False, variant="intact")
            alternatives = build_workflow_plans(alt_graph, alt_choices, alt_spec, ttl=self.settings.plan_ttl_seconds, parallelism=parallelism, startup=self.settings.worker_startup_seconds)
            for snapshot in alternatives:
                snapshot.update(variant="intact", execution_graph=alt_graph.model_dump(mode="json"), exclusion_summary=exclusion_summary(alt_rejected))
            snapshots.extend(alternatives)
            intact = min(alternatives, key=lambda plan: plan["compute_usd"], default=None)
            for snapshot in snapshots:
                snapshot["same_work_comparison"] = None if not intact else {
                    "basis": "Developer-confirmed same work; separate executable/time contracts, not measured equivalence",
                    "intact_compute_usd": intact["compute_usd"], "compute_delta_usd": snapshot["compute_usd"] - intact["compute_usd"],
                    "elapsed_delta_seconds": snapshot["estimated_seconds_excluding_transfer"] - intact["estimated_seconds_excluding_transfer"],
                    "vcpu_seconds_delta": snapshot["compute_footprint"]["vcpu_seconds"] - intact["compute_footprint"]["vcpu_seconds"],
                }
            snapshots = rank_workflow_plans(snapshots, specification)
        else:
            for snapshot in snapshots:
                snapshot["same_work_comparison"] = None
                snapshot["decomposition_comparison_limit"] = "No equivalent intact executable contract supplied; no same-work speedup or savings can be established"
        local = min((snapshot for snapshot in snapshots if specification.external_data and all(edge["source"] == edge["destination"] for edge in snapshot["data_economics"]["edges"])), key=lambda s:s["compute_usd"], default=None)
        for snapshot in snapshots:
            moved = sum(edge["read_gib"]+edge["write_gib"] for edge in snapshot["data_economics"]["edges"] if edge["source"] != edge["destination"])
            snapshot["source_local_comparison"] = None if not local else {"local_compute_usd": local["compute_usd"], "compute_saving_usd": local["compute_usd"]-snapshot["compute_usd"], "moved_gib": moved, "break_even_usd_per_gib": max(0,local["compute_usd"]-snapshot["compute_usd"])/moved if moved else None, "basis":"Compute difference per modeled moved GiB; not a verified transfer price or total saving"}
        comparison_id, compared_at = str(uuid4()), now()
        for rank, snapshot in enumerate(snapshots):
            if self.settings.execution_mode != "real":
                snapshot["allocatable"] = False
                snapshot["allocation_blockers"].append("Cloud execution is disabled on the server; recommendations remain available")
            snapshot["comparison_id"] = comparison_id
            snapshot["recommendation_rank"] = rank
            snapshot["storage_origin_fingerprint"] = hashlib.sha256((self.settings.artifact_bucket + ":" + self.settings.artifact_region).encode()).hexdigest()
            snapshot["storage_region"] = self.settings.artifact_region
            snapshot.setdefault("exclusion_summary", exclusions)
            if not native and (not self.settings.artifact_bucket or not self.settings.worker_callback_url.startswith("https://")):
                snapshot["allocatable"] = False
                snapshot["allocation_blockers"].append("Private artifact storage and a reachable HTTPS worker callback are required")
            if native and specification.allowed_countries:
                snapshot["allocatable"] = False
                snapshot["allocation_blockers"].append("Native program-managed data locations cannot be verified against the required residency policy")
            if self.settings.execution_mode == "real" and not coordinator_health(self.db)["healthy"]:
                snapshot["allocatable"] = False
                snapshot["allocation_blockers"].append("The durable coordinator is not healthy; an operator must restore it before allocation")
            self.db.add(Plan(task_id=task.id, snapshot=snapshot, created_at=compared_at))
        task.status = "planned" if snapshots else "ready_to_compare"
        self.db.commit()
        return {"task": self.detail(task.id), "rejected": rejected, "exclusion_summary": exclusions,
            "message": "Advisory workflow comparisons use fresh public prices. Review missing costs and execution readiness; no cloud jobs started." if snapshots else "No eligible destinations: " + "; ".join(dict.fromkeys(item["reason"] for item in rejected))}

    def approve(self, identifier, plan_id, review_acknowledged=False):
        task, plan = self.get(Task, identifier), self.get(Plan, plan_id)
        if task.specification is None:
            raise BrokerError("historical_read_only", "Earlier tasks cannot launch new executions", 409)
        from .execution import WorkflowExecution
        return WorkflowExecution(self).approve(task, plan, review_acknowledged=review_acknowledged)

    def token(self, identifier):
        return hmac.new(self.settings.api_key.encode(), ("cloudmatch-part:" + identifier).encode(), hashlib.sha256).hexdigest()

    def worker(self, identifier, authorization):
        if not hmac.compare_digest(("Bearer " + self.token(identifier)).encode(), authorization.encode()):
            raise BrokerError("unauthorized", "An attempt-scoped worker token is required", 401)
        attempt = self.get(Attempt, identifier)
        part = self.get(Part, attempt.part_id)
        task = self.get(Task, part.task_id)
        return attempt, part, task

    def worker_input(self, identifier, authorization):
        attempt, part, task = self.worker(identifier, authorization)
        if task.specification is None:
            raise BrokerError("unsupported_protocol", "Historical attempts are read-only", 409)
        from .execution import WorkflowExecution
        return WorkflowExecution(self).input(attempt, part, task)

    def result(self, identifier, authorization, value):
        attempt, part, task = self.worker(identifier, authorization)
        if task.specification is None:
            raise BrokerError("unsupported_protocol", "Historical attempts are read-only", 409)
        from .execution import WorkflowExecution
        return WorkflowExecution(self).result(attempt, part, task)

    def save_logs(self, identifier, authorization, payload):
        from .worker import redact_log
        attempt, _, _ = self.worker(identifier, authorization)
        attempt = self.db.scalar(select(Attempt).where(Attempt.id == attempt.id).with_for_update().execution_options(populate_existing=True))
        if attempt.logs_available:
            return {"saved": True}
        if attempt.status not in ("submitting", "running", "cancelling"):
            raise BrokerError("inactive_attempt", "This attempt no longer accepts logs", 409)
        text = redact_log(payload.text, (self.token(identifier), self.settings.api_key, self.settings.session_secret.get_secret_value(), self.settings.oidc_client_secret.get_secret_value()))
        attempt.log_text, attempt.logs_available = text[:32768], True
        attempt.logs_truncated = payload.truncated or len(text) > 32768
        self.db.commit()
        return {"saved": True}

    def cancel(self, identifier):
        task = self.get(Task, identifier)
        task = self.db.scalar(select(Task).where(Task.id == task.id).with_for_update().execution_options(populate_existing=True))
        if task.status in ("succeeded", "failed", "cancelled"):
            return self.detail(identifier)
        task.cancel_requested = True
        self.audit(task.project_id, "workflow_cancel_requested:" + task.id)
        task.status = "cancelling" if task.approved_plan_id else "cancelled"
        if not task.approved_plan_id:
            for part in self.parts(identifier):
                part.status = "cancelled"
        self.db.commit()
        return self.detail(identifier)

    def reconcile(self, identifier, provider_job_id):
        attempt = self.get(Attempt, identifier)
        if attempt.status != "submission_unknown":
            raise BrokerError("invalid_state", "Only an uncertain submission can be reconciled", 409)
        adapter = self.registry.resolve(attempt)
        if not adapter.verify_submission(provider_job_id, attempt.id, self.token(attempt.id)):
            raise BrokerError("invalid_reconciliation", "Provider metadata does not prove this job belongs to the exact attempt. Verify its scoped worker environment before retrying.", 409)
        attempt.provider_job_id, attempt.status = provider_job_id, "running"
        attempt.started_at = attempt.started_at or now()
        task = self.get(Task, self.get(Part, attempt.part_id).task_id)
        task.status = "cancelling" if task.cancel_requested or (task.specification is None and task.status == "needs_attention") else "running"
        self.audit(task.project_id, "attempt_reconciled:" + attempt.id)
        self.db.commit()
        return serialize(attempt)

    def tick(self):
        from .execution import WorkflowExecution
        WorkflowExecution(self).tick()
