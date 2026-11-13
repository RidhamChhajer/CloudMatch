"""Deterministic bounded list scheduling; estimates, not optimality claims."""
from datetime import datetime, timedelta, timezone
from graphlib import TopologicalSorter
from decimal import Decimal


def schedule_workflow(graph, choices, *, objective="cost", only_provider=None, parallelism=2, startup=60, time_value_usd_per_hour=0):
    """Bounded list scheduling with the same global worker limit for every baseline."""
    nodes = {node.id: node for node in graph.nodes}
    dependencies = graph.predecessors()
    order = TopologicalSorter({key: sorted(value) for key, value in sorted(dependencies.items())}).static_order()
    finish, assigned, destinations = {}, {}, {}
    global_slots = [0] * parallelism
    assignments = []
    for identifier in order:
        node = nodes[identifier]
        candidates = [c for c in choices.get(identifier, []) if only_provider is None or c["provider"] == only_provider]
        if not candidates:
            return None
        alternatives = []
        for candidate in candidates:
            slots = destinations.setdefault(candidate["id"], [0] * min(candidate["slots"], parallelism))
            start = max(max((finish[parent] for parent in dependencies[identifier]), default=0), min(global_slots), min(slots))
            duration = candidate.get("modeled_duration_seconds") or startup + node.estimated_seconds
            price = Decimal(str(candidate["cost_per_second"])) * max(duration, candidate["billing_floor_seconds"])
            affinity = 0 if candidate.get("storage_local") else 1
            # Unknown transfer prices/time cannot be treated as measured zero.
            key = (affinity, price, start + duration, candidate["id"]) if objective == "locality" else (start + duration, price, affinity, candidate["id"]) if objective == "time" else (price, affinity, start + duration, candidate["id"])
            if objective == "balanced":
                key = (price + Decimal(str(time_value_usd_per_hour)) * Decimal(start + duration) / 3600, price, candidate["id"])
            alternatives.append((key, candidate, start, duration, price))
        _, candidate, start, duration, price = min(alternatives, key=lambda item: item[0])
        end = start + duration
        slots = destinations[candidate["id"]]
        slots[slots.index(min(slots))] = end
        global_slots[global_slots.index(min(global_slots))] = end
        finish[identifier], assigned[identifier] = end, candidate
        assignments.append({"node_id": identifier, "candidate_id": candidate["id"], "provider": candidate["provider"], "region": candidate["region"],
            "estimated_start_seconds": start, "estimated_finish_seconds": end, "compute_usd": float(price),
            "connection_id": candidate.get("connection_id"), "connection_revision": candidate.get("connection_revision"),
            "cost_per_second": candidate["cost_per_second"], "billing_floor_seconds": candidate["billing_floor_seconds"],
            "execution_ready": candidate["execution_ready"], "evidence": candidate["evidence"], "profile_context_fingerprint":candidate.get("profile_context_fingerprint"), "profile_evidence": candidate.get("profile_evidence"), "requested_resources": candidate.get("requested_resources"), "allocated_resources": candidate.get("allocated_resources")})
        assignments[-1]["placement_reason"] = f"{objective.capitalize()} scheduling selected from {len(candidates)} eligible options: ${float(price):.6f} CPU/RAM estimate over {duration}s modeled duration; inspect profile/startup evidence, readiness is separate"
        assignments[-1]["execution_fingerprint"] = candidate.get("execution_fingerprint")
    transfers = []
    for node in graph.nodes:
        for port, binding in node.inputs.items():
            if binding.node_id and assigned[binding.node_id]["id"] != assigned[node.id]["id"]:
                transfers.append({"from_node": binding.node_id, "to_node": node.id, "input": port, "maximum_bytes": binding.maximum_bytes,
                    "cost_usd": None, "duration_seconds": None, "reason": "No verified inter-destination transfer price or throughput observation"})
    peak = max(sum(item["estimated_start_seconds"] <= point < item["estimated_finish_seconds"] for item in assignments) for point in {item["estimated_start_seconds"] for item in assignments})
    return {"assignments": assignments, "compute_usd": float(sum((Decimal(str(item["compute_usd"])) for item in assignments), Decimal(0))),
        "peak_parallel_workers": peak,
        "compute_footprint": {"vcpu_seconds": sum(nodes[a["node_id"]].executable.resources.cpu_cores * (a["estimated_finish_seconds"]-a["estimated_start_seconds"]) for a in assignments), "gib_seconds": sum(nodes[a["node_id"]].executable.resources.memory_gb * (a["estimated_finish_seconds"]-a["estimated_start_seconds"]) for a in assignments), "basis": "Requested resources times modeled duration (declared plus startup or observed provider elapsed); allocated profiles can be larger. Not measured consumption"},
        "estimated_seconds_excluding_transfer": max(finish.values()), "transfers": transfers, "global_parallelism": parallelism,
        "nonlocal_storage_stages": sum(not candidate.get("storage_local") for candidate in assigned.values()),
        "storage_handoffs": {"read_maximum_bytes": sum(binding.maximum_bytes for node in graph.nodes for binding in node.inputs.values()),
            "write_maximum_bytes": sum(contract.maximum_bytes for node in graph.nodes for contract in node.outputs.values()),
            "verification_read_maximum_bytes": sum(contract.maximum_bytes for node in graph.nodes for contract in node.outputs.values()),
            "pricing_status": "unpriced", "path": "Every stage reads/writes shared S3; coordinator verification reads every output. Co-located stages still use storage handoffs"},
        "allocated_compute_footprint": {"vcpu_seconds": sum((a.get("allocated_resources") or nodes[a["node_id"]].executable.resources.model_dump())["cpu_cores"] * (a["estimated_finish_seconds"]-a["estimated_start_seconds"]) for a in assignments), "gib_seconds": sum((a.get("allocated_resources") or nodes[a["node_id"]].executable.resources.model_dump())["memory_gb"] * (a["estimated_finish_seconds"]-a["estimated_start_seconds"]) for a in assignments)},
        "execution_ready": all(item["execution_ready"] for item in assignments)}


def build_workflow_plans(graph, choices, specification, *, ttl=600, parallelism=2, startup=60):
    providers = sorted({c["provider"] for candidates in choices.values() for c in candidates})
    ready = {node: [candidate for candidate in candidates if candidate["execution_ready"]] for node, candidates in choices.items()}
    baselines = [plan for provider in providers if (plan := schedule_workflow(graph, ready, only_provider=provider, parallelism=parallelism, startup=startup))]
    advisory_baselines = [plan for provider in providers if (plan := schedule_workflow(graph, choices, only_provider=provider, parallelism=parallelism, startup=startup))]
    proposals = [("Single-cloud parallel baseline", plan) for plan in baselines]
    proposals.extend(("Advisory single-cloud comparison", plan) for provider in providers if (plan := schedule_workflow(graph, choices, only_provider=provider, parallelism=parallelism, startup=startup)))
    proposals.extend((title, plan) for mode, title in (("cost", "Lower estimated compute"), ("time", "Earlier estimated finish"), ("locality", "Prefer declared data region"))
        if (plan := schedule_workflow(graph, choices, objective=mode, parallelism=parallelism, startup=startup)))
    proposals.extend((title, plan) for mode, title in (("cost", "Lower compute with configured executors"), ("time", "Earlier finish with configured executors"), ("locality", "Declared data region with configured executors"))
        if (plan := schedule_workflow(graph, ready, objective=mode, parallelism=parallelism, startup=startup)))
    if specification.optimization == "balanced":
        for pool in (choices, ready):
            proposal = schedule_workflow(graph, pool, objective="balanced", parallelism=parallelism, startup=startup, time_value_usd_per_hour=specification.time_value_usd_per_hour)
            if proposal:
                proposals.append(("Declared cost/time trade-off", proposal))
    results, seen = [], set()
    for title, plan in proposals:
        key = tuple((item["node_id"], item["candidate_id"]) for item in plan["assignments"])
        if key in seen:
            continue
        seen.add(key)
        if len(graph.nodes) == 1:
            title = "Single-task placement" if plan["execution_ready"] else "Advisory single-task placement"
        elif plan["peak_parallel_workers"] == 1:
            title = "Sequential placement" if plan["execution_ready"] else "Advisory sequential placement"
        unknown = ["Every shared-S3 read/write and cross-cloud round trip, including co-located stages", "Coordinator output-verification reads and downloads", "Artifact retention/storage and object requests", "Registry, public IPv4/NAT and log charges"]
        if all(node.executable.protocol == "native-v1" for node in graph.nodes):
            unknown = ["Program-managed external inputs/outputs, network and storage", "Registry, public IPv4/NAT and log charges"]
            plan["storage_handoffs"]["path"] = "Native containers manage their own external data; no CloudMatch artifact handoff"
        if plan["transfers"]:
            unknown.append("Inter-destination artifact transfer cost and duration")
        maximum = specification.maximum_total_usd
        budget = "unverifiable" if maximum is not None else "not_set"
        if maximum is not None and plan["compute_usd"] > maximum:
            budget = "exceeds_known_compute_alone"
        slack = specification.deadline_seconds - plan["estimated_seconds_excluding_transfer"] if specification.deadline_seconds else None
        deadline = "modeled_deadline_miss" if slack is not None and slack < 0 else "unverifiable" if slack is not None else "not_set"
        results.append({**plan, "title": title, "graph_sha256": graph.fingerprint(), "expires_at": (datetime.now(timezone.utc) + timedelta(seconds=ttl)).isoformat(),
            "requires_review_acknowledgement": True, "optimization": specification.optimization,
            "planning_assumptions": {"startup_seconds_per_part": startup, "concurrency_limit": parallelism, "timing_basis": "Declared per-stage work plus startup for unprofiled parts; matched provider-elapsed observations include overhead. No queue/capacity guarantee"},
            "cost_scope": "CPU and memory list prices using declared stage timings; all other costs excluded", "unknown_costs": unknown,
            "maximum_total_usd": maximum, "image_verification": "not_verified", "budget_status": budget, "deadline_status": deadline, "deadline_seconds": specification.deadline_seconds, "deadline_slack_seconds": slack,
            "allocatable": plan["execution_ready"] and maximum is None and specification.deadline_seconds is None,
            "allocation_blockers": ([] if plan["execution_ready"] else ["Compatible cloud execution configuration is not verified"]) + (["The total budget cannot be verified with missing costs"] if maximum is not None else []) + ([f"Declared schedule exceeds the deadline by {-slack} seconds before transfer/queue uncertainty"] if slack is not None and slack < 0 else ["The deadline cannot be verified with missing transfer timing"] if specification.deadline_seconds else []),
            "baselines": [{"provider": baseline["assignments"][0]["provider"], "compute_usd": baseline["compute_usd"], "estimated_seconds_excluding_transfer": baseline["estimated_seconds_excluding_transfer"], "global_parallelism": parallelism, "execution_ready": baseline["execution_ready"]} for baseline in (baselines if plan["execution_ready"] else advisory_baselines)],
            "method": "Deterministic bounded list-scheduling heuristic; identical global concurrency for mixed and single-cloud alternatives",
            "timing_source": "Matched completed provider-elapsed observations plus declared fallback; observations include polling overhead, are not pure application runtime and do not guarantee future speed" if any(a.get("profile_evidence") for a in plan["assignments"]) else "Operator-declared stage estimates; no provider-specific performance advantage measured. Waiting behind other workflows is excluded"})
    for result in results:
        apply_data_economics(result, specification)
        if specification.maximum_compute_usd is not None and result["compute_usd"] > specification.maximum_compute_usd:
            result["allocatable"] = False
            result["allocation_blockers"].append("Modeled compute exceeds the explicit compute-only cap; this cap is not a total invoice guarantee")
        result["compute_cap_status"] = "not_set" if specification.maximum_compute_usd is None else "exceeds_modeled_compute" if result["compute_usd"] > specification.maximum_compute_usd else "within_modeled_compute"
        result["maximum_compute_usd"] = specification.maximum_compute_usd
    for result in results:
        baseline = min(result["baselines"], key=lambda value: value["compute_usd"], default=None)
        result["estimated_savings"] = None if baseline is None else {"baseline_provider": baseline["provider"], "baseline_compute_usd": baseline["compute_usd"],
            "compute_usd": round(baseline["compute_usd"] - result["compute_usd"], 8),
            "percent": round(100 * (baseline["compute_usd"] - result["compute_usd"]) / baseline["compute_usd"], 2) if baseline["compute_usd"] > 0 else None,
            "scope": "Compute estimate only against the lowest-compute single-cloud parallel baseline; execution readiness is reported separately. Excludes unpriced costs and is not billed savings"}
    return rank_workflow_plans(results, specification)


def rank_workflow_plans(results, specification):
    comparable_data = all(p.get("data_economics", {}).get("coverage") == "declared_model_complete" for p in results) and bool(specification.external_data)
    def preference(plan):
        cost = plan["known_modeled_usd"] if comparable_data else plan["compute_usd"]
        elapsed = plan["estimated_seconds_excluding_transfer"]
        if specification.optimization == "time":
            return elapsed, cost
        if specification.optimization == "balanced":
            return cost + elapsed * specification.time_value_usd_per_hour / 3600, cost
        return cost, elapsed
    results.sort(key=lambda plan: (*preference(plan), plan["nonlocal_storage_stages"], plan["title"]))
    reason = {
        "cost": "Lowest compute plus operator-declared data cost" if comparable_data else "Lowest estimated CPU/RAM cost",
        "time": "Shortest modeled schedule (no guaranteed provider speed advantage)",
        "balanced": "Lowest modeled cost plus declared monetary value of elapsed time",
    }[specification.optimization]
    for index, result in enumerate(results):
        providers = {item["provider"] for item in result["assignments"]}
        result["ranking_basis"] = "compute_plus_declared_data" if comparable_data else "compute_only"
        result["recommended"] = index == 0
        result["placement_summary"] = ("One cloud" if len(providers) == 1 else str(len(providers)) + " clouds") + "; " + str(len(result["assignments"])) + " executable part(s); " + str(result["peak_parallel_workers"]) + " peak concurrent worker(s)"
        result["recommendation_reason"] = reason + " among generated alternatives; actual total costs and performance remain unverified" if index == 0 else "Alternative placement; compare modeled costs, schedule and readiness"
    return results



def apply_data_economics(plan, specification):
    from datetime import datetime, timezone
    edges, known, missing = [], 0.0, []
    for data in specification.external_data:
        if data.storage_request_usd_per_run is None:
            missing.append(data.id+": storage/request cost unknown")
        else:
            known += data.storage_request_usd_per_run
        for assignment in plan["assignments"]:
            if data.node_ids and assignment["node_id"] not in data.node_ids:
                continue
            target=assignment["candidate_id"]
            moved=data.read_gib_per_part+data.write_gib_per_part
            rate=data.tariffs.get(target)
            # Same-region traffic is not assumed free; a matching observed tariff is required.
            fresh=bool(rate and (datetime.now(timezone.utc)-datetime.fromisoformat(rate.observed_at.replace("Z","+00:00"))).total_seconds()<=30*86400)
            cost=0.0 if not moved else (data.read_gib_per_part*rate.outbound_usd_per_gib+data.write_gib_per_part*rate.return_usd_per_gib) if fresh else None
            if cost is None and moved:
                missing.append(data.id+" → "+target+": movement tariff unknown/stale")
            known += cost or 0
            edges.append({"data_id":data.id,"node_id":assignment["node_id"],"source":data.provider+":"+data.region,"destination":target,"read_gib":data.read_gib_per_part,"write_gib":data.write_gib_per_part,"modeled_usd":cost,"source_url":rate.source_url if rate else None,"observed_at":rate.observed_at if rate else None,"outbound_usd_per_gib":rate.outbound_usd_per_gib if rate else None,"return_usd_per_gib":rate.return_usd_per_gib if rate else None,"evidence":"operator_asserted; source/location/tariff not verified"})
    plan["known_modeled_usd"]=plan["compute_usd"]+known
    plan["data_economics"]={"modeled_data_usd":known,"coverage":"declared_model_complete" if specification.external_data and not missing else "incomplete","missing":missing or ([] if specification.external_data else ["No external-data contract supplied"]),"edges":edges,"scope":"Operator-supplied movement/storage/request model; registry, logs, other costs and actual tariffs remain unverified"}
    if specification.external_data:
        plan["unknown_costs"].append("Operator-asserted data/tariff model does not establish an actual total bill")
