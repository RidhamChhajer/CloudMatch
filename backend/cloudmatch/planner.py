"""Deterministic bounded list scheduling; estimates, not optimality claims."""
from datetime import datetime, timedelta, timezone
from graphlib import TopologicalSorter
from decimal import Decimal


def schedule_workflow(graph, choices, *, objective="cost", only_provider=None, parallelism=2, startup=60):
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
            duration = startup + node.estimated_seconds
            price = Decimal(str(candidate["cost_per_second"])) * max(duration, candidate["billing_floor_seconds"])
            affinity = 0 if candidate.get("storage_local") else 1
            # Unknown transfer prices/time cannot be treated as measured zero.
            key = (affinity, price, start + duration, candidate["id"]) if objective == "locality" else (start + duration, price, affinity, candidate["id"]) if objective == "time" else (price, affinity, start + duration, candidate["id"])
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
            "execution_ready": candidate["execution_ready"], "evidence": candidate["evidence"]})
        assignments[-1]["placement_reason"] = f"{objective.capitalize()} scheduling selected this destination from {len(candidates)} eligible option(s): ${float(price):.6f} CPU/RAM estimate for {node.estimated_seconds}s work + {startup}s startup; execution readiness is separate"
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
        "compute_footprint": {"vcpu_seconds": sum(node.executable.resources.cpu_cores * (startup + node.estimated_seconds) for node in graph.nodes), "gib_seconds": sum(node.executable.resources.memory_gb * (startup + node.estimated_seconds) for node in graph.nodes), "basis": "Requested resources times declared work plus startup; allocated profiles can be larger. Not measured consumption"},
        "estimated_seconds_excluding_transfer": max(finish.values()), "transfers": transfers, "global_parallelism": parallelism,
        "nonlocal_storage_stages": sum(not candidate.get("storage_local") for candidate in assigned.values()),
        "storage_handoffs": {"read_maximum_bytes": sum(binding.maximum_bytes for node in graph.nodes for binding in node.inputs.values()),
            "write_maximum_bytes": sum(contract.maximum_bytes for node in graph.nodes for contract in node.outputs.values()),
            "verification_read_maximum_bytes": sum(contract.maximum_bytes for node in graph.nodes for contract in node.outputs.values()),
            "pricing_status": "unpriced", "path": "Every stage reads/writes shared S3; coordinator verification reads every output. Co-located stages still use storage handoffs"},
        "execution_ready": all(item["execution_ready"] for item in assignments)}


def build_workflow_plans(graph, choices, specification, *, ttl=600, parallelism=2, startup=60):
    providers = sorted({c["provider"] for candidates in choices.values() for c in candidates})
    ready = {node: [candidate for candidate in candidates if candidate["execution_ready"]] for node, candidates in choices.items()}
    baselines = [plan for provider in providers if (plan := schedule_workflow(graph, ready, only_provider=provider, parallelism=parallelism, startup=startup))]
    advisory_baselines = [plan for provider in providers if (plan := schedule_workflow(graph, choices, only_provider=provider, parallelism=parallelism, startup=startup))]
    proposals = [("Single-cloud parallel baseline", plan) for plan in baselines]
    proposals.extend(("Advisory single-cloud comparison", plan) for provider in providers if (plan := schedule_workflow(graph, choices, only_provider=provider, parallelism=parallelism, startup=startup)))
    proposals.extend((title, plan) for mode, title in (("cost", "Lower estimated compute"), ("time", "Earlier estimated finish"), ("locality", "Prefer the shared-storage region"))
        if (plan := schedule_workflow(graph, choices, objective=mode, parallelism=parallelism, startup=startup)))
    proposals.extend((title, plan) for mode, title in (("cost", "Lower compute with configured executors"), ("time", "Earlier finish with configured executors"), ("locality", "Shared-storage region with configured executors"))
        if (plan := schedule_workflow(graph, ready, objective=mode, parallelism=parallelism, startup=startup)))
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
        results.append({**plan, "title": title, "graph_sha256": graph.fingerprint(), "expires_at": (datetime.now(timezone.utc) + timedelta(seconds=ttl)).isoformat(),
            "cost_scope": "CPU and memory list prices using declared stage timings; all other costs excluded", "unknown_costs": unknown,
            "budget_status": budget, "deadline_status": "unverifiable" if specification.deadline_seconds else "not_set",
            "allocatable": plan["execution_ready"] and maximum is None and specification.deadline_seconds is None,
            "allocation_blockers": ([] if plan["execution_ready"] else ["Compatible cloud execution configuration is not verified"]) + (["The total budget cannot be verified with missing costs"] if maximum is not None else []) + (["The deadline cannot be verified with missing transfer timing"] if specification.deadline_seconds else []),
            "baselines": [{"provider": baseline["assignments"][0]["provider"], "compute_usd": baseline["compute_usd"], "estimated_seconds_excluding_transfer": baseline["estimated_seconds_excluding_transfer"], "global_parallelism": parallelism, "execution_ready": baseline["execution_ready"]} for baseline in (baselines if plan["execution_ready"] else advisory_baselines)],
            "method": "Deterministic bounded list-scheduling heuristic; identical global concurrency for mixed and single-cloud alternatives",
            "timing_source": "Operator-declared stage estimates; no provider-specific performance advantage measured. Waiting behind other workflows is excluded"})
    for result in results:
        baseline = min(result["baselines"], key=lambda value: value["compute_usd"], default=None)
        result["estimated_savings"] = None if baseline is None else {"baseline_provider": baseline["provider"], "baseline_compute_usd": baseline["compute_usd"],
            "compute_usd": round(baseline["compute_usd"] - result["compute_usd"], 8),
            "percent": round(100 * (baseline["compute_usd"] - result["compute_usd"]) / baseline["compute_usd"], 2) if baseline["compute_usd"] > 0 else None,
            "scope": "Compute estimate only against the lowest-compute single-cloud parallel baseline; execution readiness is reported separately. Excludes unpriced costs and is not billed savings"}
    results.sort(key=lambda plan: (plan["compute_usd"], plan["estimated_seconds_excluding_transfer"], plan["nonlocal_storage_stages"], plan["title"]))
    for index, result in enumerate(results):
        providers = {item["provider"] for item in result["assignments"]}
        result["recommended"] = index == 0
        result["placement_summary"] = ("One cloud" if len(providers) == 1 else str(len(providers)) + " clouds") + "; " + str(len(graph.nodes)) + " executable part(s); " + str(result["peak_parallel_workers"]) + " peak concurrent worker(s)"
        result["recommendation_reason"] = "Lowest estimated CPU/RAM cost among generated alternatives; transfer, storage and actual performance remain unverified" if index == 0 else "Alternative placement; compare estimated compute cost, schedule and readiness"
    return results

