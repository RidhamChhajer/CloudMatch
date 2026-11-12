"""Provider boundary for explicitly approved finite cloud jobs."""
from typing import Protocol
from .core import BrokerError
from .cloud_jobs import GCPAdapter, AzureAdapter, IBMAdapter, ibm_client


class ProviderAdapter(Protocol):
    def validate(self, job) -> None: ...
    def submit(self, execution, job, environment: dict[str, str] | None = None) -> str: ...
    def get_status(self, execution) -> str: ...
    def cancel(self, provider_job_id: str | None) -> None: ...
    def verify_submission(self, provider_job_id: str, attempt_id: str, worker_token: str) -> bool: ...


class AWSAdapter:
    """Runs a pinned, pre-provisioned Linux/x86 Fargate definition."""
    def __init__(self, client, deployment):
        self.client, self.deployment = client, deployment
        definition = client.describe_task_definition(taskDefinition=deployment.task_definition)["taskDefinition"]
        self.definition = definition
        containers = definition["containerDefinitions"]
        if (len(containers) != 1 or containers[0]["name"] != deployment.container_name
                or "FARGATE" not in definition.get("requiresCompatibilities", [])
                or definition.get("networkMode") != "awsvpc"
                or definition.get("runtimePlatform", {}).get("cpuArchitecture", "X86_64") != "X86_64"
                or definition.get("runtimePlatform", {}).get("operatingSystemFamily", "LINUX") != "LINUX"):
            raise ValueError("Only single-container Linux/x86 Fargate definitions are supported")
        self.container = containers[0]
        if self.container.get("restartPolicy", {}).get("enabled"):
            raise ValueError("Workers must disable automatic container restarts")
        # Pin the resolved revision for stable clientToken retries.
        self.task_definition = definition["taskDefinitionArn"]

    def validate(self, job):
        if ((job.protocol != "native-v1" and job.container_image != self.container["image"])
                or job.cpu_cores * 1024 != int(self.definition["cpu"])
                or job.memory_gb * 1024 != int(self.definition["memory"])
                ):
            raise BrokerError("unsupported_workload", "Image and resources must match the configured AWS task definition", 422)

    def submit(self, execution, job, environment=None):
        self.validate(job)
        task_definition = self.task_definition
        if job.protocol == "native-v1":
            from copy import deepcopy
            definition = {key: deepcopy(self.definition[key]) for key in ("taskRoleArn", "executionRoleArn", "networkMode", "volumes", "placementConstraints", "requiresCompatibilities", "cpu", "memory", "runtimePlatform", "ephemeralStorage") if key in self.definition}
            container = deepcopy(self.container)
            container.pop("healthCheck", None)
            container["image"] = job.container_image
            # The native ECS contract requires /bin/sh and sleep in the image.
            # PID 1 exits after a bounded watchdog even if the child ignores TERM.
            script = 'parent=$$; trap \'kill -TERM "$child" 2>/dev/null; sleep 5; kill -KILL "$child" 2>/dev/null; exit 124\' USR1; "$@" & child=$!; (sleep ' + str(job.timeout_seconds) + '; kill -USR1 "$parent" 2>/dev/null) & guard=$!; wait "$child"; code=$?; kill "$guard" 2>/dev/null; exit "$code"'
            container["entryPoint"] = ["/bin/sh", "-c"]
            container["command"] = [script, "cloudmatch", *job.command]
            definition.update(family="cloudmatch-" + execution.id, containerDefinitions=[container], tags=[{"key": "cloudmatch-attempt", "value": execution.id}])
            task_definition = self.client.register_task_definition(**definition)["taskDefinition"]["taskDefinitionArn"]
        override = {"name": self.deployment.container_name}
        if job.command and job.protocol != "native-v1":
            override["command"] = job.command
        if environment:
            override["environment"] = [{"name": k, "value": v} for k, v in environment.items()]
        result = self.client.run_task(cluster=self.deployment.cluster, taskDefinition=task_definition,
            launchType="FARGATE", count=1, clientToken=execution.id, startedBy=execution.id,
            networkConfiguration={"awsvpcConfiguration": {"subnets": self.deployment.subnets,
                "securityGroups": self.deployment.security_groups,
                "assignPublicIp": "ENABLED" if self.deployment.assign_public_ip else "DISABLED"}},
            overrides={"containerOverrides": [override]})
        if result.get("failures") or len(result.get("tasks", [])) != 1:
            raise BrokerError("provider_submission_failed", "AWS rejected the task; inspect ECS configuration and capacity", 502)
        return result["tasks"][0]["taskArn"]

    def get_status(self, execution):
        response = self.client.describe_tasks(cluster=self.deployment.cluster, tasks=[execution.provider_job_id])
        if response.get("failures") or len(response.get("tasks", [])) != 1:
            raise BrokerError("provider_status_unavailable", "AWS task status is unavailable", 502)
        task = response["tasks"][0]
        if task["lastStatus"] != "STOPPED":
            return "running"
        if task.get("stopCode") == "UserInitiated":
            return "cancelled"
        containers = task.get("containers", [])
        return "succeeded" if containers and all(c.get("exitCode") == 0 for c in containers) else "failed"

    def cancel(self, identifier):
        if identifier:
            self.client.stop_task(cluster=self.deployment.cluster, task=identifier, reason="Cancelled by CloudMatch")

    def verify_submission(self, identifier, attempt_id, worker_token):
        import hmac
        result = self.client.describe_tasks(cluster=self.deployment.cluster, tasks=[identifier])
        if result.get("failures") or len(result.get("tasks", [])) != 1:
            return False
        task = result["tasks"][0]
        containers = task.get("overrides", {}).get("containerOverrides", [])
        environment = next((container.get("environment", []) for container in containers if container.get("name") == self.deployment.container_name), [])
        values = {item["name"]: item.get("value", "") for item in environment}
        return task.get("startedBy") == attempt_id and values.get("CLOUDMATCH_ATTEMPT_ID") == attempt_id and hmac.compare_digest(values.get("CLOUDMATCH_WORKER_TOKEN", ""), worker_token)


class AdapterRegistry:
    def __init__(self, settings):
        self.mode = settings.execution_mode
        self.settings = settings
        self.real = {}
        self.connection_errors = {}
        self.clients = []
        if self.mode == "real" and len(settings.api_key) < 32:
            raise ValueError("Real execution requires a random CLOUDMATCH_API_KEY of at least 32 characters")
        if settings.workspace_clouds:
            return  # Hosted requests resolve only explicitly owned account connections.
        if self.mode == "real":
            if len(settings.api_key) < 32:
                raise ValueError("Real execution requires a random CLOUDMATCH_API_KEY of at least 32 characters")
            if not (settings.aws_deployments or settings.gcp_deployments or settings.azure_deployments or settings.ibm_deployments):
                raise ValueError("Real execution requires at least one configured provider deployment")
            for region, deployment in settings.aws_deployments.items():
                try:
                    import boto3
                    from botocore.config import Config
                    client = boto3.client("ecs", region_name=region, config=Config(connect_timeout=5, read_timeout=15, retries={"max_attempts": 2}))
                    self.clients.append(client)
                    self.real[f"aws:{region}"] = AWSAdapter(client, deployment)
                except Exception as error:
                    from .operations import connection_failure
                    self.connection_errors[f"aws:{region}"] = connection_failure(error)

            for region, deployment in settings.gcp_deployments.items():
                try:
                    import google.auth
                    from google.auth.transport.requests import Request
                    from functools import partial
                    import httpx
                    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
                    def token(creds=credentials):
                        if not creds.valid:
                            creds.refresh(partial(Request(), timeout=10))
                        return creds.token
                    client = httpx.Client(timeout=15, follow_redirects=False)
                    self.clients.append(client)
                    self.real[f"gcp:{region}"] = GCPAdapter(client, token, region, deployment)
                except Exception as error:
                    from .operations import connection_failure
                    self.connection_errors[f"gcp:{region}"] = connection_failure(error)

            for region, deployment in settings.azure_deployments.items():
                try:
                    from azure.identity import DefaultAzureCredential
                    import httpx
                    credentials = DefaultAzureCredential(exclude_interactive_browser_credential=True)
                    client = httpx.Client(timeout=15, follow_redirects=False)
                    self.clients.extend([client, credentials])
                    self.real[f"azure:{region}"] = AzureAdapter(client, lambda creds=credentials: creds.get_token("https://management.azure.com/.default").token, region, deployment)
                except Exception as error:
                    from .operations import connection_failure
                    self.connection_errors[f"azure:{region}"] = connection_failure(error)

            for region, deployment in settings.ibm_deployments.items():
                try:
                    client = ibm_client(settings.ibm_api_key.get_secret_value(), region)
                    self.clients.append(client.get_http_client())
                    self.real[f"ibm:{region}"] = IBMAdapter(client, region, deployment)
                except Exception as error:
                    from .operations import connection_failure
                    self.connection_errors[f"ibm:{region}"] = connection_failure(error)

    def close(self):
        for client in self.clients:
            client.close()

    def resolve(self, execution):
        if execution.candidate_id not in self.real:
            raise BrokerError("provider_not_enabled", "No real execution adapter is configured for this destination", 409)
        adapter = self.real[execution.candidate_id]
        if getattr(execution, "native", False) and execution.candidate_id.startswith("gcp:"):
            return adapter.for_attempt(execution)
        return adapter
