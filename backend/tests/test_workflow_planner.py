from cloudmatch.planner import build_workflow_plans, schedule_workflow
from cloudmatch.schemas import TaskSubmission, WorkflowGraph
from test_workflow_contract import graph_spec


def candidates(graph):
    return {node.id: [{"id": provider + ":region", "provider": provider, "region": "region", "cost_per_second": rate,
        "billing_floor_seconds": 60, "slots": 2, "execution_ready": False, "evidence": {"source": "isolated_test_fixture"}} for provider, rate in (("aws", .001), ("gcp", .002))] for node in graph.nodes}


def test_single_cloud_remains_valid_and_uses_a_fair_parallel_baseline():
    graph = WorkflowGraph.model_validate(graph_spec()); choices = candidates(graph)
    submission = TaskSubmission(name="Workflow", objective="Process the company's dataset", maximum_total_usd=1)
    plans = build_workflow_plans(graph, choices, submission, startup=0)
    assert plans and len({item["candidate_id"] for item in plans[0]["assignments"]}) == 1
    assignments = {item["node_id"]: item for item in plans[0]["assignments"]}
    assert assignments["trial-a"]["estimated_start_seconds"] == assignments["trial-b"]["estimated_start_seconds"] == 60
    assert assignments["report"]["estimated_start_seconds"] == 120
    assert plans[0]["estimated_seconds_excluding_transfer"] == 180
    assert plans[0]["compute_usd"] == .24
    assert plans[0]["storage_handoffs"]["read_maximum_bytes"] > 0
    assert plans[0]["storage_handoffs"]["write_maximum_bytes"] > 0
    assert plans[0]["storage_handoffs"]["pricing_status"] == "unpriced"
    assert all(baseline["global_parallelism"] == 2 for baseline in plans[0]["baselines"])
    assert all(not plan["allocatable"] and plan["budget_status"] == "unverifiable" for plan in plans)


def test_mixed_cloud_dependencies_expose_transfer_uncertainty_and_missing_capability_blocks():
    graph = WorkflowGraph.model_validate(graph_spec()); choices = candidates(graph)
    choices["trial-a"] = [choices["trial-a"][1]]
    choices["trial-b"] = [choices["trial-b"][0]]
    plan = schedule_workflow(graph, choices, startup=0)
    assert plan["transfers"] and all(transfer["cost_usd"] is None and transfer["duration_seconds"] is None for transfer in plan["transfers"])
    assignments = {item["node_id"]: item for item in plan["assignments"]}
    for node, parents in graph.predecessors().items():
        assert all(assignments[node]["estimated_start_seconds"] >= assignments[parent]["estimated_finish_seconds"] for parent in parents)
    assert schedule_workflow(graph, choices, only_provider="aws") is None
    choices["prepare"] = []
    assert build_workflow_plans(graph, choices, TaskSubmission(name="Task", objective="Process records and integrate outputs")) == []


def test_decision_evidence_separates_parallelism_from_compute():
    graph = WorkflowGraph.model_validate(graph_spec())
    choices = candidates(graph)
    parallel = schedule_workflow(graph, choices, startup=0, parallelism=2)
    serial = schedule_workflow(graph, choices, startup=0, parallelism=1)
    assert parallel["peak_parallel_workers"] == 2
    assert serial["peak_parallel_workers"] == 1
    assert parallel["estimated_seconds_excluding_transfer"] < serial["estimated_seconds_excluding_transfer"]
    assert parallel["compute_footprint"] == serial["compute_footprint"]
    assert parallel["compute_footprint"]["vcpu_seconds"] == sum(n.executable.resources.cpu_cores * n.estimated_seconds for n in graph.nodes)
    plans = build_workflow_plans(graph, choices, TaskSubmission(name="Task", objective="Allocate independent processing work"))
    assert sum(p["recommended"] for p in plans) == 1
    assert plans[0]["compute_usd"] == min(p["compute_usd"] for p in plans)
    assert all(a["placement_reason"] for p in plans for a in p["assignments"])


def test_multi_cloud_is_recommended_only_when_rates_justify_it():
    graph = WorkflowGraph.model_validate(graph_spec())
    choices = candidates(graph)
    for node, options in choices.items():
        for option in options:
            option["cost_per_second"] = .001 if (option["provider"] == "gcp") == (node == "trial-b") else .01
    plans = build_workflow_plans(graph, choices, TaskSubmission(name="Task", objective="Allocate heterogeneous company stages"), startup=0)
    assert {a["provider"] for a in plans[0]["assignments"]} == {"aws", "gcp"}
    assert plans[0]["estimated_savings"]["compute_usd"] > 0
    assert plans[0]["peak_parallel_workers"] == 2


def test_deadline_keeps_known_modeled_miss_separate_from_uncertainty():
    graph=WorkflowGraph.model_validate(graph_spec())
    for deadline, expected, slack in [(120,"modeled_deadline_miss",-60),(180,"unverifiable",0),(600,"unverifiable",420)]:
        plans=build_workflow_plans(graph,candidates(graph),TaskSubmission(name="Deadline",objective="Allocate our dependent processing",deadline_seconds=deadline),startup=0)
        assert plans[0]["deadline_status"]==expected
        assert plans[0]["deadline_slack_seconds"]==slack
        assert not plans[0]["allocatable"]
        if slack<0: assert any("exceeds the deadline" in reason for reason in plans[0]["allocation_blockers"])


def test_explicit_cost_time_and_monetary_tradeoff_preferences():
    from cloudmatch.analysis import analyze
    image="registry.example/app@sha256:"+"a"*64
    common={"name":"Campaign","objective":"Allocate independent company batches", "container":{"image":image,"command":["run","{item}"],"independent_items":["a","b","c"],"independence_confirmed":True}}
    results={}
    for mode in ["cost","time","balanced"]:
        spec=TaskSubmission(**common,optimization=mode,time_value_usd_per_hour=1000 if mode=="balanced" else None)
        graph=WorkflowGraph.model_validate(analyze(spec,[],{})["graph"])
        choices=candidates(graph)
        for options in choices.values():
            options[0]["slots"]=1
            options[1]["slots"]=2
        results[mode]=build_workflow_plans(graph,choices,spec,startup=0)[0]
    assert results["time"]["estimated_seconds_excluding_transfer"] < results["cost"]["estimated_seconds_excluding_transfer"]
    assert results["time"]["compute_usd"] > results["cost"]["compute_usd"]
    assert results["balanced"]["estimated_seconds_excluding_transfer"] == results["time"]["estimated_seconds_excluding_transfer"]


def test_data_economics_counts_each_read_and_does_not_treat_missing_rates_as_free():
    from datetime import datetime,timezone
    graph=WorkflowGraph.model_validate(graph_spec())
    choices=candidates(graph)
    tariff=lambda rate:{"outbound_usd_per_gib":rate,"return_usd_per_gib":rate,"source_url":"https://example.com/operator-tariff","observed_at":datetime.now(timezone.utc).isoformat()}
    data={"id":"source","provider":"gcp","region":"region","read_gib_per_part":100,"storage_request_usd_per_run":0,"tariffs":{"aws:region":tariff(.1),"gcp:region":tariff(0)}}
    spec=TaskSubmission(name="Data",objective="Allocate data-heavy processing",external_data=[data])
    plans=build_workflow_plans(graph,choices,spec,startup=0)
    assert {a["provider"] for a in plans[0]["assignments"]}=={"gcp"}
    assert plans[0]["ranking_basis"]=="compute_plus_declared_data"
    aws=next(p for p in plans if all(a["provider"]=="aws" for a in p["assignments"]))
    assert aws["data_economics"]["modeled_data_usd"]==100*.1*len(graph.nodes)
    del data["tariffs"]["aws:region"]
    incomplete=build_workflow_plans(graph,choices,TaskSubmission(name="Data",objective="Allocate data-heavy processing",external_data=[data]),startup=0)
    assert all(p["ranking_basis"]=="compute_only" for p in incomplete)
    assert any(p["data_economics"]["missing"] for p in incomplete)
