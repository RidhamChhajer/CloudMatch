"""Durable DAG execution. Queued attempts are the transactional dispatch outbox."""
import logging
import hashlib
import time
from urllib.parse import urlsplit
from sqlalchemy import select, update, func
from .core import BrokerError
from .database import Asset, Attempt, NodeOutput, Part, Plan, Project, Task, ServiceHeartbeat, coordinator_health, now, uid
from .schemas import WorkloadInput, WorkflowNode
from .signals import age_seconds

ACTIVE = ("submitting", "running", "cancelling", "submission_unknown")


class WorkflowExecution:
    def __init__(self, coordinator):
        self.svc, self.db, self.settings = coordinator, coordinator.db, coordinator.settings
        self.assets = coordinator.assets

    def current_assignments(self, task, plan):
        specification, graph, choices, _ = self.svc.compare_workflow(task, persist=False, variant=plan.snapshot.get("variant", "primary"))
        if plan.snapshot.get("graph_sha256") != graph.fingerprint():
            raise BrokerError("plan_changed", "The workflow changed; compare again", 409)
        storage = hashlib.sha256((self.settings.artifact_bucket + ":" + self.settings.artifact_region).encode()).hexdigest()
        if plan.snapshot.get("storage_origin_fingerprint") != storage:
            raise BrokerError("plan_changed", "Artifact storage changed; compare again", 409)
        current = {(node, choice["id"]): choice for node, candidates in choices.items() for choice in candidates}
        for assignment in plan.snapshot["assignments"]:
            if assignment.get("connection_id"):
                from .database import CloudConnection
                connection = self.db.scalar(select(CloudConnection).where(CloudConnection.id == assignment["connection_id"], CloudConnection.project_id == task.project_id).with_for_update().execution_options(populate_existing=True))
                if not connection or not connection.enabled or connection.revision != assignment["connection_revision"]:
                    raise BrokerError("connection_changed", "The approved cloud connection was disconnected or changed; compare again", 409)
            candidate = current.get((assignment["node_id"], assignment["candidate_id"]))
            if not candidate or not candidate["execution_ready"] or candidate["execution_fingerprint"] != assignment["execution_fingerprint"]:
                raise BrokerError("plan_changed", "Prices, program or cloud definition changed; compare again", 409)
        return graph

    def approve(self, task, plan, *, review_acknowledged=False):
        if plan.task_id != task.id:
            raise BrokerError("invalid_plan", "This plan belongs to another task", 422)
        task = self.db.scalar(select(Task).where(Task.id == task.id).with_for_update().execution_options(populate_existing=True))
        if task.approved_plan_id:
            if task.approved_plan_id != plan.id:
                raise BrokerError("already_approved", "A different plan is approved", 409)
            return self.svc.detail(task.id)
        if task.status != "planned" or not plan.snapshot.get("allocatable") or self.settings.execution_mode != "real":
            raise BrokerError("not_allocatable", "Resolve the plan's allocation blockers before approval", 409)
        if plan.snapshot.get("requires_review_acknowledgement") and not review_acknowledged:
            raise BrokerError("review_required", "Acknowledge the structured requirements and unevaluated description before allocation", 409)
        if not coordinator_health(self.db)["healthy"]:
            raise BrokerError("coordinator_unavailable", "The durable coordinator is unavailable. No jobs were queued; restore it and retry.", 409)
        native = all(node["executable"].get("protocol") == "native-v1" for node in task.analysis["graph"]["nodes"])
        callback = urlsplit(self.settings.worker_callback_url)
        if not native and (callback.scheme != "https" or not callback.hostname or callback.username or callback.password or callback.query or callback.fragment):
            raise BrokerError("worker_unreachable", "A reachable trusted HTTPS callback origin is required", 409)
        if age_seconds(plan.snapshot["expires_at"]) > 0:
            raise BrokerError("plan_expired", "Compare again before approving this expired plan", 409)
        self.db.scalar(select(Project).where(Project.id == task.project_id).with_for_update())
        graph = self.current_assignments(task, plan)
        # This bounds declared compute exposure, never the eventual invoice.
        prices = {item["node_id"]: item for item in plan.snapshot["assignments"]}
        exposure = sum(prices[node.id]["cost_per_second"] * max(node.executable.resources.timeout_seconds + self.settings.worker_startup_seconds + 60, prices[node.id]["billing_floor_seconds"]) for node in graph.nodes)
        if exposure > self.settings.maximum_task_compute_usd:
            raise BrokerError("compute_policy", "Declared runtime exposure exceeds the installation's low-cost compute policy; reduce resources/runtime or have an operator review the limit", 409)
        maximum = sum(contract.maximum_bytes for node in graph.nodes for contract in node.outputs.values())
        if any(contract.maximum_bytes > self.settings.artifact_limit_bytes for node in graph.nodes for contract in node.outputs.values()):
            raise BrokerError("output_limit", "Program outputs exceed the installation's bounded inspection limit", 409)
        project = self.db.scalar(select(Project).where(Project.id == task.project_id).with_for_update())
        if project.storage_reserved_bytes + maximum > self.settings.project_storage_bytes:
            raise BrokerError("storage_quota", "Insufficient quota for all declared workflow outputs; no cloud jobs started", 409)
        project.storage_reserved_bytes += maximum
        destinations = {assignment["node_id"]: assignment for assignment in plan.snapshot["assignments"]}
        if set(destinations) != {node.id for node in graph.nodes}:
            raise BrokerError("invalid_plan", "Plan must assign every node exactly once", 409)
        for position, node in enumerate(graph.nodes):
            part = Part(task_id=task.id, position=position + 1, node_key=node.id, specification=node.model_dump(mode="json"), records=[], row_count=0)
            self.db.add(part); self.db.flush()
            self.db.add(Attempt(part_id=part.id, plan_id=plan.id, candidate_id=destinations[node.id]["candidate_id"], native=node.executable.protocol == "native-v1"))
            for port, contract in node.outputs.items():
                identifier = uid()
                asset = Asset(id=identifier, project_id=task.project_id, name=f"{node.id}-{port}." + ("bin" if contract.format == "binary" else contract.format),
                    object_key=f"projects/{task.project_id}/outputs/{identifier}", size_bytes=contract.maximum_bytes, reserved_bytes=contract.maximum_bytes,
                    sha256="0" * 64, status="awaiting_output", bucket=self.settings.artifact_bucket, region=self.settings.artifact_region, country_code=self.assets.country())
                self.db.add(asset); self.db.flush()
                self.db.add(NodeOutput(part_id=part.id, port=port, asset_id=identifier))
        task.approved_plan_id, task.status = plan.id, "queued"
        self.svc.audit(task.project_id, "workflow_approved:" + plan.id)
        self.db.commit()
        return self.svc.detail(task.id)

    def active(self, attempt, task):
        if attempt.status not in ("submitting", "running") or task.cancel_requested or task.status not in ("queued", "running", "needs_attention"):
            raise BrokerError("inactive_attempt", "This attempt cannot access workflow artifacts", 409)

    def outputs(self, part):
        return {link.port: self.db.get(Asset, link.asset_id) for link in self.db.scalars(select(NodeOutput).where(NodeOutput.part_id == part.id))}

    def input(self, attempt, part, task):
        self.active(attempt, task)
        node = WorkflowNode(**part.specification)
        inputs = {}
        for port, binding in node.inputs.items():
            if binding.asset_id:
                asset = self.db.get(Asset, binding.asset_id)
            else:
                parent = self.db.scalar(select(Part).where(Part.task_id == task.id, Part.node_key == binding.node_id))
                if not parent or parent.status != "succeeded":
                    raise BrokerError("dependency_pending", "Required predecessor has not succeeded", 409)
                asset = self.outputs(parent).get(binding.output)
            if not asset or asset.project_id != task.project_id or asset.status != "verified" or not asset.version_id:
                raise BrokerError("artifact_unavailable", "A required immutable artifact is unavailable", 409)
            inputs[port] = {"url": self.assets.download(self.db, task.project_id, asset.id)["url"], "size_bytes": asset.size_bytes, "sha256": asset.sha256}
        return {"protocol": "artifact-v1", "command": node.executable.command, "parameters": node.parameters,
            "timeout_seconds": node.executable.resources.timeout_seconds, "inputs": inputs,
            "outputs": {port: contract.model_dump() for port, contract in node.outputs.items()}}

    def output_upload(self, attempt, part, task, port, digest):
        self.active(attempt, task)
        asset = self.outputs(part).get(port)
        if not asset:
            raise BrokerError("not_found", "Output port not found", 404)
        asset = self.db.scalar(select(Asset).where(Asset.id == asset.id).with_for_update().execution_options(populate_existing=True))
        if digest.size_bytes > min(asset.reserved_bytes, self.settings.artifact_limit_bytes):
            raise BrokerError("output_limit", "Output exceeds its approved byte limit", 413)
        if asset.status == "awaiting_output":
            asset.size_bytes, asset.sha256, asset.status = digest.size_bytes, digest.sha256, "awaiting_upload"
        elif asset.sha256 != digest.sha256 or asset.size_bytes != digest.size_bytes or asset.status not in ("awaiting_upload", "quarantined", "verified"):
            raise BrokerError("output_conflict", "This output is already sealed to different bytes", 409)
        asset.created_at = now()  # Keep deletion fenced while a refreshed upload URL remains valid.
        authorization = self.assets.upload_authorization(asset)
        self.db.commit()
        return authorization

    def result(self, attempt, part, task):
        if attempt.result is not None:
            return {"saved": True}
        self.active(attempt, task)
        outputs = self.outputs(part)
        for asset in outputs.values():
            if asset.status != "verified":
                result = self.assets.finalize(self.db, task.project_id, asset.id)
                if result["status"] != "verified":
                    raise BrokerError("invalid_output", "A required output failed artifact verification", 422)
        # Conditional commit prevents concurrent callbacks from overwriting a result.
        value = {"outputs": {port: asset.id for port, asset in outputs.items()}}
        changed = self.db.execute(update(Attempt).where(Attempt.id == attempt.id, Attempt.status.in_(("submitting", "running")), Attempt.result.is_(None),
            select(Task.id).where(Task.id == task.id, Task.cancel_requested.is_(False), Task.status.in_(("queued", "running", "needs_attention"))).exists()).values(result=value))
        if not changed.rowcount:
            self.db.rollback()
            self.db.refresh(attempt)
            if attempt.result == value:
                return {"saved": True}
            raise BrokerError("inactive_attempt", "Attempt no longer accepts a result", 409)
        self.db.commit()
        return {"saved": True}

    def dispatch(self, attempt, part, task):
        task = self.db.scalar(select(Task).where(Task.id == task.id).with_for_update().execution_options(populate_existing=True))
        # One durable capacity lock serializes reservations across projects.
        capacity = self.db.scalar(select(ServiceHeartbeat).where(ServiceHeartbeat.name == "coordinator").with_for_update())
        if capacity is None:
            return
        project = self.db.scalar(select(Project).where(Project.id == task.project_id).with_for_update())
        if task.status not in ("queued", "running") or self.settings.execution_mode != "real":
            return
        active = self.db.scalar(select(func.count()).select_from(Attempt).join(Part).join(Task).where(Task.project_id == project.id, Attempt.status.in_(ACTIVE)))
        if active >= 2:
            return
        total = self.db.scalar(select(func.count()).select_from(Attempt).where(Attempt.status.in_(ACTIVE)))
        destination = self.db.scalar(select(func.count()).select_from(Attempt).where(Attempt.status.in_(ACTIVE), Attempt.candidate_id == attempt.candidate_id))
        if self.settings.workspace_clouds:
            from .database import RepositoryBuild
            total += self.db.scalar(select(func.count()).select_from(RepositoryBuild).where(RepositoryBuild.status.in_(("submitting", "running", "submission_unknown"))))
        if total >= self.settings.maximum_active_attempts or destination >= max(1, min(8, self.settings.destination_concurrency.get(attempt.candidate_id, 2))):
            return
        plan = self.db.get(Plan, attempt.plan_id)
        self.current_assignments(task, plan)
        node = WorkflowNode(**part.specification)
        parents = set(node.depends_on) | {binding.node_id for binding in node.inputs.values() if binding.node_id}
        states = dict(self.db.execute(select(Part.node_key, Part.status).where(Part.task_id == task.id)).all())
        if any(states.get(parent) != "succeeded" for parent in parents):
            return
        token = uid()
        changed = self.db.execute(update(Attempt).where(Attempt.id == attempt.id, Attempt.status == "queued").values(status="submitting", claim_token=token, lease_expires_at=time.time() + 120))
        if not changed.rowcount:
            self.db.rollback(); return
        part.status, task.status = "running", "running"
        self.db.commit()  # Durable intent precedes the physical provider call.
        try:
            from .operations import templates
            worker = next(worker for worker in templates(self.svc.registry) if worker["id"] == attempt.candidate_id)
            job = WorkloadInput(name=node.label, container_image=node.executable.image if attempt.native else worker["image"], cpu_cores=worker["cpu_cores"], memory_gb=worker["memory_gb"],
                command=node.executable.command if attempt.native else worker["command"], protocol=node.executable.protocol, timeout_seconds=node.executable.resources.timeout_seconds, estimated_seconds=node.estimated_seconds)
            adapter = self.svc.registry.resolve(attempt)
            identifier = adapter.submit(attempt, job, {"CLOUDMATCH_BROKER_URL": self.settings.worker_callback_url.rstrip("/"), "CLOUDMATCH_ATTEMPT_ID": attempt.id, "CLOUDMATCH_WORKER_TOKEN": self.svc.token(attempt.id)})
            self.db.execute(update(Attempt).where(Attempt.id == attempt.id, Attempt.claim_token == token, Attempt.status.in_(("submitting", "submission_unknown"))).values(provider_job_id=identifier, status="running", started_at=now(), lease_expires_at=None))
        except Exception:
            self.db.execute(update(Attempt).where(Attempt.id == attempt.id, Attempt.claim_token == token, Attempt.status == "submitting").values(status="submission_unknown", error="Provider submission outcome is unknown. Reconcile it; no automatic resubmission."))
        self.db.commit()

    def tick(self):
        self.db.execute(update(Attempt).where(Attempt.status == "submitting", Attempt.lease_expires_at < time.time()).values(status="submission_unknown", error="Dispatch lease expired; reconcile before retrying"))
        self.db.commit()
        query = select(Task.id).where(Task.specification.is_not(None), Task.status.in_(("queued", "running", "cancelling", "needs_attention", "failing")))
        if self.svc.project_id is not None:
            query = query.where(Task.project_id == self.svc.project_id)
        identifiers = list(self.db.scalars(query))
        for identifier in identifiers:
            task = self.db.get(Task, identifier)
            parts = self.svc.parts(identifier)
            dependencies = {part.node_key: set(part.specification.get("depends_on", [])) | {binding["node_id"] for binding in part.specification["inputs"].values() if binding.get("node_id")} for part in parts}
            by_key = {part.node_key: part for part in parts}
            for part in parts:
                if part.status in ("pending", "queued") and not task.cancel_requested and task.status != "failing":
                    if task.status == "needs_attention" or any(by_key[parent].status != "succeeded" for parent in dependencies[part.node_key]):
                        continue
                attempt = self.db.scalar(select(Attempt).where(Attempt.part_id == part.id).with_for_update(skip_locked=True))
                if not attempt:
                    continue
                self.db.refresh(task)
                cancelling = task.cancel_requested or task.status == "failing"
                if attempt.status == "queued" and cancelling:
                    attempt.status, part.status, attempt.finished_at = "cancelled", "blocked", now()
                elif attempt.status == "queued":
                    try:
                        self.dispatch(attempt, part, task)
                    except BrokerError as error:
                        attempt.status, part.status, attempt.error = "failed", "failed", error.message
                        task.status = "failing"
                elif attempt.status in ("running", "cancelling"):
                    try:
                        adapter = self.svc.registry.resolve(attempt)
                        state = adapter.get_status(attempt)
                        if state not in ("succeeded", "failed", "cancelled") and (cancelling or (attempt.started_at and age_seconds(attempt.started_at) > WorkflowNode(**part.specification).executable.resources.timeout_seconds)):
                            adapter.cancel(attempt.provider_job_id); attempt.status = "cancelling"
                            state = adapter.get_status(attempt)
                        if state in ("succeeded", "failed", "cancelled"):
                            attempt.status = "succeeded" if state == "succeeded" and (attempt.native or attempt.result) else "cancelled" if state == "cancelled" and cancelling else "failed"
                            attempt.finished_at = now()
                            part.status, part.result = attempt.status, attempt.result
                            if attempt.status == "failed":
                                attempt.error = attempt.error or "Cloud execution failed or did not return verified outputs"
                                task.status = "failing"
                    except Exception:
                        attempt.error = "Provider termination/status could not be confirmed; polling only"
                self.db.commit()
            self.db.expire_all()
            task = self.db.get(Task, identifier); parts = self.svc.parts(identifier)
            attempts = list(self.db.scalars(select(Attempt).join(Part).where(Part.task_id == identifier)))
            if any(attempt.status == "submission_unknown" for attempt in attempts):
                task.status = "needs_attention"
            elif task.cancel_requested and all(attempt.status not in (*ACTIVE, "queued") for attempt in attempts):
                task.status, task.finished_at = "cancelled", now()
            elif all(part.status == "succeeded" for part in parts):
                graph = task.analysis["graph"]
                by_key = {part.node_key: part for part in parts}
                task.result = {name: self.outputs(by_key[binding["node_id"]])[binding["output"]].id for name, binding in graph["final_outputs"].items()}
                task.status, task.finished_at = "succeeded", now()
            elif all(attempt.status not in (*ACTIVE, "queued") for attempt in attempts):
                task.status, task.finished_at = ("cancelled" if task.status == "cancelling" else "failed"), now()
            self.db.commit()


def main():
    from .assets import AssetStore
    from .core import Settings
    from .database import connect
    from .providers import AdapterRegistry
    from .service import Coordinator
    from .signals import SignalService
    settings = Settings()
    engine, sessions = connect(settings.database_url)
    registry, assets = AdapterRegistry(settings), AssetStore(settings)
    signals = SignalService(settings.config_dir, sessions, settings)
    refresh_at = 0
    def heartbeat(error=None):
        with sessions() as db:
            db.merge(ServiceHeartbeat(name="coordinator", observed_at=time.time(), build_id=settings.build_id, last_error=error))
            db.commit()
    try:
        while True:
            try:
                heartbeat()
                if time.time() >= refresh_at:
                    from .analysis import load_programs
                    if settings.workspace_clouds or load_programs(settings.config_dir):
                        signals.refresh()
                    refresh_at = time.time() + settings.signal_cache_seconds
                signals.load()
                with sessions() as db:
                    if settings.workspace_clouds:
                        from .connections import workspace_runtime
                        projects = list(db.scalars(select(Project.id)))
                        for project in projects:
                            with workspace_runtime(db, settings, project) as (scoped, adapters, owned_assets):
                                coordinator = Coordinator(db, scoped, signals, adapters, project, assets=owned_assets)
                                from .sources import tick as build_tick
                                build_tick(coordinator)
                                coordinator.tick()
                    else:
                        Coordinator(db, settings, signals, registry, assets=assets).tick()
                heartbeat()
            except Exception as error:
                logging.getLogger("cloudmatch").error("event=coordinator_tick_failed error_type=%s build_id=%s", type(error).__name__, settings.build_id)
                try:
                    heartbeat(type(error).__name__)
                except Exception:
                    pass  # A database outage must leave the last heartbeat stale.
            time.sleep(settings.monitor_interval_seconds)
    finally:
        registry.close(); assets.close(); engine.dispose()


if __name__ == "__main__":
    main()
