"""GCP/Azure batch jobs through documented REST APIs and official credential libraries."""
from decimal import Decimal
from copy import deepcopy
from types import SimpleNamespace
from urllib.parse import urlparse
import httpx
import hmac
import re
from .core import BrokerError


def memory_gib(value):
    for suffix, scale in (("Gi", 1), ("Mi", Decimal(1) / 1024)):
        if str(value).endswith(suffix):
            return Decimal(str(value)[:-2]) * scale
    raise ValueError("Unsupported provider memory unit")


def validate_container(job, container, cpu, memory):
    command = container.get("command", []) + container.get("args", [])
    if (job.container_image != container["image"] or Decimal(str(job.cpu_cores)) != Decimal(str(cpu))
            or Decimal(str(job.memory_gb)) != memory_gib(memory)
            or (job.command and job.command != command)):
        raise BrokerError("unsupported_workload", "Workload must match the pre-created container job's image, command and resources", 422)


class CloudHTTP:
    def __init__(self, client, token, host):
        self.client, self.token, self.host = client, token, host

    def request(self, method, url, **kwargs):
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != self.host or parsed.username or parsed.password:
            raise ValueError("Unexpected provider operation URL")
        response = self.client.request(method, url, headers={"Authorization": f"Bearer {self.token()}"}, **kwargs)
        if response.status_code >= 400:
            raise BrokerError("provider_request_failed", f"Provider returned HTTP {response.status_code}; inspect provider permissions and resource configuration", 502)
        return response


def assigned_environment(containers, attempt_id, worker_token):
    if len(containers) != 1:
        return False
    values = {item["name"]: item.get("value", "") for item in containers[0].get("env", [])}
    return values.get("CLOUDMATCH_ATTEMPT_ID") == attempt_id and hmac.compare_digest(values.get("CLOUDMATCH_WORKER_TOKEN", ""), worker_token)


class GCPAdapter:
    base = "https://run.googleapis.com/v2/"

    def __init__(self, client, token, region, deployment):
        self.http = CloudHTTP(client, token, "run.googleapis.com")
        self.name = f"projects/{deployment.project}/locations/{region}/jobs/{deployment.job}"
        self.definition = self.http.request("GET", self.base + self.name).json()
        self._template(self.definition)

    def _template(self, definition):
        template = definition["template"]
        containers = template["template"]["containers"]
        if len(containers) != 1 or template.get("taskCount", 1) != 1:
            raise ValueError("Only single-task, single-container GCP jobs are supported")
        if template["template"].get("maxRetries") != 0:
            raise ValueError("Workers must disable provider task retries")
        return containers[0]

    def validate(self, job):
        container = self._template(self.definition)
        limits = container["resources"]["limits"]
        if job.protocol == "native-v1":
            job = job.model_copy(update={"container_image": container["image"], "command": container.get("command", []) + container.get("args", [])})
        validate_container(job, container, limits["cpu"], limits["memory"])

    def for_attempt(self, execution):
        from copy import copy
        adapter = copy(self)
        adapter.original_name = self.name
        adapter.name = self.name.rsplit("/", 1)[0] + "/cloudmatch-" + execution.id
        return adapter

    def submit(self, execution, job, environment=None):
        if job.protocol == "native-v1":
            import time
            self.validate(job)
            template = deepcopy(self.definition["template"])
            task = template["template"]
            task["maxRetries"], task["timeout"] = 0, str(job.timeout_seconds) + "s"
            container = task["containers"][0]
            container.update(image=job.container_image, command=job.command[:1], args=job.command[1:])
            parent, identifier = self.name.rsplit("/jobs/", 1)
            operation = self.http.request("POST", self.base + parent + "/jobs", params={"jobId": identifier}, json={"template": template, "labels": {"cloudmatch-attempt": execution.id}}).json()
            for _ in range(10):
                if operation.get("done"):
                    if operation.get("error"):
                        raise BrokerError("provider_submission_failed", "Cloud Run job creation failed; reconcile before retrying", 502)
                    break
                time.sleep(1)
                operation = self.operation(operation["name"])
            else:
                raise BrokerError("provider_submission_unknown", "Cloud Run job creation is still pending; reconcile its operation", 502)
        # Re-read and send the etag so a changed cloud job cannot silently run.
        self.definition = self.http.request("GET", self.base + self.name).json()
        self.validate(job)
        if not self.definition.get("etag"):
            raise ValueError("GCP job etag is missing")
        body = {"etag": self.definition["etag"]}
        if environment:
            override = {"env": [{"name": k, "value": v} for k, v in environment.items()]}
            container = self._template(self.definition)
            if container.get("name"):
                override["name"] = container["name"]
            body["overrides"] = {"containerOverrides": [override]}
        result = self.http.request("POST", self.base + self.name + ":run", json=body).json()
        identifier = result["name"]
        if not identifier.startswith(self.name.split("/jobs/")[0] + "/operations/"):
            raise ValueError("Unexpected GCP operation resource")
        return identifier

    def operation(self, identifier):
        prefix = self.name.split("/jobs/")[0] + "/operations/"
        if not identifier.startswith(prefix) or not re.fullmatch(r"[a-zA-Z0-9_-]+", identifier[len(prefix):]):
            raise ValueError("Unexpected GCP operation resource")
        return self.http.request("GET", self.base + identifier).json()

    def verify_submission(self, identifier, attempt_id, worker_token):
        operation = self.operation(identifier)
        name = operation.get("metadata", {}).get("name") or operation.get("response", {}).get("name")
        prefix = self.name + "/executions/"
        if not name or not name.startswith(prefix) or not re.fullmatch(r"[a-zA-Z0-9_-]+", name[len(prefix):]):
            return False
        execution = self.http.request("GET", self.base + name).json()
        return execution.get("job") == self.name and assigned_environment(execution.get("template", {}).get("containers", []), attempt_id, worker_token)

    def get_status(self, execution):
        operation = self.operation(execution.provider_job_id)
        resource = operation.get("metadata", {}).get("name") or operation.get("response", {}).get("name")
        prefix = self.name + "/executions/"
        if resource and resource.startswith(prefix) and re.fullmatch(r"[a-zA-Z0-9_-]+", resource[len(prefix):]):
            result = self.http.request("GET", self.base + resource).json()
            if result.get("job") != self.name:
                raise BrokerError("provider_status_unavailable", "Execution does not belong to the configured job", 502)
            if not result.get("completionTime"):
                return "running"
            if result.get("cancelledCount", 0):
                return "cancelled"
            return "succeeded" if result.get("succeededCount", 0) == 1 and not result.get("failedCount", 0) else "failed"
        if not operation.get("done"):
            return "running"
        if operation.get("error"):
            return "cancelled" if operation["error"].get("code") == 1 else "failed"
        raise BrokerError("provider_status_unavailable", "Operation completed without a verifiable execution resource", 502)

    def cancel(self, identifier):
        if not identifier:
            return
        operation = self.operation(identifier)
        resource = operation.get("metadata", {}).get("name") or operation.get("response", {}).get("name")
        if not resource or not resource.startswith(self.name + "/executions/"):
            raise BrokerError("execution_not_cancellable", "Execution name is not available yet; refresh and retry cancellation", 409)
        self.http.request("POST", self.base + resource + ":cancel", json={})


class AzureAdapter:
    version = "2025-07-01"

    def __init__(self, client, token, region, deployment):
        self.http = CloudHTTP(client, token, "management.azure.com")
        self.url = (f"https://management.azure.com/subscriptions/{deployment.subscription}/resourceGroups/"
                    f"{deployment.resource_group}/providers/Microsoft.App/jobs/{deployment.job}")
        self.region = region
        self.definition = self.http.request("GET", self.url, params={"api-version": self.version}).json()
        self._template()

    def _template(self):
        properties = self.definition["properties"]
        config = properties["configuration"]
        manual = config.get("manualTriggerConfig", {})
        if config.get("replicaRetryLimit") != 0:
            raise ValueError("Workers must disable provider replica retries")
        template = properties["template"]
        if (self.definition["location"].lower() != self.region.lower() or config["triggerType"] != "Manual"
                or manual.get("parallelism", 1) != 1 or manual.get("replicaCompletionCount", 1) != 1
                or len(template["containers"]) != 1 or template.get("initContainers")):
            raise ValueError("Only regional single-replica manual Azure jobs without init containers are supported")
        return template["containers"][0]

    def validate(self, job):
        container = self._template()
        if job.protocol == "native-v1":
            if not job.estimated_seconds <= self.definition["properties"]["configuration"].get("replicaTimeout", 0) <= job.timeout_seconds:
                raise BrokerError("native_timeout", "Azure job's finite replicaTimeout must be at most the requested timeout", 422)
            job = job.model_copy(update={"container_image": container["image"], "command": container.get("command", []) + container.get("args", [])})
        validate_container(job, container, container["resources"]["cpu"], container["resources"]["memory"])

    def submit(self, execution, job, environment=None):
        self.definition = self.http.request("GET", self.url, params={"api-version": self.version}).json()
        self.validate(job)
        # Send the validated execution template, not a mutable server default.
        template = deepcopy(self.definition["properties"]["template"])
        if job.protocol == "native-v1":
            template["containers"][0].update(image=job.container_image, command=job.command[:1], args=job.command[1:])
        if environment:
            container = template["containers"][0]
            container["env"] = [e for e in container.get("env", []) if e["name"] not in environment] + [{"name": k, "value": v} for k, v in environment.items()]
        response = self.http.request("POST", self.url + "/start", params={"api-version": self.version}, json=template)
        if response.status_code == 202:
            location = response.headers.get("Location")
            if not location:
                raise ValueError("Azure accepted submission without a tracking URL")
            if urlparse(location).hostname != "management.azure.com":
                raise ValueError("Unexpected Azure operation URL")
            return location
        name = response.json()["name"]
        if "/" in name or "?" in name or "#" in name:
            raise ValueError("Unexpected Azure execution name")
        return self.url + f"/executions/{name}?api-version={self.version}"

    def get_status(self, execution):
        if "/executions/" in execution.provider_job_id:
            if not execution.provider_job_id.startswith(self.url + "/executions/"):
                raise BrokerError("invalid_provider_id", "Execution does not belong to the configured Azure job", 422)
            name = urlparse(execution.provider_job_id).path.rsplit("/", 1)[-1]
            url = self.url + "/executions"
            for _ in range(10):
                response = self.http.request("GET", url, params={"api-version": self.version} if "?" not in url else None)
                page = response.json()
                for item in page.get("value", []):
                    if item.get("name") == name:
                        return {"Succeeded": "succeeded", "Failed": "failed", "Stopped": "cancelled"}.get(item.get("properties", {}).get("status"), "running")
                url = page.get("nextLink")
                if not url:
                    break
            raise BrokerError("provider_status_unavailable", "Azure execution is not present in execution history", 502)
        response = self.http.request("GET", execution.provider_job_id)
        if response.status_code == 202:
            return "running"
        result = response.json()
        resource = result.get("id")
        expected = self.url.removeprefix("https://management.azure.com") + "/executions/"
        if resource and resource.startswith(expected):
            return self.get_status(SimpleNamespace(provider_job_id="https://management.azure.com" + resource + f"?api-version={self.version}"))
        status = result.get("properties", {}).get("status") or result.get("status")
        if status in ("Succeeded", "Failed", "Stopped"):
            raise BrokerError("provider_status_unavailable", "Azure operation completed without an execution resource; reconcile the confirmed execution ID", 502)
        return "running"

    def verify_submission(self, identifier, attempt_id, worker_token):
        parsed = urlparse(identifier)
        prefix = self.url.removeprefix("https://management.azure.com") + "/executions/"
        if parsed.scheme != "https" or parsed.hostname != "management.azure.com" or parsed.username or parsed.password or not parsed.path.startswith(prefix):
            return False
        name = parsed.path[len(prefix):]
        if not re.fullmatch(r"[a-zA-Z0-9_.()-]+", name):
            return False
        execution = self.http.request("GET", self.url + "/executions/" + name, params={"api-version": self.version}).json()
        return assigned_environment(execution.get("properties", {}).get("template", {}).get("containers", []), attempt_id, worker_token)

    def cancel(self, identifier):
        if not identifier:
            return
        if "/executions/" not in identifier:
            response = self.http.request("GET", identifier)
            resource = response.json().get("id") if response.status_code != 202 else None
            expected = self.url.removeprefix("https://management.azure.com") + "/executions/"
            if not resource or not resource.startswith(expected):
                raise BrokerError("execution_not_cancellable", "Azure execution ID is not available yet; refresh and retry", 409)
            identifier = "https://management.azure.com" + resource
        if not identifier.startswith(self.url + "/executions/"):
            raise BrokerError("invalid_provider_id", "Execution does not belong to the configured Azure job", 422)
        base = identifier.split("?", 1)[0]
        self.http.request("POST", base + "/stop", params={"api-version": self.version})
