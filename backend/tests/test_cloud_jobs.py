from types import SimpleNamespace
import httpx
import pytest
from cloudmatch.cloud_jobs import GCPAdapter, AzureAdapter, CloudHTTP
from cloudmatch.core import GCPDeployment, AzureDeployment, BrokerError
from cloudmatch.schemas import WorkloadInput
import json


def test_reconciliation_proves_attempt_ownership_before_adopting_a_cloud_job():
    from cloudmatch.cloud_jobs import assigned_environment
    assert assigned_environment([{"env": [{"name": "CLOUDMATCH_ATTEMPT_ID", "value": "attempt"}, {"name": "CLOUDMATCH_WORKER_TOKEN", "value": "token"}]}], "attempt", "token")
    assert not assigned_environment([{"env": [{"name": "CLOUDMATCH_ATTEMPT_ID", "value": "other"}, {"name": "CLOUDMATCH_WORKER_TOKEN", "value": "token"}]}], "attempt", "token")
    name = "projects/project/locations/asia-south1/jobs/worker"
    def respond(request):
        if request.url.path.endswith("/worker"):
            return httpx.Response(200, json={"etag": "r1", "template": {"template": {"maxRetries": 0, "containers": [{"image": "worker@sha256:" + "a" * 64, "resources": {"limits": {"cpu": "1", "memory": "2Gi"}}}]}}})
        if "/operations/" in request.url.path:
            return httpx.Response(200, json={"metadata": {"name": name + "/executions/execution"}})
        return httpx.Response(200, json={"job": name, "template": {"containers": [{"env": [{"name": "CLOUDMATCH_ATTEMPT_ID", "value": "attempt"}, {"name": "CLOUDMATCH_WORKER_TOKEN", "value": "token"}]}]}})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        adapter = GCPAdapter(client, lambda: "token", "asia-south1", GCPDeployment(project="project", job="worker"))
        operation = "projects/project/locations/asia-south1/operations/operation"
        assert adapter.verify_submission(operation, "attempt", "token")
        assert not adapter.verify_submission(operation, "wrong-attempt", "token")
        with pytest.raises(ValueError):
            adapter.operation(operation + "/../../other-job")


def test_gcp_run_failure_cancel_and_changed_definition():
    requests = []
    mode = {"exit": False, "changed": False}
    name = "projects/project/locations/asia-south1/jobs/worker"
    operation = "projects/project/locations/asia-south1/operations/run-1"
    def respond(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer test-token"
        if request.url.path.endswith("/worker"):
            return httpx.Response(200, json={"etag": "revision-1", "template": {"template": {"maxRetries": 0, "containers": [{"image": "changed" if mode["changed"] else "python:3.12-slim", "resources": {"limits": {"cpu": "1", "memory": "2Gi"}}}]}}})
        if request.url.path.endswith(":run"):
            assert request.content == b'{"etag":"revision-1"}'
            return httpx.Response(200, json={"name": operation})
        if request.url.path.endswith(":cancel"):
            return httpx.Response(200, json={})
        if "/executions/" in request.url.path:
            result = mode.get("result", {}).get("response", {})
            return httpx.Response(200, json={"job": name, "completionTime": "2026-11-12T00:00:00Z" if mode["exit"] else None,
                "failedCount": 1 if mode["exit"] and not result else 0, **result})
        return httpx.Response(200, json=mode.get("result", {"done": mode["exit"], "error": {"code": 13} if mode["exit"] else None, "metadata": {"name": name + "/executions/run-1"}}))
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        adapter = GCPAdapter(client, lambda: "test-token", "asia-south1", GCPDeployment(project="project", job="worker"))
        job = WorkloadInput(name="test", container_image="python:3.12-slim")
        identifier = adapter.submit(SimpleNamespace(id="execution-1"), job)
        execution = SimpleNamespace(provider_job_id=identifier)
        assert adapter.get_status(execution) == "running"
        adapter.cancel(identifier)
        mode["exit"] = True
        assert adapter.get_status(execution) == "failed"
        mode["result"] = {"done": True, "response": {"name": name + "/executions/run-1", "cancelledCount": 1}}
        assert adapter.get_status(execution) == "cancelled"
        mode["changed"] = True
        with pytest.raises(BrokerError):
            adapter.submit(SimpleNamespace(id="execution-2"), job)
        assert len([r for r in requests if r.url.path.endswith(":run")]) == 1


def test_azure_template_and_failed_execution():
    calls = []
    def respond(request):
        calls.append(request)
        if request.url.path.endswith("/start"):
            return httpx.Response(200, json={"name": "run-1"})
        if request.url.path.endswith("/executions"):
            return httpx.Response(200, json={"value": [{"name": "run-1", "properties": {"status": "Failed"}}]})
        return httpx.Response(200, json={"location": "centralindia", "properties": {"configuration": {"triggerType": "Manual", "replicaRetryLimit": 0}, "template": {"containers": [{"name": "worker", "image": "python:3.12-slim", "resources": {"cpu": 1, "memory": "2Gi"}}]}}})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        adapter = AzureAdapter(client, lambda: "test", "centralindia", AzureDeployment(subscription="sub", resource_group="group", job="worker"))
        identifier = adapter.submit(SimpleNamespace(id="execution"), WorkloadInput(name="test", container_image="python:3.12-slim"))
        assert adapter.get_status(SimpleNamespace(provider_job_id=identifier)) == "failed"
        adapter.cancel(identifier)
        assert calls[-1].url.path.endswith("/executions/run-1/stop")


def test_operation_urls_cannot_leak_credentials_to_other_hosts():
    with httpx.Client(transport=httpx.MockTransport(lambda req: pytest.fail("must not send request"))) as client:
        with pytest.raises(ValueError):
            CloudHTTP(client, lambda: "secret", "management.azure.com").request("GET", "https://evil.example/operation")


def test_partition_worker_environment_overrides_use_each_provider_contract():
    seen = []
    def respond(request):
        if request.method == "POST":
            seen.append(json.loads(request.content))
            return httpx.Response(200, json={"name": "projects/p/locations/asia-south1/operations/o"} if request.url.host == "run.googleapis.com" else {"name": "run-1"})
        if request.url.host == "run.googleapis.com":
            return httpx.Response(200, json={"etag": "rev", "template": {"template": {"maxRetries": 0, "containers": [{"name": "worker", "image": "worker:1", "resources": {"limits": {"cpu": "1", "memory": "2Gi"}}}]}}})
        return httpx.Response(200, json={"location": "centralindia", "properties": {"configuration": {"triggerType": "Manual", "replicaRetryLimit": 0}, "template": {"containers": [{"name": "worker", "image": "worker:1", "env": [{"name": "PRESERVE", "value": "yes"}], "resources": {"cpu": 1, "memory": "2Gi"}}]}}})
    job = WorkloadInput(name="partition", container_image="worker:1")
    environment = {"CLOUDMATCH_ATTEMPT_ID": "id"}
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        gcp = GCPAdapter(client, lambda: "test", "asia-south1", GCPDeployment(project="p", job="j"))
        azure = AzureAdapter(client, lambda: "test", "centralindia", AzureDeployment(subscription="s", resource_group="r", job="j"))
        gcp.submit(SimpleNamespace(id="id"), job, environment)
        azure.submit(SimpleNamespace(id="id"), job, environment)
    assert seen[0]["overrides"]["containerOverrides"][0]["env"] == [{"name": "CLOUDMATCH_ATTEMPT_ID", "value": "id"}]
    assert seen[1]["containers"][0]["env"] == [{"name": "PRESERVE", "value": "yes"}, {"name": "CLOUDMATCH_ATTEMPT_ID", "value": "id"}]
