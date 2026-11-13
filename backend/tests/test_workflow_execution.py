import base64
import hashlib
import io
import json
import time
from urllib.parse import unquote, urlsplit
import yaml
from botocore.response import StreamingBody
from botocore.stub import Stubber
from sqlalchemy import select
from cloudmatch.database import Asset, Attempt, Membership, NodeOutput, Part, ServiceHeartbeat
from cloudmatch.service import Coordinator
from cloudmatch.worker import run_artifact_job
from test_assets import identity_client, setup_store
from test_analysis import program


class Worker:
    """Injected provider boundary; actual program processes are tested below."""
    def __init__(self, provider):
        self.provider, self.calls, self.states, self.cancelled = provider, [], {}, []
        self.uncertain = False

    def submit(self, attempt, job, environment=None):
        self.calls.append((attempt.id, environment))
        identifier = self.provider + "-" + attempt.id
        self.states[identifier] = "running"
        if self.uncertain:
            raise TimeoutError("Accepted response lost")
        return identifier

    def verify_submission(self, identifier, attempt_id, token):
        return identifier in self.states and any(own == attempt_id and environment["CLOUDMATCH_WORKER_TOKEN"] == token for own, environment in self.calls)

    def get_status(self, attempt):
        return self.states[attempt.provider_job_id]

    def cancel(self, identifier):
        self.cancelled.append(identifier)
        self.states[identifier] = "cancelled"


def configured(client, tmp_path, monkeypatch, family="batch"):
    sdk = setup_store(client)
    configured = program(family)
    if family == "experiments":
        configured.stages["train"].executable.resources.cpu_cores = 2
    (tmp_path / "programs.yaml").write_text(yaml.safe_dump([configured.model_dump(mode="json")]), encoding="utf-8")
    settings = client.app.state.settings
    settings.config_dir, settings.execution_mode = tmp_path, "real"
    settings.artifact_limit_bytes, settings.project_storage_bytes = 100000, 1000000
    settings.maximum_task_compute_usd = 100  # Isolated fixture prices are deliberately large.
    registry = client.app.state.adapters; registry.mode = "real"
    workers = {"aws:region": Worker("aws"), "gcp:region": Worker("gcp")}
    registry.real = workers
    templates = [{"id": provider + ":region", "provider": provider, "region": "region", "image": configured.stages["prepare"].executable.image,
        "protocol": "artifact-v1", "cpu_cores": 2 if family == "experiments" and provider == "gcp" else 1, "memory_gb": 2, "command": ["python", "-m", "cloudmatch.worker"], "revision": "immutable-1"} for provider in ("aws", "gcp")]
    monkeypatch.setattr("cloudmatch.service.templates", lambda registry: templates)
    monkeypatch.setattr("cloudmatch.operations.templates", lambda registry: templates)
    monkeypatch.setattr(client.app.state.signals, "candidates", lambda job: [{"id": provider + ":region", "provider": provider, "region": "region", "country_code": "IN", "cost": rate,
        "provenance": {"cost": {"source": "public_price_api", "observed_at": "2026-11-12T00:00:00+00:00", "stale": False, "source_url": "https://pricing.example/isolated-fixture"}}} for provider, rate in (("aws", .001), ("gcp", .002))])
    raw = b'n\n1\n2\n3\n4\n5\n' if family == "batch" else b'x,y\n1,3\n2,5\n3,7\n4,9\n5,11\n'
    with client.app.state.sessions() as db:
        db.add(ServiceHeartbeat(name="coordinator", observed_at=time.time(), build_id="isolated-test"))
        db.scalar(select(Membership).where(Membership.subject == "alice")).role = "administrator"
        db.add(Asset(id="dataset", project_id="a", name="data.csv", object_key="input", size_bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
            version_id="v1", status="verified", inspection={"format": "csv", "records": 5}))
        db.commit()
    response = client.post("/api/v1/tasks", json={"name": "Company task", "objective": "Calculate the result for our supplied dataset", "program_id": configured.id, "asset_ids": ["dataset"],
        "parameters": {} if family == "batch" else {"trials": [{"regularization": 0}, {"regularization": 1}]}})
    assert response.status_code == 201, response.text
    identifier = response.json()["id"]
    compared = client.post(f"/api/v1/tasks/{identifier}/compare")
    assert compared.status_code == 200, compared.text
    assert not any(worker.calls for worker in workers.values())
    plan = next(plan for plan in compared.json()["task"]["plans"] if plan["snapshot"]["allocatable"])
    return sdk, workers, identifier, plan, {"input": raw}


def approve(client, identifier, plan):
    response = client.post(f"/api/v1/tasks/{identifier}/approve", json={"plan_id": plan["id"], "review_acknowledged": True})
    assert response.status_code == 200, response.text
    return response.json()


def test_real_program_outputs_flow_through_dependencies_and_final_manifest(identity_client, tmp_path, monkeypatch):
    client = identity_client
    sdk, workers, identifier, plan, objects = configured(client, tmp_path, monkeypatch)
    task = approve(client, identifier, plan)
    assert len(task["parts"]) == 5
    assert len(approve(client, identifier, plan)["parts"]) == 5
    program_file = tmp_path / "actual_program.py"
    program_file.write_text('''import csv, io, json, os
from pathlib import Path
job = json.loads(Path(os.environ["CLOUDMATCH_JOB_MANIFEST"]).read_text())
role = job["parameters"]["role"]
if role == "prepare":
    rows = list(csv.DictReader(Path(job["inputs"]["dataset"]["path"]).read_text().splitlines()))
    count = job["parameters"]["batches"]
    for index, output in enumerate(job["outputs"].values()):
        text = io.StringIO(); writer = csv.DictWriter(text, fieldnames=["n"]); writer.writeheader(); writer.writerows(rows[index::count])
        Path(output["path"]).write_text(text.getvalue())
elif role == "process":
    rows = list(csv.DictReader(Path(job["inputs"]["data"]["path"]).read_text().splitlines()))
    Path(job["outputs"]["result"]["path"]).write_text(json.dumps({"sum":sum(int(row["n"]) for row in rows),"count":len(rows)}))
else:
    results = [json.loads(Path(item["path"]).read_text()) for item in job["inputs"].values()]
    Path(job["outputs"]["result"]["path"]).write_text(json.dumps({"sum":sum(item["sum"] for item in results),"count":sum(item["count"] for item in results)}))
''', encoding="utf-8")
    result = complete(client, sdk, workers, identifier, objects, program_file)
    assert result == {"sum": 15, "count": 5}
    assert sum(len(worker.calls) for worker in workers.values()) == 5


def complete(client, sdk, workers, identifier, objects, program_file):
    import sys
    for _ in range(12):
        client.app.state.tick()
        task = client.get(f"/api/v1/tasks/{identifier}").json()
        if task["status"] == "succeeded":
            break
        for part in task["parts"]:
            attempt = part["attempts"][0]
            if attempt["status"] != "running":
                continue
            with client.app.state.sessions() as db:
                token = Coordinator(db, client.app.state.settings, client.app.state.signals, client.app.state.adapters).token(attempt["id"])
            headers = {"Authorization": "Bearer " + token}
            prefix = "/api/v1/worker/" + attempt["id"]
            response = client.get(prefix + "/input", headers=headers)
            assert response.status_code == 200, response.text
            job = response.json()
            # Use the real isolated fixture program in place of the approved
            # image's Python module; all manifest/byte/HTTP contracts stay real.
            job["command"] = [sys.executable, str(program_file)]
            def transport(request, **kwargs):
                key = unquote(urlsplit(request if isinstance(request, str) else request.full_url).path).lstrip("/")
                if isinstance(request, str):
                    return io.BytesIO(objects[key])
                objects[key] = request.data.read()
                return io.BytesIO(b"")
            def exchange(path, payload):
                if path != "/result":
                    result = client.post(prefix + path, json=payload, headers=headers)
                    assert result.status_code == 200, result.text
                    return result.json()
                with client.app.state.sessions() as db, Stubber(sdk) as stub:
                    for link in db.scalars(select(NodeOutput).where(NodeOutput.part_id == part["id"])):
                        asset = db.get(Asset, link.asset_id); raw = objects[asset.object_key]
                        stub.add_response("head_object", {"ContentLength": len(raw), "ChecksumSHA256": base64.b64encode(hashlib.sha256(raw).digest()).decode(), "VersionId": "version-" + asset.id, "ServerSideEncryption": "AES256"},
                            {"Bucket": "private-test-assets", "Key": asset.object_key, "ChecksumMode": "ENABLED"})
                        stub.add_response("get_object", {"Body": StreamingBody(io.BytesIO(raw), len(raw))}, {"Bucket": "private-test-assets", "Key": asset.object_key, "VersionId": "version-" + asset.id})
                    result = client.post(prefix + path, json=payload, headers=headers)
                    assert result.status_code == 200, result.text
                    stub.assert_no_pending_responses()
                assert client.post(prefix + path, json=payload, headers=headers).json() == {"saved": True}
                return result.json()
            run_artifact_job(job, exchange, transport)
            log = client.get(f"/api/v1/attempts/{attempt['id']}/logs")
            assert log.status_code == 200 and log.json()["available"]
            assert "log_text" not in client.get(f"/api/v1/tasks/{identifier}").text
            workers[attempt["candidate_id"]].states[attempt["provider_job_id"]] = "succeeded"
    assert task["status"] == "succeeded", task
    link = client.get(f"/api/v1/tasks/{identifier}/outputs/result")
    assert link.status_code == 200
    key = unquote(urlsplit(link.json()["url"]).path).lstrip("/")
    return json.loads(objects[key])


def test_independent_cpu_training_evaluation_and_report_use_actual_model_outputs(identity_client, tmp_path, monkeypatch):
    client = identity_client
    sdk, workers, identifier, plan, objects = configured(client, tmp_path, monkeypatch, "experiments")
    approve(client, identifier, plan)
    program_file = tmp_path / "training_program.py"
    program_file.write_text('''import csv, json, os, statistics
from pathlib import Path
job = json.loads(Path(os.environ["CLOUDMATCH_JOB_MANIFEST"]).read_text())
role = job["parameters"]["role"]
if role == "prepare":
    Path(job["outputs"]["dataset"]["path"]).write_bytes(Path(job["inputs"]["dataset"]["path"]).read_bytes())
elif role in ("train", "evaluate"):
    rows = list(csv.DictReader(Path(job["inputs"]["dataset"]["path"]).read_text().splitlines()))
    x, y = [float(row["x"]) for row in rows], [float(row["y"]) for row in rows]
    if role == "train":
        slope, intercept = statistics.linear_regression(x, y)
        slope = slope / (1 + job["parameters"]["trial"]["regularization"])
        Path(job["outputs"]["model"]["path"]).write_text(json.dumps({"slope":slope,"intercept":intercept}))
    else:
        model = json.loads(Path(job["inputs"]["model"]["path"]).read_text())
        error = sum((model["slope"]*a+model["intercept"]-b)**2 for a,b in zip(x,y))/len(x)
        Path(job["outputs"]["metrics"]["path"]).write_text(json.dumps({"mse":error,"trial":job["parameters"]["trial"]}))
else:
    metrics = {name:json.loads(Path(item["path"]).read_text()) for name,item in job["inputs"].items()}
    Path(job["outputs"]["result"]["path"]).write_text(json.dumps({"winner":min(metrics,key=lambda name:metrics[name]["mse"]),"metrics":metrics}))
''', encoding="utf-8")
    result = complete(client, sdk, workers, identifier, objects, program_file)
    # y=2x+1: the independent reference is exact, without training code reuse.
    assert result["winner"] == "trial_0"
    assert result["metrics"]["trial_0"]["mse"] == 0
    assert result["metrics"]["trial_1"]["mse"] == 11
    assert sum(len(worker.calls) for worker in workers.values()) == 6
    assert all(worker.calls for worker in workers.values())


def test_lost_submission_stays_uncertain_and_cancel_intent_survives(identity_client, tmp_path, monkeypatch):
    client = identity_client
    _, workers, identifier, plan, _ = configured(client, tmp_path, monkeypatch)
    approve(client, identifier, plan)
    for worker in workers.values():
        worker.uncertain = True
    client.app.state.tick()
    task = client.get(f"/api/v1/tasks/{identifier}").json()
    assert task["status"] == "needs_attention"
    assert sum(len(worker.calls) for worker in workers.values()) == 1

    assert client.post(f"/api/v1/tasks/{identifier}/cancel", json={}).status_code == 200
    for _ in range(2):
        client.app.state.tick()
    task = client.get(f"/api/v1/tasks/{identifier}").json()
    assert task["cancel_requested"] and task["status"] == "needs_attention"
    assert sum(len(worker.calls) for worker in workers.values()) == 1
    uncertain = task["parts"][0]["attempts"][0]
    endpoint = f"/api/v1/attempts/{uncertain['id']}/reconcile"
    assert client.post(endpoint, json={"provider_job_id": "another-project-job"}).status_code == 409
    own_id = uncertain["candidate_id"].split(":")[0] + "-" + uncertain["id"]
    assert client.post(endpoint, json={"provider_job_id": own_id}).status_code == 200
    client.app.state.tick()
    assert client.get(f"/api/v1/tasks/{identifier}").json()["status"] == "cancelled"
    assert sum(len(worker.calls) for worker in workers.values()) == 1


def test_missing_output_blocks_dependents_and_stale_coordinator_blocks_approval(identity_client, tmp_path, monkeypatch):
    client = identity_client
    _, workers, identifier, plan, _ = configured(client, tmp_path, monkeypatch)
    with client.app.state.sessions() as db:
        db.get(ServiceHeartbeat, "coordinator").observed_at = time.time() - 121
        db.commit()
    assert client.post(f"/api/v1/tasks/{identifier}/approve", json={"plan_id": plan["id"], "review_acknowledged": True}).json()["error"]["code"] == "coordinator_unavailable"
    with client.app.state.sessions() as db:
        assert list(db.scalars(select(Attempt))) == []
        db.get(ServiceHeartbeat, "coordinator").observed_at = time.time()
        db.commit()
    approve(client, identifier, plan)
    client.app.state.tick()
    task = client.get(f"/api/v1/tasks/{identifier}").json()
    first = task["parts"][0]["attempts"][0]
    workers[first["candidate_id"]].states[first["provider_job_id"]] = "succeeded"
    # A successful container exit without a verified artifact is a failed stage.
    client.app.state.tick()
    assert client.get(f"/api/v1/tasks/{identifier}").json()["status"] == "failed"
    assert sum(len(worker.calls) for worker in workers.values()) == 1
    assert client.get(f"/api/v1/tasks/{identifier}/outputs/result").status_code == 409


def test_reduced_capacity_requires_recomparison_and_billing_floor_keeps_its_actual_rate(identity_client, tmp_path, monkeypatch):
    client = identity_client
    _, workers, identifier, old_plan, _ = configured(client, tmp_path, monkeypatch)
    settings = client.app.state.settings
    settings.maximum_active_attempts = 1
    response = client.post(f"/api/v1/tasks/{identifier}/approve", json={"plan_id": old_plan["id"], "review_acknowledged": True})
    assert response.status_code == 409 and response.json()["error"]["code"] == "plan_changed"
    compared = client.post(f"/api/v1/tasks/{identifier}/compare").json()["task"]["plans"]
    current = next(plan for plan in compared if plan["snapshot"]["global_parallelism"] == 1)
    assert current["snapshot"]["estimated_seconds_excluding_transfer"] == 600
    assert all(baseline["global_parallelism"] == 1 for baseline in current["snapshot"]["baselines"])

    short = program()
    for stage in short.stages.values():
        stage.estimated_seconds = 1
        stage.executable.resources.timeout_seconds = 60
    (tmp_path / "programs.yaml").write_text(yaml.safe_dump([short.model_dump(mode="json")]), encoding="utf-8")
    settings.worker_startup_seconds, settings.maximum_task_compute_usd = 1, .02
    task = client.post("/api/v1/tasks", json={"name": "Short batch", "objective": "Process the dataset with the short approved program", "program_id": short.id, "asset_ids": ["dataset"]}).json()
    plans = client.post(f"/api/v1/tasks/{task['id']}/compare").json()["task"]["plans"]
    plan = next(item for item in plans if item["snapshot"]["allocatable"])
    # A sixty-second minimum bill does not multiply the rate of a two-second estimate.
    assert plan["snapshot"]["compute_usd"] == .005
    approve(client, task["id"], plan)
    assert not any(worker.calls for worker in workers.values())


def test_requirements_are_explicit_and_acknowledged_before_allocation(identity_client,tmp_path,monkeypatch):
    _,workers,identifier,plan,_=configured(identity_client,tmp_path,monkeypatch)
    task=identity_client.get(f"/api/v1/tasks/{identifier}").json()
    assert "not an enforced policy" in task["analysis"]["requirements_review"]["description_evaluation"]
    denied=identity_client.post(f"/api/v1/tasks/{identifier}/approve",json={"plan_id":plan["id"]})
    assert denied.status_code==409 and denied.json()["error"]["code"]=="review_required"
    assert not identity_client.get(f"/api/v1/tasks/{identifier}").json()["parts"]
    assert not any(worker.calls for worker in workers.values())
    assert approve(identity_client,identifier,plan)["approved_plan_id"]==plan["id"]
