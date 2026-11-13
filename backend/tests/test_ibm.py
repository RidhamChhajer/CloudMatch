"""IBM SDK contracts exercised without IBM credentials or billable jobs."""
from copy import deepcopy
from types import SimpleNamespace
import json
import time
from uuid import uuid4
import pytest
import requests
from pydantic import SecretStr, ValidationError
from ibm_cloud_sdk_core import ApiException
from ibm_cloud_sdk_core.authenticators import BearerTokenAuthenticator
from ibm_code_engine_sdk.code_engine_v2 import CodeEngineV2
from sqlalchemy import select
from cloudmatch.cloud_jobs import IBMAdapter, ibm_client, ibm_profile_memory
from cloudmatch.core import IBMDeployment, BrokerError
from cloudmatch.connections import ConnectionInput, decrypt
from cloudmatch.database import CloudConnection, Membership
from cloudmatch.operations import templates, connection_failure
from cloudmatch.pricing import parse_ibm
from cloudmatch.schemas import WorkloadInput
from test_identity import identity_client, login_cookie

PROJECT = "12345678-1234-1234-1234-123456789abc"
IMAGE = "docker.io/company/program@sha256:" + "b" * 64


def sdk(monkeypatch):
    state = {"calls": [], "run": None, "conflict": False,
             "job": {"name": "base", "project_id": PROJECT, "region": "us-south", "image_reference": IMAGE,
                     "run_mode": "task", "run_commands": ["python"], "run_arguments": ["worker.py"],
                     "run_service_account": "none", "run_env_variables": [{"name": "KEEP", "type": "literal", "value": "yes"}],
                     "scale_cpu_limit": "1", "scale_memory_limit": "4G", "scale_array_spec": "0",
                     "scale_retry_limit": 0, "scale_max_execution_time": 300}}
    client = CodeEngineV2(BearerTokenAuthenticator("fixture"), version="2026-09-04")
    client.set_service_url("https://api.us-south.codeengine.cloud.ibm.com/v2")
    client.disable_retries()

    def request(**kwargs):
        state["calls"].append(kwargs)
        method, url = kwargs["method"], kwargs["url"]
        response = requests.Response(); response.status_code = 200; response.headers["Content-Type"] = "application/json"
        if url.endswith("/jobs/base"):
            body = state["job"]
        elif method == "POST":
            if state["conflict"]:
                response.status_code = 409; body = {"errors": [{"message": "Already exists"}]}
            else:
                state["run"] = {**json.loads(kwargs["data"]), "project_id": PROJECT, "status": "running"}; body = state["run"]
        elif method == "DELETE":
            state["run"] = None; response.status_code = 204; body = None
        elif state["run"] is None:
            response.status_code = 404; body = {"errors": [{"message": "Not found"}]}
        else:
            body = state["run"]
        response._content = b"" if body is None else json.dumps(body).encode()
        return response
    monkeypatch.setattr(client.get_http_client(), "request", request)
    return client, state


def test_ibm_sdk_frozen_native_run_ownership_completion_and_cancellation(monkeypatch):
    client, state = sdk(monkeypatch)
    adapter = IBMAdapter(client, "us-south", IBMDeployment(project=PROJECT, job="base"))
    attempt = SimpleNamespace(id=str(uuid4()), status="running")
    job = WorkloadInput(name="native", container_image=IMAGE, command=["python", "main.py"], protocol="native-v1", timeout_seconds=180)
    env = {"CLOUDMATCH_ATTEMPT_ID": attempt.id, "CLOUDMATCH_WORKER_TOKEN": "private-attempt-token"}
    # A mutable provider base must never determine the approved run configuration.
    state["job"] = {**state["job"], "image_reference": "changed:latest", "run_service_account": "manager"}
    attempt.provider_job_id = adapter.submit(attempt, job, env)
    run = state["run"]
    assert run["image_reference"] == IMAGE and run["run_service_account"] == "none" and "job_name" not in run
    assert run["scale_retry_limit"] == 0 and run["scale_max_execution_time"] == 180 and run["scale_array_spec"] == "0"
    assert run["run_commands"] == ["python"] and run["run_arguments"] == ["main.py"]
    assert run["run_env_variables"][0]["name"] == "KEEP"
    assert adapter.verify_submission(attempt.provider_job_id, attempt.id, "private-attempt-token")
    assert not adapter.verify_submission(attempt.provider_job_id, str(uuid4()), "private-attempt-token")
    assert not adapter.verify_submission(attempt.provider_job_id, attempt.id, "wrong-token")
    state["run"]["status"] = "completed"
    with pytest.raises(BrokerError, match="success evidence"): adapter.get_status(attempt)
    state["run"]["status_details"] = {"requested": 1, "succeeded": 1, "failed": 0}
    assert adapter.get_status(attempt) == "succeeded"
    state["run"]["project_id"] = str(uuid4())
    with pytest.raises(BrokerError, match="this project"): adapter.get_status(attempt)
    state["run"]["project_id"] = PROJECT
    adapter.cancel(attempt.provider_job_id)
    with pytest.raises(ApiException): adapter.get_status(attempt)
    attempt.status = "cancelling"
    assert adapter.get_status(attempt) == "cancelled"
    state["conflict"] = True
    before = len([c for c in state["calls"] if c["method"] == "POST"])
    with pytest.raises(ApiException): adapter.submit(attempt, job, env)
    assert len([c for c in state["calls"] if c["method"] == "POST"]) == before + 1


def test_ibm_rejects_unsafe_profiles_and_bounds_auth_endpoint(monkeypatch):
    client, state = sdk(monkeypatch)
    original = deepcopy(state["job"])
    for bad in ({"run_mode": "daemon"}, {"scale_retry_limit": 1}, {"scale_array_spec": "0-2"}, {"scale_max_execution_time": 0}):
        state["job"] = {**original, **bad}
        with pytest.raises(ValueError): IBMAdapter(client, "us-south", IBMDeployment(project=PROJECT, job="base"))
    with pytest.raises(ValueError): ibm_client("fixture", "attacker.example")
    service = ibm_client("fixture", "us-south")
    assert service.service_url == "https://api.us-south.codeengine.cloud.ibm.com/v2"
    assert connection_failure(ApiException(403, message="forbidden"))["state"] == "permission_denied"
    service.get_http_client().close()


def prices():
    def meter(name, unit, value):
        return {"metric_id": name, "scope": "DEFAULT", "effective_from": "2000-01-01T00:00:00Z", "effective_until": "9999-12-31T00:00:00Z",
                "charge_unit": unit, "charge_unit_quantity": 1, "tier_model": "Linear Tier",
                "amounts": [{"country": "USA", "currency": "USD", "prices": [{"quantity_tier": 1, "price": value}]}]}
    return {"deployment_region": "us-south", "type": "free", "effective_from": "2000-01-01T00:00:00Z", "effective_until": "9999-12-31T00:00:00Z",
            "metrics": [meter("multi-tenant-vCPU-hour", "VIRTUAL-PROCESSOR-CORE-HOUR", .1235), meter("multi-tenant-GB-hour", "GIGABYTE-HOUR", .0128)]}


def test_ibm_price_units_region_and_ambiguity():
    assert ibm_profile_memory(1, 2) == pytest.approx(4 * 10**9 / 2**30)
    assert ibm_profile_memory(1, 1) == pytest.approx(2 * 10**9 / 2**30)
    with pytest.raises(ValueError): ibm_profile_memory(3, 2)
    with pytest.raises(ValueError): ibm_profile_memory(12, 64)
    rates = parse_ibm(prices(), "us-south")
    assert rates["cpu_hour"] == .1235
    assert rates["memory_gb_hour"] == pytest.approx(.0128 * 2**30 / 10**9)
    with pytest.raises(ValueError): parse_ibm(prices(), "eu-de")
    duplicate = prices(); duplicate["metrics"].append(duplicate["metrics"][0])
    with pytest.raises(ValueError): parse_ibm(duplicate, "us-south")
    future = prices(); future["effective_from"] = "9999-01-01T00:00:00Z"
    with pytest.raises(ValueError): parse_ibm(future, "us-south")


def test_ibm_workspace_connection_masks_key_and_checks_without_start(identity_client, monkeypatch):
    browser = identity_client; settings = browser.app.state.settings
    settings.workspace_clouds = True; settings.connection_keys = SecretStr("random-test-connection-key-" * 3)
    login_cookie(browser)
    with browser.app.state.sessions() as db:
        db.scalar(select(Membership).where(Membership.subject == "alice")).role = "administrator"; db.commit()
    client, state = sdk(monkeypatch)
    supplied = []
    def scoped(key, region): supplied.append((key, region)); return client
    monkeypatch.setattr("cloudmatch.connections.ibm_client", scoped)
    payload = {"name": "IBM test", "provider": "ibm", "region": "us-south", "deployment": {"project": PROJECT, "job": "base"}, "credentials": {"api_key": "private-owned-ibm-key"}}
    saved = browser.post("/api/v1/accounts", json=payload)
    assert saved.status_code == 201, saved.text
    assert "private-owned-ibm-key" not in saved.text
    identifier = saved.json()["id"]
    checked = browser.post(f"/api/v1/accounts/{identifier}/check")
    assert checked.status_code == 200, checked.text
    assert checked.json()["check"]["state"] == "ready"
    assert supplied and all(k == "private-owned-ibm-key" for k, _ in supplied)
    assert not any(c["method"] != "GET" for c in state["calls"])
    with browser.app.state.sessions() as db:
        row = db.get(CloudConnection, identifier)
        assert "private-owned-ibm-key" not in row.encrypted_credentials
        assert decrypt(settings, row)["api_key"] == "private-owned-ibm-key"
    login_cookie(browser, "bob")
    assert browser.get("/api/v1/accounts").json() == []
    payload["region"] = "attacker.example"
    with pytest.raises(ValidationError): ConnectionInput(**payload)


def test_ibm_comparison_quotes_full_allocated_memory(identity_client, tmp_path, monkeypatch):
    from test_workflow_execution import configured
    from cloudmatch.cloud_jobs import ibm_memory_gib
    _, _, _, _, _ = configured(identity_client, tmp_path, monkeypatch)
    client, state = sdk(monkeypatch)
    adapter = IBMAdapter(client, "us-south", IBMDeployment(project=PROJECT, job="base"))
    identity_client.app.state.adapters.real = {"ibm:us-south": adapter}
    monkeypatch.setattr("cloudmatch.service.templates", templates)
    monkeypatch.setattr("cloudmatch.operations.templates", templates)
    quoted = []
    def signals(job):
        quoted.append(job.memory_gb)
        return [{"id": "ibm:us-south", "provider": "ibm", "region": "us-south", "country_code": "US", "cost": .01 * job.memory_gb,
                 "provenance": {"cost": {"source": "public_price_api", "stale": False}}}]
    monkeypatch.setattr(identity_client.app.state.signals, "candidates", signals)
    task = identity_client.post("/api/v1/tasks", json={"name": "IBM native", "objective": "Run our finite program", "container": {"image": IMAGE, "command": ["python", "main.py"], "estimated_seconds": 60}}).json()
    result = identity_client.post(f"/api/v1/tasks/{task['id']}/compare")
    assert result.status_code == 200, result.text
    plan = result.json()["task"]["plans"][0]["snapshot"]
    memory = float(ibm_memory_gib("4G"))
    assert quoted == [2, memory]
    assert plan["assignments"][0]["execution_ready"]
    assert plan["assignments"][0]["cost_per_second"] == pytest.approx(.01 * memory / 60)
    assert not any(c["method"] == "POST" for c in state["calls"])
    persisted = result.json()["task"]["plans"][0]
    assert plan["assignments"][0]["allocated_resources"]["memory_gb"] == pytest.approx(memory)
    adapter.definition["scale_memory_limit"] = "8G"
    denied = identity_client.post(f"/api/v1/tasks/{task['id']}/approve", json={"plan_id": persisted["id"], "review_acknowledged": True})
    assert denied.status_code == 409 and denied.json()["error"]["code"] == "plan_changed"
    adapter.definition["scale_memory_limit"] = "4G"
    approved = identity_client.post(f"/api/v1/tasks/{task['id']}/approve", json={"plan_id": persisted["id"], "review_acknowledged": True})
    assert approved.status_code == 200, approved.text
    identity_client.app.state.tick()
    assert state["run"]["scale_memory_limit"] == "4G"
