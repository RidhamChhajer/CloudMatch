"""Graph acceptance must reject plans that could spend money on invalid work."""
import copy
import pytest
from pydantic import ValidationError
from cloudmatch.schemas import TaskSubmission, WorkflowGraph


def graph_spec():
    artifact = {"format": "json", "maximum_bytes": 1024}
    executable = {"image": "registry.example/company/worker@sha256:" + "a" * 64, "command": ["python", "-m", "company_worker"]}
    def node(identifier, sources):
        return {"id": identifier, "label": identifier, "task_type": "integration" if identifier == "report" else "batch", "executable": executable, "estimated_seconds": 60,
            "inputs": {name: {**artifact, **source} for name, source in sources.items()}, "outputs": {"result": artifact}}
    return {"strategy": "experiment-campaign/1", "nodes": [node("prepare", {"data": {"asset_id": "asset"}}),
        node("trial-a", {"data": {"node_id": "prepare", "output": "result"}}),
        node("trial-b", {"data": {"node_id": "prepare", "output": "result"}}),
        node("report", {"a": {"node_id": "trial-a", "output": "result"}, "b": {"node_id": "trial-b", "output": "result"}})],
        "final_outputs": {"report": {**artifact, "node_id": "report", "output": "result"}}}


def test_parallel_and_sequential_graph_has_reproducible_execution_contract():
    graph = WorkflowGraph.model_validate(graph_spec())
    assert graph.predecessors() == {"prepare": set(), "trial-a": {"prepare"}, "trial-b": {"prepare"}, "report": {"trial-a", "trial-b"}}
    assert WorkflowGraph.model_validate_json(graph.model_dump_json()).fingerprint() == graph.fingerprint()
    changed = graph_spec(); changed["nodes"][1]["parameters"] = {"learning_rate": .01}
    assert WorkflowGraph.model_validate(changed).fingerprint() != graph.fingerprint()


def test_invalid_graphs_cannot_reach_planning_or_approval():
    cases = []
    graph = graph_spec(); graph["nodes"][0]["depends_on"] = ["report"]; cases.append(graph)
    graph = graph_spec(); graph["nodes"][1]["inputs"]["data"]["node_id"] = "missing"; cases.append(graph)
    graph = graph_spec(); graph["nodes"][1]["inputs"]["data"]["output"] = "missing"; cases.append(graph)
    graph = graph_spec(); graph["nodes"][1]["inputs"]["data"]["format"] = "csv"; cases.append(graph)
    graph = graph_spec(); graph["nodes"][1]["inputs"]["data"]["maximum_bytes"] = 1; cases.append(graph)
    graph = graph_spec(); graph["nodes"].append(copy.deepcopy(graph["nodes"][1])); cases.append(graph)
    graph = graph_spec(); graph["nodes"][1]["id"] = "unused"; graph["nodes"][3]["inputs"]["a"]["node_id"] = "trial-b"; cases.append(graph)
    graph = graph_spec(); graph["nodes"][0]["executable"]["image"] = "company/worker:latest"; cases.append(graph)
    graph = graph_spec(); graph["final_outputs"]["report"] = {"asset_id": "asset", "format": "json", "maximum_bytes": 1024}; cases.append(graph)
    for graph in cases:
        with pytest.raises(ValidationError):
            WorkflowGraph.model_validate(graph)


def test_intake_accepts_incomplete_requests_without_inventing_code_and_bounds_metadata():
    task = TaskSubmission(name="Model campaign", objective="Compare training configurations for our existing model")
    assert task.program_id is None and task.asset_ids == []
    for invalid in ({"parameters": {"learning_rate": float("nan")}}, {"asset_ids": ["same", "same"]},
        {"parameters": {"dataset": "x" * 17000}}, {"allowed_countries": ["india"]}, {"maximum_total_usd": float("inf")}):
        with pytest.raises(ValidationError):
            TaskSubmission(name="A task", objective="Train an approved model", **invalid)


def test_workflow_rejects_estimated_work_beyond_node_timeout():
    import pytest
    from pydantic import ValidationError
    from cloudmatch.schemas import WorkflowGraph
    raw = graph_spec()
    raw["nodes"][0]["estimated_seconds"] = 900
    raw["nodes"][0]["executable"]["resources"] = {"timeout_seconds": 60}
    with pytest.raises(ValidationError, match="estimated work exceeds its runtime timeout"):
        WorkflowGraph.model_validate(raw)


def test_openapi_documents_responses_auth_and_actual_error_envelope(client):
    schema=client.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["LocalWorkspaceKey"]["name"]=="X-API-Key"
    submit=schema["paths"]["/api/v1/tasks"]["post"]
    assert "TaskResponse" in str(submit["responses"]["201"])
    assert "ErrorResponse" in str(submit["responses"]["422"])
    assert submit["security"]==[{"LocalWorkspaceKey":[]}]
