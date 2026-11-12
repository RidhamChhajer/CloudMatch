"""Workspace-owned cloud accounts. Secret decryption never falls back to host identities."""
import json
import re
from contextlib import contextmanager
from functools import partial
from typing import Literal
from cryptography.fernet import Fernet, MultiFernet, InvalidToken
from pydantic import Field, SecretStr, model_validator
from sqlalchemy import select, func
from .core import AWSDeployment, GCPDeployment, AzureDeployment, IBMDeployment, BrokerError
from .schemas import Contract
from .database import CloudConnection, Attempt, Part, Task, Asset, uid
from .providers import AdapterRegistry, AWSAdapter
from .cloud_jobs import GCPAdapter, AzureAdapter, IBMAdapter, IBM_REGIONS, ibm_client
from .assets import AssetStore
from .operations import connection_failure


class ConnectionInput(Contract):
    name: str = Field(min_length=1, max_length=120)
    provider: Literal["aws", "gcp", "azure", "ibm"]
    region: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,60}$")
    deployment: dict
    credentials: dict[str, SecretStr]
    build_repository: str = Field("", max_length=255)
    build_service_account: str = Field("", max_length=255)
    artifact_bucket: str = Field("", pattern=r"^([a-z0-9][a-z0-9.-]{1,61}[a-z0-9])?$")

    @model_validator(mode="after")
    def provider_contract(self):
        if not self.name.strip():
            raise ValueError("Connection name cannot be blank")
        model = {"aws": AWSDeployment, "gcp": GCPDeployment, "azure": AzureDeployment, "ibm": IBMDeployment}[self.provider]
        if set(self.deployment) - set(model.model_fields):
            raise ValueError("Unknown cloud deployment setting")
        self.deployment = model.model_validate(self.deployment).model_dump(mode="json")
        required = {"aws": {"access_key_id", "secret_access_key"}, "gcp": {"service_account_json"}, "azure": {"tenant_id", "client_id", "client_secret"}, "ibm": {"api_key"}}[self.provider]
        if not required.issubset(self.credentials) or set(self.credentials) - required - ({"session_token"} if self.provider == "aws" else set()):
            raise ValueError("Provide only the required scoped credentials for this provider")
        if any(not value.get_secret_value() or len(value.get_secret_value()) > 16000 for value in self.credentials.values()):
            raise ValueError("Credential fields must be nonempty and bounded")
        if len(json.dumps({key: value.get_secret_value() for key, value in self.credentials.items()}).encode()) > 16384:
            raise ValueError("The combined credential payload exceeds 16 KiB")
        if self.provider != "aws" and self.artifact_bucket:
            raise ValueError("The current versioned artifact protocol requires AWS S3")
        if self.provider == "ibm" and self.region not in IBM_REGIONS:
            raise ValueError("Choose a supported IBM Code Engine region")
        if self.provider == "gcp":
            try:
                info = json.loads(self.credentials["service_account_json"].get_secret_value())
                if info.get("type") != "service_account" or info.get("token_uri") != "https://oauth2.googleapis.com/token" or info.get("universe_domain", "googleapis.com") != "googleapis.com" or info.get("project_id") != self.deployment["project"]:
                    raise ValueError()
            except (ValueError, TypeError, AttributeError):
                raise ValueError("Use a Google service-account credential for the selected project and official token endpoint") from None
        if self.build_repository or self.build_service_account:
            project = self.deployment.get("project", "")
            if self.provider != "gcp" or not re.fullmatch(r"[a-z0-9-]+-docker\.pkg\.dev/" + re.escape(project) + r"/[a-z0-9_-]+", self.build_repository) or not re.fullmatch(r"projects/" + re.escape(project) + r"/serviceAccounts/[a-z0-9-]+@" + re.escape(project) + r"\.iam\.gserviceaccount\.com", self.build_service_account):
                raise ValueError("Builds require a repository and dedicated build service account in the connected Google project")
        if self.provider == "azure" and any(not re.fullmatch(r"[a-fA-F0-9-]{36}", self.credentials[key].get_secret_value()) for key in ("tenant_id", "client_id")):
            raise ValueError("Azure tenant/client IDs must be UUIDs")
        return self


def cipher(settings):
    try:
        import base64
        import hashlib
        keys = [key.strip() for key in settings.connection_keys.get_secret_value().split(",") if key.strip()]
        if any(len(key) < 32 for key in keys):
            raise ValueError("Weak encryption secret")
        return MultiFernet([Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest())) for key in keys])
    except (ValueError, TypeError):
        raise BrokerError("secret_store_unconfigured", "Configure a separate Fernet connection encryption key before connecting accounts", 409) from None


def summary(row):
    return {"id": row.id, "name": row.name, "provider": row.provider, "region": row.region, "configuration": row.configuration,
        "revision": row.revision, "enabled": row.enabled, "state": row.state, "created_at": row.created_at}


def rows(db, project):
    return list(db.scalars(select(CloudConnection).where(CloudConnection.project_id == project).order_by(CloudConnection.provider, CloudConnection.region)))


def save(db, settings, project, payload):
    if not settings.workspace_clouds:
        raise BrokerError("workspace_clouds_disabled", "Workspace cloud connections are disabled in this installation", 409)
    from .database import Project
    db.scalar(select(Project).where(Project.id == project).with_for_update())
    active = db.scalar(select(func.count()).select_from(Attempt).join(Part).join(Task).where(Task.project_id == project, Attempt.status.in_(("queued", "submitting", "running", "cancelling", "submission_unknown"))))
    from .database import RepositoryBuild
    active_build = db.scalar(select(RepositoryBuild.id).where(RepositoryBuild.project_id == project, RepositoryBuild.status.in_(("queued", "submitting", "running", "submission_unknown"))).limit(1))
    existing = next((row for row in rows(db, project) if row.provider == payload.provider and row.region == payload.region), None)
    if payload.artifact_bucket and any(row.configuration.get("artifact_bucket") and row.id != (existing.id if existing else None) for row in rows(db, project)):
        raise BrokerError("storage_already_selected", "Only one versioned artifact destination can be configured per workspace", 409)
    configuration = {"deployment": payload.deployment, "artifact_bucket": payload.artifact_bucket, "build_repository": payload.build_repository, "build_service_account": payload.build_service_account}
    if (active or active_build) and (not existing or existing.configuration != configuration):
        raise BrokerError("connection_in_use", "Active work permits credential renewal for the same configuration only; finish or reconcile before changing resources", 409)
    if existing and existing.configuration != configuration and db.scalar(select(Asset.id).where(Asset.project_id == project, Asset.status != "deleted").limit(1)):
        raise BrokerError("storage_in_use", "Preserve the storage configuration while retained assets exist", 409)
    encrypted = cipher(settings).encrypt(json.dumps({key: value.get_secret_value() for key, value in payload.credentials.items()}).encode()).decode()
    row = existing or CloudConnection(project_id=project, provider=payload.provider, region=payload.region)
    revision = existing.revision if existing and existing.configuration == configuration else uid()
    row.name, row.configuration, row.encrypted_credentials = payload.name.strip(), configuration, encrypted
    row.enabled, row.state, row.revision = True, "check_required", revision
    db.add(row); db.flush()
    return summary(row)


def owned(db, project, identifier):
    row = db.scalar(select(CloudConnection).where(CloudConnection.id == identifier, CloudConnection.project_id == project).with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise BrokerError("not_found", "Cloud connection not found", 404)
    return row


def decrypt(settings, row):
    try:
        return json.loads(cipher(settings).decrypt(row.encrypted_credentials.encode()))
    except (InvalidToken, ValueError):
        raise BrokerError("secret_store_unavailable", "Account credentials cannot be decrypted; restore the protected encryption key", 409) from None


@contextmanager
def workspace_runtime(db, settings, project, *, check=False):
    """One request/tick owns and closes its clients; credentials never enter global state."""
    registry = AdapterRegistry(settings.model_copy(update={"execution_mode": "disabled", "aws_deployments": {}, "gcp_deployments": {}, "azure_deployments": {}, "ibm_deployments": {}}))
    registry.mode = settings.execution_mode
    values = {key + "_deployments": {} for key in ("aws", "gcp", "azure", "ibm")}
    values.update(artifact_bucket="", artifact_region="ap-south-1")
    store = None
    try:
        for row in rows(db, project):
            identifier = row.provider + ":" + row.region
            config = row.configuration
            model = {"aws": AWSDeployment, "gcp": GCPDeployment, "azure": AzureDeployment, "ibm": IBMDeployment}[row.provider]
            deployment = model(**config["deployment"])
            values[row.provider + "_deployments"][row.region] = deployment
            try:
                secret = decrypt(settings, row)
                if row.provider == "aws":
                    import boto3
                    from botocore.config import Config
                    session = boto3.Session(aws_access_key_id=secret["access_key_id"], aws_secret_access_key=secret["secret_access_key"], aws_session_token=secret.get("session_token"), region_name=row.region)
                    if config.get("artifact_bucket"):
                        values.update(artifact_bucket=config["artifact_bucket"], artifact_region=row.region)
                        store = AssetStore(settings.model_copy(update=values))
                        store.uploads_enabled = row.enabled
                        store.client = session.client("s3", config=Config(signature_version="s3v4", connect_timeout=5, read_timeout=15, retries={"total_max_attempts": 2}))
                    client = session.client("ecs", config=Config(connect_timeout=5, read_timeout=15, retries={"total_max_attempts": 2}))
                    registry.clients.append(client)
                    adapter = AWSAdapter(client, deployment)
                elif row.provider == "ibm":
                    client = ibm_client(secret["api_key"], row.region)
                    registry.clients.append(client.get_http_client())
                    adapter = IBMAdapter(client, row.region, deployment)
                else:
                    import httpx
                    client = httpx.Client(timeout=15, follow_redirects=False, trust_env=False)
                    registry.clients.append(client)
                    if row.provider == "gcp":
                        from google.oauth2.service_account import Credentials
                        from google.auth.transport.requests import Request
                        creds = Credentials.from_service_account_info(json.loads(secret["service_account_json"]), scopes=["https://www.googleapis.com/auth/cloud-platform"])
                        def token(creds=creds):
                            if not creds.valid:
                                creds.refresh(partial(Request(), timeout=10))
                            return creds.token
                        adapter = GCPAdapter(client, token, row.region, deployment)
                    else:
                        from azure.identity import ClientSecretCredential
                        creds = ClientSecretCredential(secret["tenant_id"], secret["client_id"], secret["client_secret"], connection_timeout=5, read_timeout=15)
                        registry.clients.append(creds)
                        adapter = AzureAdapter(client, lambda creds=creds: creds.get_token("https://management.azure.com/.default").token, row.region, deployment)
                adapter.connection_id, adapter.connection_revision = row.id, row.revision
                registry.real[identifier] = adapter
                if not row.enabled:
                    registry.connection_errors[identifier] = {"state": "disconnected", "message": "Disconnected; new dispatch is blocked. Existing execution can still be stopped/reconciled."}
                elif check:
                    row.state = "ready"
            except Exception as error:
                registry.connection_errors[identifier] = connection_failure(error)
                if check: row.state = registry.connection_errors[identifier]["state"]
        scoped = settings.model_copy(update=values)
        store = store or AssetStore(scoped)
        yield scoped, registry, store
    finally:
        registry.close()
        if store: store.close()
