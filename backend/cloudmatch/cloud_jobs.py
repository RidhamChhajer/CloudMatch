"""Finite cloud jobs through documented APIs and official credential libraries."""
from decimal import Decimal
from copy import deepcopy
from types import SimpleNamespace
from urllib.parse import urlparse
import httpx
import hmac
import re
from .core import BrokerError


IBM_REGIONS = ("us-south", "eu-de", "jp-tok")


def ibm_memory_gib(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(G|M)", str(value))
    if not match or Decimal(match[1]) <= 0:
        raise ValueError("IBM memory must be a positive decimal G or M quantity")
    return Decimal(match[1]) * (10 ** (9 if match[2] == "G" else 6)) / (2 ** 30)


def ibm_profile_memory(cpu, minimum_gib):
    cpu = Decimal(str(cpu))
    if cpu not in {Decimal("0.125"), Decimal("0.25"), Decimal("0.5"), 1, 2, 4, 6, 8, 10, 12}:
        raise ValueError("Unsupported IBM job CPU profile")
    for multiplier in (2, 4, 8) if cpu <= 6 else (2, 4):
        memory = cpu * multiplier * (10 ** 9) / (2 ** 30)
        if memory >= Decimal(str(minimum_gib)):
            return float(memory)
    raise ValueError("No IBM memory profile supplies the requested RAM")


def resource_profile(provider, cpu, memory):
    """Exact requested limits, except IBM's documented decimal-GB allocation rounding."""
    c, m = Decimal(str(cpu)), Decimal(str(memory))
    valid = False
    if provider == "aws":
        sizes = {Decimal("0.25"): (Decimal("0.5"), 1, 2), Decimal("0.5"): (1, 2, 3, 4),
                 1: range(2, 9), 2: range(4, 17), 4: range(8, 31), 8: range(16, 61, 4),
                 16: range(32, 121, 8), 32: (60, 120, 244)}
        valid = m in sizes.get(c, ())
    elif provider == "azure":
        valid = Decimal("0.25") <= c <= 4 and c % Decimal("0.25") == 0 and m == c * 2
    elif provider == "gcp":
        bounds = {1: (Decimal("0.5"), 4), 2: (Decimal("0.5"), 8), 4: (2, 16), 6: (4, 24), 8: (4, 32)}
        valid = c in bounds and bounds[c][0] <= m <= bounds[c][1]
    elif provider == "ibm":
        return {"cpu_cores": float(c), "memory_gb": ibm_profile_memory(c, m)}
    if not valid:
        raise ValueError(f"Unsupported {provider} job CPU/RAM configuration: {cpu} vCPU / {memory} GiB; choose a supported profile")
    return {"cpu_cores": float(c), "memory_gb": float(m)}


def ibm_client(api_key, region):
    from ibm_cloud_sdk_core.authenticators import IAMAuthenticator
    from ibm_code_engine_sdk.code_engine_v2 import CodeEngineV2
    if region not in IBM_REGIONS or not api_key:
        raise ValueError("A supported IBM Code Engine region and scoped API key are required")
    auth = IAMAuthenticator(api_key)
    auth.token_manager.http_config = {"timeout": (5, 15)}
    client = CodeEngineV2(authenticator=auth, version="2026-09-04")
    client.set_service_url(f"https://api.{region}.codeengine.cloud.ibm.com/v2")
    client.set_http_config({"timeout": (5, 15), "allow_redirects": False})
    client.disable_retries()
    return client


class IBMAdapter:
    # Copy the approved configuration into a standalone run, avoiding mutable job inheritance.
    fields = ("image_reference", "image_secret", "run_arguments", "run_commands", "run_as_user",
              "run_compute_resource_token_enabled", "run_service_account", "run_env_variables", "run_volume_mounts",
              "scale_cpu_limit", "scale_memory_limit", "scale_ephemeral_storage_limit")

    def __init__(self, client, region, deployment):
        if region not in IBM_REGIONS:
            raise ValueError("Unsupported IBM Code Engine region")
        self.client, self.region, self.project, self.name = client, region, deployment.project, deployment.job
        self.definition = client.get_job(self.project, self.name).get_result()
        self._template()

    def _template(self):
        d = self.definition
        if (d.get("project_id", self.project) != self.project or d.get("region", self.region) != self.region
                or d.get("run_mode", "task") != "task" or d.get("scale_retry_limit") != 0
                or not re.fullmatch(r"\d+", d.get("scale_array_spec", "0"))
                or not 1 <= d.get("scale_max_execution_time", 0) <= 86400):
            raise ValueError("IBM requires a regional single-instance task with zero retries and a finite timeout")
        cpu, memory = Decimal(d["scale_cpu_limit"]), ibm_memory_gib(d["scale_memory_limit"])
        if not cpu.is_finite() or cpu <= 0:
            raise ValueError("Invalid IBM CPU limit")
        env = [{"name": e["name"], "value": e.get("value", "")} for e in d.get("run_env_variables", []) if e.get("type") == "literal" and e.get("name")]
        return {"image": d["image_reference"], "command": d.get("run_commands", []), "args": d.get("run_arguments", []),
                "env": env, "resources": {"cpu": str(cpu), "memory": str(memory) + "Gi"}}

    def validate(self, job):
        c = self._template()
        if (Decimal(str(job.cpu_cores)) != Decimal(c["resources"]["cpu"])
                or Decimal(str(job.memory_gb)) > memory_gib(c["resources"]["memory"])):
            raise BrokerError("unsupported_workload", "IBM base profile must supply the requested CPU and at least the requested RAM", 422)
        if job.protocol != "native-v1" and (job.container_image != c["image"] or job.command != c["command"] + c["args"]):
            raise BrokerError("unsupported_workload", "Artifact program must match the IBM base job", 422)

    def submit(self, execution, job, environment=None):
        self.validate(job)
        body = {key: deepcopy(self.definition[key]) for key in self.fields if key in self.definition}
        if job.protocol == "native-v1":
            body.update(image_reference=job.container_image, run_commands=job.command[:1], run_arguments=job.command[1:])
        if environment:
            body["run_env_variables"] = [e for e in body.get("run_env_variables", []) if e.get("name") not in environment] + [
                {"name": k, "type": "literal", "value": v} for k, v in environment.items()]
        name = "cloudmatch-" + execution.id
        result = self.client.create_job_run(self.project, name=name, run_mode="task", scale_array_spec="0",
            scale_max_execution_time=job.timeout_seconds, scale_retry_limit=0, **body).get_result()
        if result.get("name") != name or result.get("project_id") != self.project:
            raise BrokerError("provider_submission_unknown", "IBM did not return the expected job-run identity; reconcile before retrying", 502)
        return name

    def _run(self, identifier):
        if not re.fullmatch(r"cloudmatch-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", identifier):
            raise BrokerError("invalid_provider_id", "Unexpected IBM job-run name", 422)
        result = self.client.get_job_run(self.project, identifier).get_result()
        if result.get("name") != identifier or result.get("project_id") != self.project:
            raise BrokerError("invalid_provider_id", "IBM job run does not belong to this project", 422)
        return result

    def get_status(self, execution):
        from ibm_cloud_sdk_core import ApiException
        if execution.provider_job_id != "cloudmatch-" + execution.id:
            raise BrokerError("invalid_provider_id", "IBM job run does not match this attempt", 422)
        try:
            run = self._run(execution.provider_job_id)
        except ApiException as error:
            if error.status_code == 404 and execution.status == "cancelling":
                return "cancelled"
            raise
        if run.get("status") == "failed":
            return "failed"
        if run.get("status") == "completed":
            detail = run.get("status_details", {})
            if detail.get("succeeded") == 1 and detail.get("requested") == 1 and not any(detail.get(k, 0) for k in ("failed", "running", "pending", "unknown")):
                return "succeeded"
            raise BrokerError("provider_status_unavailable", "IBM completion lacks single-instance success evidence", 502)
        if run.get("status") not in ("pending", "running"):
            raise BrokerError("provider_status_unavailable", "Unrecognized IBM execution status", 502)
        return "running"

    def verify_submission(self, identifier, attempt_id, worker_token):
        if identifier != "cloudmatch-" + attempt_id:
            return False
        run = self._run(identifier)
        env = {e.get("name"): e.get("value", "") for e in run.get("run_env_variables", []) if e.get("type") == "literal"}
        return env.get("CLOUDMATCH_ATTEMPT_ID") == attempt_id and hmac.compare_digest(env.get("CLOUDMATCH_WORKER_TOKEN", ""), worker_token)

    def cancel(self, identifier):
        from ibm_cloud_sdk_core import ApiException
        if not identifier:
            return
        try:
            self._run(identifier)
            self.client.delete_job_run(self.project, identifier)
        except ApiException as error:
            if error.status_code != 404:
                raise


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
