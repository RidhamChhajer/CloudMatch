"""Commit-pinned repository builds run only in the customer's Google Cloud project."""
import re
from sqlalchemy import select, update, func
from pydantic import Field, field_validator
from .schemas import Contract
from .database import RepositoryBuild, CloudConnection, ServiceHeartbeat, Attempt, now, serialize, coordinator_health
from .core import BrokerError
from .connections import owned
from .cloud_jobs import CloudHTTP
from .signals import age_seconds


class RepositoryInput(Contract):
    connection_id: str = Field(min_length=1, max_length=36)
    repository: str = Field(pattern=r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?$", max_length=255)
    commit: str = Field(pattern=r"^[a-f0-9]{40}$")
    dockerfile: str = Field("Dockerfile", max_length=200)
    timeout_seconds: int = Field(300, ge=60, le=600)

    @field_validator("dockerfile")
    @classmethod
    def safe_path(cls, value):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", value) or any(part in (".", "..") for part in value.split("/")):
            raise ValueError("Dockerfile must be a relative path without traversal")
        return value


def get(db, project, identifier):
    row = db.scalar(select(RepositoryBuild).where(RepositoryBuild.id == identifier, RepositoryBuild.project_id == project).with_for_update())
    if not row:
        raise BrokerError("not_found", "Repository build not found", 404)
    return row


def create(svc, payload):
    connection = owned(svc.db, svc.project_id, payload.connection_id)
    if not connection.enabled or connection.provider != "gcp" or not connection.configuration.get("build_repository") or not connection.configuration.get("build_service_account"):
        raise BrokerError("build_unconfigured", "Connect a Google project with its Artifact Registry repository and dedicated build service account", 409)
    row = RepositoryBuild(project_id=svc.project_id, connection_id=connection.id, connection_revision=connection.revision, specification=payload.model_dump(mode="json"))
    svc.db.add(row); svc.db.flush()
    svc.audit(svc.project_id, "repository_build_review:" + row.id)
    svc.db.commit()
    return serialize(row)


def approve(svc, identifier):
    row = get(svc.db, svc.project_id, identifier)
    connection = owned(svc.db, svc.project_id, row.connection_id)
    if row.status in ("queued", "submitting", "running", "succeeded", "submission_unknown"):
        return serialize(row)
    if row.status != "review" or row.cancel_requested or not connection.enabled or connection.revision != row.connection_revision:
        raise BrokerError("build_changed", "The build or connection changed; prepare a fresh build", 409)
    if svc.settings.execution_mode != "real" or not coordinator_health(svc.db)["healthy"]:
        raise BrokerError("execution_disabled", "Enable execution with a healthy coordinator before approving a billable build", 409)
    row.status = "queued"
    svc.audit(svc.project_id, "repository_build_approved:" + row.id)
    svc.db.commit()
    return serialize(row)


def cancel(svc, identifier):
    row = get(svc.db, svc.project_id, identifier)
    row.cancel_requested = True
    if row.status in ("review", "queued"):
        row.status = "cancelled"
    svc.audit(svc.project_id, "repository_build_cancel:" + row.id)
    svc.db.commit()
    return serialize(row)


def tick(svc):
    db = svc.db
    builds = list(db.scalars(select(RepositoryBuild.id).where(RepositoryBuild.project_id == svc.project_id, RepositoryBuild.status.in_(("queued", "submitting", "running")))))
    for identifier in builds:
        row = db.scalar(select(RepositoryBuild).where(RepositoryBuild.id == identifier).with_for_update(skip_locked=True))
        if row is None: continue
        db.scalar(select(ServiceHeartbeat).where(ServiceHeartbeat.name == "coordinator").with_for_update())
        connection = db.scalar(select(CloudConnection).where(CloudConnection.id == row.connection_id).with_for_update().execution_options(populate_existing=True))
        if row.status == "queued" and (row.cancel_requested or not connection.enabled or connection.revision != row.connection_revision):
            row.status, row.error = "cancelled", "Build cancelled or its cloud connection changed"
            db.commit(); continue
        adapter = svc.registry.real.get(connection.provider + ":" + connection.region)
        if not adapter:
            db.rollback(); continue
        http = CloudHTTP(adapter.http.client, adapter.http.token, "cloudbuild.googleapis.com")
        root = "https://cloudbuild.googleapis.com/v1/projects/" + connection.configuration["deployment"]["project"] + "/locations/" + connection.region
        image = connection.configuration["build_repository"] + "/cloudmatch:" + row.id
        if row.status == "submitting":
            if age_seconds(row.started_at) > 120:
                row.status, row.error = "submission_unknown", "Build submission outcome is unknown. Reconcile the tagged build; no automatic retry."
            db.commit(); continue
        if row.status == "queued":
            db.scalar(select(ServiceHeartbeat).where(ServiceHeartbeat.name == "coordinator").with_for_update())
            count = db.scalar(select(func.count()).select_from(RepositoryBuild).where(RepositoryBuild.status.in_(("submitting", "running", "submission_unknown"))))
            attempts = db.scalar(select(func.count()).select_from(Attempt).where(Attempt.status.in_(("submitting", "running", "cancelling", "submission_unknown"))))
            if count + attempts >= svc.settings.maximum_active_attempts:
                db.commit(); continue
            payload = RepositoryInput(**row.specification)
            row.status, row.started_at = "submitting", now()
            db.commit()  # Durable intent before starting a paid build.
            try:
                body = {"source": {"gitSource": {"url": payload.repository, "revision": payload.commit}},
                    "steps": [{"name": "gcr.io/cloud-builders/docker", "args": ["build", "--network=default", "-f", payload.dockerfile, "-t", image, "."]}],
                    "images": [image], "timeout": str(payload.timeout_seconds) + "s", "queueTtl": "600s", "tags": ["cloudmatch-" + row.id],
                    "serviceAccount": connection.configuration["build_service_account"], "options": {"logging": "CLOUD_LOGGING_ONLY"}}
                result = http.request("POST", root + "/builds", params={"projectId": connection.configuration["deployment"]["project"]}, json=body).json()
                operation = result["name"]
                if not re.fullmatch(r"projects/[A-Za-z0-9_-]+/locations/" + re.escape(connection.region) + r"/operations/[A-Za-z0-9_-]+", operation):
                    raise ValueError("Unexpected build operation")
                row.operation, row.status = operation, "running"
            except Exception:
                row.status, row.error = "submission_unknown", "Build submission could not be confirmed; find its cloudmatch tag before reconciling. No retry was issued."
            db.commit(); continue
        try:
            operation = http.request("GET", "https://cloudbuild.googleapis.com/v1/" + row.operation).json()
            build = operation.get("metadata", {}).get("build") or operation.get("response", {})
            name = build.get("name", "")
            source = build.get("source", {}).get("gitSource", {})
            if source.get("url") != row.specification["repository"] or source.get("revision") != row.specification["commit"]:
                raise ValueError("Build source/commit changed")
            if build.get("projectId") != connection.configuration["deployment"]["project"] or not re.fullmatch(r"projects/[A-Za-z0-9_-]+/locations/" + re.escape(connection.region) + r"/builds/[A-Za-z0-9_-]+", name) or "cloudmatch-" + row.id not in build.get("tags", []):
                raise ValueError("Build ownership could not be verified")
            state = build.get("status")
            if row.cancel_requested and state not in ("SUCCESS", "FAILURE", "CANCELLED", "TIMEOUT", "EXPIRED", "INTERNAL_ERROR"):
                http.request("POST", "https://cloudbuild.googleapis.com/v1/" + name + ":cancel", json={})
            elif state == "SUCCESS":
                outputs = build.get("results", {}).get("images", [])
                result = next((item for item in outputs if item.get("name") == image and re.fullmatch(r"sha256:[a-f0-9]{64}", item.get("digest", ""))), None)
                if not result: raise ValueError("Build did not return the approved image digest")
                row.result_image, row.status = image.split(":", 1)[0] + "@" + result["digest"], "succeeded"
            elif state in ("FAILURE", "CANCELLED", "TIMEOUT", "EXPIRED", "INTERNAL_ERROR"):
                row.status, row.error = ("cancelled" if state == "CANCELLED" else "failed"), "Cloud Build ended with " + state
        except Exception:
            row.error = "Build status/ownership could not be confirmed; polling only"
        db.commit()


class BuildReconcile(Contract):
    operation: str = Field(pattern=r"^projects/[A-Za-z0-9_-]+/locations/[a-z0-9-]+/operations/[A-Za-z0-9_-]+$", max_length=1024)


def reconcile(svc, identifier, payload):
    row = get(svc.db, svc.project_id, identifier)
    if row.status != "submission_unknown":
        raise BrokerError("invalid_state", "Only an uncertain build can be reconciled", 409)
    connection = owned(svc.db, svc.project_id, row.connection_id)
    adapter = svc.registry.real.get(connection.provider + ":" + connection.region)
    if not adapter:
        raise BrokerError("connection_unavailable", "Restore this workspace's original cloud access first", 409)
    http = CloudHTTP(adapter.http.client, adapter.http.token, "cloudbuild.googleapis.com")
    operation = http.request("GET", "https://cloudbuild.googleapis.com/v1/" + payload.operation).json()
    build = operation.get("metadata", {}).get("build") or operation.get("response", {})
    source = build.get("source", {}).get("gitSource", {})
    expected = RepositoryInput(**row.specification)
    if (build.get("projectId") != connection.configuration["deployment"]["project"] or "cloudmatch-" + row.id not in build.get("tags", [])
            or source.get("url") != expected.repository or source.get("revision") != expected.commit
            or "/locations/" + connection.region + "/operations/" not in payload.operation):
        raise BrokerError("invalid_reconciliation", "Provider evidence does not prove this exact workspace build, source and commit", 409)
    row.operation, row.status = payload.operation, "running"
    svc.audit(svc.project_id, "repository_build_reconciled:" + row.id)
    svc.db.commit()
    return serialize(row)
