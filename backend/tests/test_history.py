from cloudmatch.database import Task
from test_identity import identity_client, login_cookie


def test_preserved_results_are_readable_and_cannot_launch_new_legacy_work(identity_client):
    client = identity_client; login_cookie(client)
    with client.app.state.sessions() as db:
        task = Task(project_id="a", name="Earlier user task", options={}, headers=[], row_count=1, input_bytes=1,
            input_sha256="a" * 64, status="succeeded", result={"rows": 1, "values": {"=untrusted cell": "1"}})
        db.add(task); db.commit(); identifier = task.id
    assert client.get(f"/api/v1/tasks/{identifier}").status_code == 200
    result = client.get(f"/api/v1/tasks/{identifier}/result/csv")
    assert result.status_code == 200 and "'=untrusted cell" in result.text
    assert client.post(f"/api/v1/tasks/{identifier}/compare").status_code == 409
    assert client.post("/api/v1/tasks/upload", content=b"no legacy worker").status_code in (403, 405)
