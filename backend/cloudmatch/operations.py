"""Read-only cloud readiness, configured job templates, logs and bounded text outputs."""
import secrets
from .core import BrokerError
from .database import now


PROVIDERS = ("aws", "gcp", "azure", "ibm")


def templates(registry):
    result = []
    for identifier, adapter in registry.real.items():
        if identifier in registry.connection_errors:
            continue
        provider, region = identifier.split(":", 1)
        if provider == "aws":
            definition, container = adapter.definition, adapter.container
            cpu, memory = int(definition["cpu"]) / 1024, int(definition["memory"]) / 1024
            command = container.get("command", [])
            name = definition["taskDefinitionArn"].rsplit("/", 1)[-1]
        else:
            from .cloud_jobs import memory_gib
            container = adapter._template(adapter.definition) if provider == "gcp" else adapter._template()
            limits = container["resources"]["limits"] if provider == "gcp" else container["resources"]
            cpu, memory = float(limits["cpu"]), float(memory_gib(limits["memory"]))
            command = container.get("command", []) + container.get("args", [])
            name = adapter.name if provider == "ibm" else adapter.name.rsplit("/", 1)[-1] if provider == "gcp" else adapter.definition.get("name", adapter.url.split("/")[-1])
        environment = container.get("environment", []) if provider == "aws" else container.get("env", [])
        protocol = next((item.get("value") for item in environment if item.get("name") == "CLOUDMATCH_WORKER_PROTOCOL"), None)
        revision = adapter.task_definition if provider == "aws" else adapter.definition.get("etag", name)
        if provider == "ibm":
            import hashlib, json
            revision = hashlib.sha256(json.dumps({key: adapter.definition.get(key) for key in (*adapter.fields, "run_mode", "scale_array_spec", "scale_retry_limit", "scale_max_execution_time")}, sort_keys=True).encode()).hexdigest()
        result.append({"protocol": protocol, "revision": revision, "id": identifier, "provider": provider, "region": region, "name": name,
            "provider_timeout_seconds": adapter.definition.get("properties", {}).get("configuration", {}).get("replicaTimeout") if provider == "azure" else None,
            "connection_id": getattr(adapter, "connection_id", None), "connection_revision": getattr(adapter, "connection_revision", None),
            "image": container["image"], "cpu_cores": cpu, "memory_gb": memory, "command": command})
    return result


def connection_failure(error):
    name = type(error).__name__
    response = getattr(error, "response", {})
    code = response.get("Error", {}).get("Code", "") if isinstance(response, dict) else ""
    status = getattr(error, "status_code", None)
    if isinstance(error, ModuleNotFoundError):
        state, message = "sdk_missing", "Install the provider's optional SDK in the API environment."
    elif code in ("AccessDenied", "AccessDeniedException", "UnauthorizedOperation") or status == 403 or "HTTP 403" in str(error):
        state, message = "permission_denied", "The identity cannot read this job. Check its scoped cloud permissions."
    elif code in ("ExpiredToken", "ExpiredTokenException", "InvalidClientTokenId") or status == 401 or name in ("TokenRetrievalError", "UnauthorizedSSOTokenError") or "HTTP 401" in str(error):
        state, message = "credentials_expired", "Sign in again on the API host, then retry this check."
    elif name in ("NoCredentialsError", "ProfileNotFound", "DefaultCredentialsError", "CredentialUnavailableError", "ClientAuthenticationError"):
        state, message = "credentials_missing", "The API cannot read cloud credentials. Sign in on its host or configure a workload identity."
    elif "NotFound" in code or status == 404 or "HTTP 404" in str(error):
        state, message = "resource_missing", "The configured cloud job was not found. Check its region and identifier."
    else:
        state, message = "configuration_error", "The connection could not be verified. Check the job definition, network and API server logs."
    return {"state": state, "message": message}


def connections(settings, registry):
    rows = []
    for provider in PROVIDERS:
        deployments = getattr(settings, provider + "_deployments")
        ready = [key for key in registry.real if key.startswith(provider + ":") and key not in registry.connection_errors]
        state = "ready" if ready else "execution_disabled" if deployments and settings.execution_mode != "real" else "check_required" if deployments else "not_configured"
        failure = next((value for key, value in registry.connection_errors.items() if key.startswith(provider + ":")), None)
        rows.append({"provider": provider, "state": failure["state"] if failure and not ready else state, "configured": bool(deployments),
            "execution_enabled": bool(ready), "regions": list(deployments),
            "message": failure["message"] if failure and not ready else {"ready": "Configured identity and execution profile are readable; live execution remains unverified.",
                "execution_disabled": "Deployment is configured. Execution is switched off on the server.",
                "not_configured": "Add a project or subscription and a compatible container job.",
                "check_required": "Check credentials, permissions and job configuration."}[state]})
    return rows


def check_connection(provider, settings):
    if provider not in PROVIDERS:
        raise BrokerError("not_found", "Unknown cloud provider", 404)
    if not getattr(settings, provider + "_deployments"):
        return {"provider": provider, "state": "not_configured", "message": "No deployment is configured. Follow the setup instructions first.", "checked_at": now(), "templates": []}
    from .providers import AdapterRegistry
    values = {p + "_deployments": getattr(settings, p + "_deployments") if p == provider else {} for p in PROVIDERS}
    values.update(execution_mode="real", api_key=settings.api_key if len(settings.api_key) >= 32 else secrets.token_urlsafe(32))
    registry = None
    try:
        registry = AdapterRegistry(settings.model_copy(update=values))
        if not registry.real:
            failure = next(iter(registry.connection_errors.values()), {"state": "configuration_error", "message": "No compatible job could be verified."})
            return {"provider": provider, **failure, "checked_at": now(), "templates": []}
        return {"provider": provider, "state": "ready", "message": "Credentials and the configured job are valid. This check did not run a job.",
            "checked_at": now(), "templates": templates(registry)}
    except Exception as error:
        failure = connection_failure(error)
        return {"provider": provider, **failure, "checked_at": now(), "templates": []}
    finally:
        if registry:
            registry.close()


