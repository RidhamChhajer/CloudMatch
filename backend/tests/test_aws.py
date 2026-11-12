from types import SimpleNamespace
import pytest
from cloudmatch.core import AWSDeployment, BrokerError
from cloudmatch.providers import AWSAdapter, AdapterRegistry
from cloudmatch.core import Settings
from cloudmatch.schemas import WorkloadInput


def test_aws_reconciliation_rejects_a_different_attempt_even_in_the_same_cluster():
    deployment = AWSDeployment(cluster="cluster", task_definition="definition", container_name="worker", subnets=["subnet"], security_groups=["sg"])
    client = ECS()
    adapter = AWSAdapter(client, deployment)
    client.describe_tasks = lambda **kwargs: {"tasks": [{"startedBy": "attempt", "overrides": {"containerOverrides": [{"name": "worker", "environment": [
        {"name": "CLOUDMATCH_ATTEMPT_ID", "value": "attempt"}, {"name": "CLOUDMATCH_WORKER_TOKEN", "value": "token"}]}]}}]}
    assert adapter.verify_submission("task-id", "attempt", "token")
    assert not adapter.verify_submission("task-id", "other", "token")
    assert not adapter.verify_submission("task-id", "attempt", "wrong-token")


class ECS:
    def __init__(self):
        self.requests = []
        self.exit_code = 0
        self.fail = False

    def describe_task_definition(self, **kwargs):
        return {"taskDefinition": {"taskDefinitionArn": "arn:task:1", "cpu": "1024", "memory": "2048", "requiresCompatibilities": ["FARGATE"], "networkMode": "awsvpc", "containerDefinitions": [{"name": "worker", "image": "python:3.12-slim"}]}}

    def run_task(self, **kwargs):
        self.requests.append(kwargs)
        return {"failures": [{"reason": "capacity"}]} if self.fail else {"tasks": [{"taskArn": "arn:task:execution"}]}

    def describe_tasks(self, **kwargs):
        return {"tasks": [{"lastStatus": "STOPPED", "containers": [{"exitCode": self.exit_code}]}]}

    def stop_task(self, **kwargs):
        self.stopped = kwargs


def test_aws_preserves_idempotency_and_reports_container_failure():
    client = ECS()
    adapter = AWSAdapter(client, AWSDeployment(cluster="cluster", task_definition="family:1", container_name="worker", subnets=["subnet"], security_groups=["sg"]))
    job = WorkloadInput(name="test", container_image="python:3.12-slim", command=["python", "main.py"])
    execution = SimpleNamespace(id="execution-uuid", provider_job_id="arn:task:execution")
    assert adapter.submit(execution, job) == "arn:task:execution"
    adapter.submit(execution, job)
    assert client.requests[0] == client.requests[1]
    assert client.requests[0]["clientToken"] == execution.id
    assert client.requests[0]["taskDefinition"] == "arn:task:1"
    adapter.submit(execution, job, {"CLOUDMATCH_EXECUTION_ID": execution.id})
    assert client.requests[-1]["overrides"]["containerOverrides"][0]["environment"] == [{"name": "CLOUDMATCH_EXECUTION_ID", "value": execution.id}]
    assert adapter.get_status(execution) == "succeeded"
    client.exit_code = 137
    assert adapter.get_status(execution) == "failed"
    adapter.cancel(execution.provider_job_id)
    assert client.stopped["task"] == execution.provider_job_id
    job.memory_gb = 4
    with pytest.raises(BrokerError, match="Image and resources"):
        adapter.submit(execution, job)
    job.memory_gb = 2
    client.fail = True
    with pytest.raises(BrokerError):
        adapter.submit(execution, job)


def test_requests_are_accepted_by_official_sdk_without_network():
    boto3 = pytest.importorskip("boto3")
    from botocore.stub import Stubber
    client = boto3.client("ecs", region_name="ap-south-1", aws_access_key_id="test", aws_secret_access_key="test")
    deployment = AWSDeployment(cluster="cluster", task_definition="family:1", container_name="worker", subnets=["subnet-test"], security_groups=["sg-test"])
    definition = ECS().describe_task_definition()["taskDefinition"]
    with Stubber(client) as stub:
        stub.add_response("describe_task_definition", {"taskDefinition": definition})
        stub.add_response("run_task", {"tasks": [{"taskArn": "arn:aws:ecs:ap-south-1:123456789012:task/example"}]})
        adapter = AWSAdapter(client, deployment)
        execution = SimpleNamespace(id="00000000-0000-0000-0000-000000000001")
        result = adapter.submit(execution, WorkloadInput(name="SDK test", container_image="python:3.12-slim"))
        assert result.endswith("task/example")
        stub.assert_no_pending_responses()


def test_real_mode_rejects_weak_api_keys_before_any_cloud_call():
    with pytest.raises(ValueError, match="32 characters"):
        AdapterRegistry(Settings(execution_mode="real", api_key="short"))
