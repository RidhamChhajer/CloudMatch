"""Native jobs must work without pretending to return verified dataset artifacts."""
import json
from types import SimpleNamespace
import httpx
from cloudmatch.schemas import WorkloadInput, TaskSubmission
from cloudmatch.analysis import analyze
from cloudmatch.providers import AWSAdapter
from cloudmatch.cloud_jobs import GCPAdapter, AzureAdapter
from cloudmatch.core import AWSDeployment, GCPDeployment, AzureDeployment
from test_aws import ECS
from test_workflow_execution import configured, approve
from test_assets import identity_client

IMAGE="registry.example/company/application@sha256:"+"b"*64


def test_native_job_needs_no_dataset_and_completes_only_on_provider_confirmation(identity_client,tmp_path,monkeypatch):
    client=identity_client
    _,workers,_,_,_=configured(client,tmp_path,monkeypatch)
    for worker in workers.values(): worker.validate=lambda job: None
    settings=client.app.state.settings
    settings.artifact_bucket=""
    settings.worker_callback_url=""
    payload={"name":"Existing application", "objective":"Run our existing finite application", "container":{"image":IMAGE,"command":["python","main.py"],"estimated_seconds":30}}
    created=client.post("/api/v1/tasks",json=payload)
    assert created.status_code==201,created.text
    task=created.json(); assert len(task["analysis"]["graph"]["nodes"])==1 and task["analysis"]["graph"]["final_outputs"]=={}
    compared=client.post(f"/api/v1/tasks/{task['id']}/compare")
    assert compared.status_code==200,compared.text
    plan=next(value for value in compared.json()["task"]["plans"] if value["snapshot"]["allocatable"])
    assert plan["snapshot"]["estimated_savings"]["scope"].startswith("Compute estimate only")
    approved=approve(client,task["id"],plan)
    assert approved["parts"][0]["attempts"][0]["native"]
    client.app.state.tick()
    assert client.get(f"/api/v1/tasks/{task['id']}").json()["status"]=="running"
    attempt=client.get(f"/api/v1/tasks/{task['id']}").json()["parts"][0]["attempts"][0]
    workers[attempt["candidate_id"]].states[attempt["provider_job_id"]]="succeeded"
    client.app.state.tick()
    assert client.get(f"/api/v1/tasks/{task['id']}").json()["status"]=="succeeded"
    assert client.get(f"/api/v1/tasks/{task['id']}/outputs/result").status_code==409
    constrained = client.post("/api/v1/tasks", json={**payload,"allowed_countries":["IN"]}).json()
    plans = client.post(f"/api/v1/tasks/{constrained['id']}/compare").json()["task"]["plans"]
    assert plans and all(not item["snapshot"]["allocatable"] for item in plans)
    assert all(any("data locations" in reason for reason in item["snapshot"]["allocation_blockers"]) for item in plans)


def test_native_aws_registers_approved_image_and_bounded_entrypoint_without_changing_base():
    client=ECS(); registered=[]
    def register(**kwargs): registered.append(kwargs); return {"taskDefinition":{"taskDefinitionArn":"arn:task:native"}}
    client.register_task_definition=register
    adapter=AWSAdapter(client,AWSDeployment(cluster="owned",task_definition="base",container_name="worker",subnets=["subnet"],security_groups=["sg"]))
    adapter.submit(SimpleNamespace(id="own-attempt"),WorkloadInput(name="Native",container_image=IMAGE,command=["python","app.py"],protocol="native-v1",timeout_seconds=60))
    assert registered[0]["containerDefinitions"][0]["image"]==IMAGE
    container=registered[0]["containerDefinitions"][0]
    assert container["entryPoint"]==["/bin/sh","-c"] and "sleep 60" in container["command"][0]
    assert client.requests[0]["taskDefinition"]=="arn:task:native"
    assert adapter.container["image"]=="python:3.12-slim"
    import os
    if os.name != "nt":
        import subprocess, sys
        timeout_script = container["command"][0].replace("sleep 60", "sleep 1")
        result = subprocess.run(["/bin/sh", "-c", timeout_script, "cloudmatch", sys.executable, "-c", "import time; time.sleep(60)"], timeout=10, capture_output=True)
        assert result.returncode == 124


def test_native_gcp_uses_attempt_unique_job_and_azure_uses_frozen_execution_override():
    name="projects/project/locations/asia-south1/jobs/base"; calls=[]
    container={"name":"worker","image":"base@sha256:"+"a"*64,"resources":{"limits":{"cpu":"1","memory":"2Gi"}}}
    definition={"etag":"r1","template":{"template":{"maxRetries":0,"containers":[container]}}}
    def respond(request):
        calls.append(request)
        if request.method=="POST" and request.url.path.endswith("/jobs"):
            body=json.loads(request.content); assert body["template"]["template"]["containers"][0]["image"]==IMAGE
            assert body["template"]["template"]["timeout"]=="60s"
            return httpx.Response(200,json={"done":True})
        if request.url.path.endswith(":run"): return httpx.Response(200,json={"name":"projects/project/locations/asia-south1/operations/run"})
        return httpx.Response(200,json=definition)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        base=GCPAdapter(client,lambda:"token","asia-south1",GCPDeployment(project="project",job="base"))
        adapter=base.for_attempt(SimpleNamespace(id="attempt"))
        adapter.submit(SimpleNamespace(id="attempt"),WorkloadInput(name="Native",container_image=IMAGE,command=["python","app.py"],protocol="native-v1",timeout_seconds=60))
        assert adapter.name.endswith("/cloudmatch-attempt") and base.name==name
    def azure(request):
        if request.url.path.endswith("/start"):
            body=json.loads(request.content); assert body["containers"][0]["image"]==IMAGE and body["containers"][0]["args"]==["app.py"]
            return httpx.Response(200,json={"name":"execution"})
        return httpx.Response(200,json={"location":"centralindia","properties":{"configuration":{"triggerType":"Manual","replicaRetryLimit":0,"replicaTimeout":60},"template":{"containers":[{"name":"worker","image":"base","resources":{"cpu":1,"memory":"2Gi"}}]}}})
    with httpx.Client(transport=httpx.MockTransport(azure)) as client:
        adapter=AzureAdapter(client,lambda:"token","centralindia",AzureDeployment(subscription="sub",resource_group="group",job="base"))
        assert "/executions/" in adapter.submit(SimpleNamespace(id="attempt"),WorkloadInput(name="Native",container_image=IMAGE,command=["python","app.py"],protocol="native-v1",timeout_seconds=60))


def test_recommendations_need_no_accounts_but_approval_does(identity_client, monkeypatch):
    from test_identity import login_cookie
    from cloudmatch.database import Attempt, CloudConnection, Membership
    from sqlalchemy import select, func
    client = identity_client
    login_cookie(client)
    settings = client.app.state.settings
    settings.workspace_clouds = True
    # Use an approver so rejection proves missing execution readiness, not role denial.
    with client.app.state.sessions() as db:
        db.scalar(select(Membership).where(Membership.subject == "alice")).role = "administrator"
        db.commit()
        assert db.scalar(select(func.count()).select_from(CloudConnection)) == 0
    monkeypatch.setattr(client.app.state.signals, "candidates", lambda job: [
        {"id": provider + ":region", "provider": provider, "region": "region", "country_code": "US", "cost": rate,
         "provenance": {"cost": {"source": "public_price_api", "stale": False, "observed_at": "2026-11-12T00:00:00Z"}}}
        for provider, rate in (("aws", .001), ("azure", .002), ("ibm", .003))])
    task = client.post("/api/v1/tasks", json={"name": "Unconnected comparison", "objective": "Run our finite application", "container": {"image": IMAGE, "command": ["python", "main.py"], "estimated_seconds": 60}}).json()
    result = client.post(f"/api/v1/tasks/{task['id']}/compare")
    assert result.status_code == 200, result.text
    plans = result.json()["task"]["plans"]
    assert {a["provider"] for p in plans for a in p["snapshot"]["assignments"]} == {"aws", "azure", "ibm"}
    assert all(not p["snapshot"]["allocatable"] for p in plans)
    assert all(p["snapshot"]["peak_parallel_workers"] == 1 and "parallel" not in p["snapshot"]["title"].lower() for p in plans)
    assert all(p["snapshot"]["estimated_savings"] is not None for p in plans)
    assert all(not b["execution_ready"] for p in plans for b in p["snapshot"]["baselines"])
    denied = client.post(f"/api/v1/tasks/{task['id']}/approve", json={"plan_id": plans[0]["id"]})
    assert denied.status_code == 409, denied.text
    with client.app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Attempt)) == 0


def test_independent_items_generate_real_parts_without_cloud_calls_until_approval(identity_client, tmp_path, monkeypatch):
    import pytest
    from pydantic import ValidationError
    from cloudmatch.schemas import ContainerJob
    from cloudmatch.analysis import analyze
    _, workers, _, _, _ = configured(identity_client, tmp_path, monkeypatch)
    for worker in workers.values(): worker.validate = lambda job: None
    items = ["batch-a", "batch-b; $(do-not-evaluate)"]
    container = {"image": IMAGE, "command": ["python", "process.py", "--item", "{item}"], "independent_items": items, "independence_confirmed": True, "estimated_seconds": 30}
    payload = {"name": "Independent processing", "objective": "Allocate each independent batch", "container": container}
    response = identity_client.post("/api/v1/tasks", json=payload)
    assert response.status_code == 201, response.text
    task = response.json()
    graph = task["analysis"]["graph"]
    assert len(graph["nodes"]) == 2
    assert [n["executable"]["command"][-1] for n in graph["nodes"]] == items
    assert all(not n["depends_on"] and not n["inputs"] for n in graph["nodes"])
    assert "developer-declared" in task["analysis"]["decomposition_reason"]
    assert analyze(TaskSubmission(**payload), [], {})["graph_sha256"] == task["analysis"]["graph_sha256"]
    compared = identity_client.post(f"/api/v1/tasks/{task['id']}/compare")
    assert compared.status_code == 200, compared.text
    plan = next(p for p in compared.json()["task"]["plans"] if p["snapshot"]["allocatable"])
    assert plan["snapshot"]["peak_parallel_workers"] == 2
    assert all(not worker.calls for worker in workers.values())
    approve(identity_client, task["id"], plan)
    identity_client.app.state.tick()
    assert sum(len(worker.calls) for worker in workers.values()) == 2
    identity_client.app.state.settings.execution_mode = "disabled"
    unstarted = identity_client.post("/api/v1/tasks", json=payload).json()
    disabled_plans = identity_client.post(f"/api/v1/tasks/{unstarted['id']}/compare").json()["task"]["plans"]
    assert disabled_plans and all(not p["snapshot"]["allocatable"] for p in disabled_plans)
    assert all(any("disabled on the server" in b for b in p["snapshot"]["allocation_blockers"]) for p in disabled_plans)
    for invalid in [dict(container, independence_confirmed=False), dict(container, command=["python", "prefix-{item}"]), dict(container, independent_items=["same", "same"]), dict(container, independent_items=["x"] * 33), dict(container, command=["{item}"])]:
        with pytest.raises(ValidationError): ContainerJob(**invalid)


def test_equal_work_intact_and_split_options_dispatch_the_selected_graph(identity_client,tmp_path,monkeypatch):
    _,workers,_,_,_=configured(identity_client,tmp_path,monkeypatch)
    for worker in workers.values():worker.validate=lambda job:None
    payload={"name":"Equal work","objective":"Compare intact and split processing","optimization":"time","container":{"image":IMAGE,"command":["run","{item}"],"independent_items":["a","b","c","d"],"independence_confirmed":True,"estimated_seconds":600,"resources":{"timeout_seconds":3000}},"intact_alternative":{"image":IMAGE,"command":["run-all"],"estimated_seconds":2400,"resources":{"timeout_seconds":3000}},"equivalent_work_confirmed":True}
    task=identity_client.post("/api/v1/tasks",json=payload).json()
    response=identity_client.post(f"/api/v1/tasks/{task['id']}/compare")
    assert response.status_code==200,response.text
    plans=response.json()["task"]["plans"]
    assert {p["snapshot"]["variant"] for p in plans}=={"primary","intact"}
    split=next(p for p in plans if p["snapshot"]["variant"]=="primary")
    assert split["snapshot"]["same_work_comparison"]["elapsed_delta_seconds"]==-1140
    assert split["snapshot"]["same_work_comparison"]["compute_delta_usd"]>0
    intact=next(p for p in plans if p["snapshot"]["variant"]=="intact" and p["snapshot"]["allocatable"])
    result=approve(identity_client,task["id"],intact)
    assert len(result["parts"])==1 and result["parts"][0]["specification"]["executable"]["command"]==["run-all"]
    identity_client.app.state.tick()
    assert sum(len(w.calls) for w in workers.values())==1


def test_completed_profiles_are_opt_in_exact_and_workspace_scoped(identity_client,tmp_path,monkeypatch):
    from datetime import datetime,timezone,timedelta
    from sqlalchemy import select
    from cloudmatch.database import Attempt, Membership
    from test_identity import login_cookie
    _,workers,_,_,_=configured(identity_client,tmp_path,monkeypatch)
    for worker in workers.values():worker.validate=lambda job:None
    payload={"name":"Profile source","objective":"Allocate a finite CPU worker","container":{"image":IMAGE,"command":["run"],"estimated_seconds":60}}
    source=identity_client.post("/api/v1/tasks",json=payload).json()
    plans=identity_client.post(f"/api/v1/tasks/{source['id']}/compare").json()["task"]["plans"]
    selected=next(p for p in plans if p["snapshot"]["allocatable"])
    approve(identity_client,source["id"],selected);identity_client.app.state.tick()
    part=identity_client.get(f"/api/v1/tasks/{source['id']}").json()["parts"][0]
    attempt=part["attempts"][0]
    workers[attempt["candidate_id"]].states[attempt["provider_job_id"]]="succeeded"
    identity_client.app.state.tick()
    ended=datetime.now(timezone.utc)-timedelta(seconds=60)
    with identity_client.app.state.sessions() as db:
        row=db.get(Attempt,attempt["id"]);assert row.status=="succeeded"
        row.finished_at=ended.isoformat();row.started_at=(ended-timedelta(seconds=30)).isoformat();db.commit()
    observations=identity_client.get(f"/api/v1/tasks/{source['id']}/observations").json()["observations"]
    assert observations[0]["attempt_id"]==attempt["id"]
    profiled=identity_client.post("/api/v1/tasks",json={**payload,"profile_attempt_ids":[attempt["id"]]}).json()
    plans=identity_client.post(f"/api/v1/tasks/{profiled['id']}/compare").json()["task"]["plans"]
    matched=next(a for p in plans for a in p["snapshot"]["assignments"] if a["candidate_id"]==attempt["candidate_id"])
    assert matched["profile_evidence"]["median_seconds"]==30
    assert matched["estimated_finish_seconds"]-matched["estimated_start_seconds"]==30
    with identity_client.app.state.sessions() as db:
        db.scalar(select(Membership).where(Membership.subject=="bob")).role="administrator";db.commit()
    login_cookie(identity_client,"bob")
    other=identity_client.post("/api/v1/tasks",json={**payload,"profile_attempt_ids":[attempt["id"]]}).json()
    assert identity_client.post(f"/api/v1/tasks/{other['id']}/compare").status_code==404


def test_tariff_validity_changes_require_recomparison_before_approval(identity_client,tmp_path,monkeypatch):
    from datetime import datetime,timezone,timedelta
    from cloudmatch.database import Task
    _,workers,_,_,_=configured(identity_client,tmp_path,monkeypatch)
    for worker in workers.values():worker.validate=lambda job:None
    rate={"outbound_usd_per_gib":.1,"return_usd_per_gib":.1,"source_url":"https://example.com/operator-tariff","observed_at":(datetime.now(timezone.utc)-timedelta(days=29)).isoformat()}
    payload={"name":"Tariff freshness","objective":"Compare declared data economics","container":{"image":IMAGE,"command":["run"]},"external_data":[{"id":"data","provider":"aws","region":"region","read_gib_per_part":1,"storage_request_usd_per_run":0,"tariffs":{"aws:region":rate}}]}
    task=identity_client.post("/api/v1/tasks",json=payload).json()
    plans=identity_client.post(f"/api/v1/tasks/{task['id']}/compare").json()["task"]["plans"]
    plan=next(p for p in plans if p["snapshot"]["allocatable"])
    with identity_client.app.state.sessions() as db:
        row=db.get(Task,task["id"])
        changed={**row.specification};changed["external_data"][0]["tariffs"]["aws:region"]["observed_at"]=(datetime.now(timezone.utc)-timedelta(days=31)).isoformat()
        from sqlalchemy.orm.attributes import flag_modified
        row.specification=changed;flag_modified(row,"specification");db.commit()
    response=identity_client.post(f"/api/v1/tasks/{task['id']}/approve",json={"plan_id":plan["id"],"review_acknowledged":True})
    assert response.status_code==409 and response.json()["error"]["code"]=="plan_changed"
    assert not identity_client.get(f"/api/v1/tasks/{task['id']}").json()["parts"]


def test_aws_only_execution_keeps_other_cloud_recommendations(identity_client, tmp_path, monkeypatch):
    from sqlalchemy import select, func
    from cloudmatch.database import Attempt
    from cloudmatch import service
    client = identity_client
    _, workers, _, _, _ = configured(client, tmp_path, monkeypatch)
    workers["aws:region"].validate = lambda job: None
    client.app.state.adapters.real = {"aws:region": workers["aws:region"]}
    profiles = [row for row in service.templates(None) if row["provider"] == "aws"]
    monkeypatch.setattr("cloudmatch.service.templates", lambda registry: profiles)
    monkeypatch.setattr(client.app.state.signals, "candidates", lambda job: [
        {"id": provider + ":region", "provider": provider, "region": "region", "country_code": "IN", "cost": rate,
         "provenance": {"cost": {"source": "public_price_api", "stale": False, "observed_at": "2026-12-02T00:00:00Z"}}}
        for provider, rate in (("aws", .001), ("gcp", .002), ("azure", .003), ("ibm", .004))])
    task = client.post("/api/v1/tasks", json={"name": "AWS connected", "objective": "Run our existing application", "container": {"image": IMAGE, "command": ["python", "main.py"], "estimated_seconds": 60}}).json()
    compared = client.post(f"/api/v1/tasks/{task['id']}/compare")
    assert compared.status_code == 200, compared.text
    plans = compared.json()["task"]["plans"]
    assert {a["provider"] for p in plans for a in p["snapshot"]["assignments"]} == {"aws", "gcp", "azure", "ibm"}
    aws = next(p for p in plans if p["snapshot"]["assignments"][0]["provider"] == "aws")
    assert aws["snapshot"]["allocatable"]
    for plan in plans:
        if plan is aws:
            continue
        assert not plan["snapshot"]["allocatable"]
        assert client.post(f"/api/v1/tasks/{task['id']}/approve", json={"plan_id": plan["id"], "review_acknowledged": True}).status_code == 409
    with client.app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Attempt)) == 0
    approved = approve(client, task["id"], aws)
    assert all(a["candidate_id"] == "aws:region" for p in approved["parts"] for a in p["attempts"])
    assert all(not worker.calls for worker in workers.values())
