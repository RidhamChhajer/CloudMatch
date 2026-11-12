from types import SimpleNamespace
import yaml
from cloudmatch.analysis import analyze
from cloudmatch.database import Asset, Membership
from cloudmatch.decomposition import Program
from cloudmatch.schemas import TaskSubmission, WorkflowGraph
from test_identity import identity_client, login_cookie
from sqlalchemy import select


def program(family="batch"):
    stage = {"executable": {"image": "registry.example/company/program@sha256:" + "a" * 64, "command": ["python", "-m", "company.program"]}, "estimated_seconds": 60}
    return Program(id="approved-program", name="Approved program", family=family, input_format="csv",
        prepared={"format": "csv", "maximum_bytes": 10000}, result={"format": "json", "maximum_bytes": 10000},
        model={"format": "binary", "maximum_bytes": 10000} if family == "experiments" else None,
        records_per_batch=2, stages={role: stage for role in (("prepare", "process", "integrate") if family == "batch" else ("prepare", "train", "evaluate", "integrate"))})


def asset():
    return SimpleNamespace(id="dataset", name="dataset.csv", sha256="b" * 64, version_id="v1", status="verified", size_bytes=100,
        inspection={"format": "csv", "records": 5, "columns": ["feature", "target"]})


def test_batch_and_independent_training_campaigns_decompose_without_user_shard_counts():
    request = TaskSubmission(name="Batch scoring", objective="Score each dataset record using the approved model", program_id="approved-program")
    result = analyze(request, [asset()], {"approved-program": program()})
    graph = WorkflowGraph.model_validate(result["graph"])
    assert result["status"] == "ready_to_compare" and len(graph.nodes) == 5
    assert graph.predecessors()["integrate"] == {"batch-1", "batch-2", "batch-3"}
    assert graph.nodes[0].parameters["batches"] == 3
    request.parameters = {"trials": [{"learning_rate": .01}, {"learning_rate": .02}]}
    result = analyze(request, [asset()], {"approved-program": program("experiments")})
    graph = WorkflowGraph.model_validate(result["graph"])
    assert graph.predecessors()["trial-1"] == {"prepare"}
    assert graph.predecessors()["evaluate-1"] == {"prepare", "trial-1"}
    assert graph.predecessors()["integrate"] == {"evaluate-1", "evaluate-2"}
    # One independent trial is valid; the broker does not invent more work.
    request.parameters = {"trials": [{}]}
    assert len(analyze(request, [asset()], {"approved-program": program("experiments")})["graph"]["nodes"]) == 4


def test_unknown_or_incomplete_work_never_invents_a_runnable_plan():
    request = TaskSubmission(name="Unknown", objective="Make the company's application faster")
    result = analyze(request, [], {})
    assert result["status"] == "needs_information" and result["graph"] is None
    assert {item["field"] for item in result["questions"]} == {"program_id", "asset_ids"}
    request.program_id = "approved-program"
    request.parameters = {"partitions": 100}
    assert analyze(request, [asset()], {"approved-program": program()})["status"] == "needs_information"
    request.parameters = {}
    pending = asset(); pending.status = "quarantined"
    assert analyze(request, [pending], {"approved-program": program()})["graph"] is None


def test_real_intake_scopes_assets_persists_graph_and_starts_zero_attempts(identity_client, tmp_path):
    client = identity_client; login_cookie(client)
    (tmp_path / "programs.yaml").write_text(yaml.safe_dump([program().model_dump(mode="json")]), encoding="utf-8")
    client.app.state.settings.config_dir = tmp_path
    with client.app.state.sessions() as db:
        db.add_all([Asset(id="dataset", project_id="a", name="data.csv", object_key="a/input", size_bytes=100, sha256="b" * 64,
            version_id="v1", status="verified", inspection={"format": "csv", "records": 5}),
            Asset(id="private-b", project_id="b", name="private.csv", object_key="b/input", size_bytes=100, sha256="b" * 64)])
        db.commit()
    payload = {"name": "Score records", "objective": "Score our dataset with our approved model", "program_id": "approved-program", "asset_ids": ["private-b"]}
    assert client.post("/api/v1/tasks", json=payload).status_code == 404
    payload["asset_ids"] = ["dataset"]
    result = client.post("/api/v1/tasks", json=payload)
    assert result.status_code == 201, result.text
    task = result.json()
    assert task["status"] == "ready_to_compare" and len(task["analysis"]["graph"]["nodes"]) == 5
    assert task["parts"] == [] and task["plans"] == [] and task["approved_plan_id"] is None
    summary = client.get("/api/v1/tasks").json()[0]
    assert set(summary) == {"id", "name", "status", "created_at", "family", "kind"}
    assert summary["family"] == "batch"
    assert client.get(f"/api/v1/tasks/{task['id']}").json()["analysis"]["graph_sha256"] == task["analysis"]["graph_sha256"]
    assert client.delete("/api/v1/assets/dataset").json()["error"]["code"] == "asset_in_use"
    comparison = client.post(f"/api/v1/tasks/{task['id']}/compare")
    assert comparison.status_code == 200 and comparison.json()["task"]["plans"] == []
    assert client.post(f"/api/v1/tasks/{task['id']}/approve", json={"plan_id": "none"}).status_code == 403
    with client.app.state.sessions() as db:
        db.scalar(select(Membership).where(Membership.subject == "alice")).role = "administrator"
        db.commit()
    assert client.post(f"/api/v1/tasks/{task['id']}/cancel").json()["status"] == "cancelled"
