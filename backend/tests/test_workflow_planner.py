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
