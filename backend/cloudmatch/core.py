from pathlib import Path
import os
from typing import Literal
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from urllib.parse import urlsplit
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class AWSDeployment(BaseModel):
    cluster: str
    task_definition: str
    container_name: str
    subnets: list[str] = Field(min_length=1)
    security_groups: list[str] = Field(min_length=1)
    assign_public_ip: bool = False


class GCPDeployment(BaseModel):
    project: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    job: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")


class AzureDeployment(BaseModel):
    subscription: str = Field(pattern=r"^[a-zA-Z0-9-]+$")
    resource_group: str = Field(pattern=r"^[a-zA-Z0-9_.()-]+$")
    job: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")


class IBMDeployment(BaseModel):
    project: str = Field(pattern=r"^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$")
    job: str = Field(pattern=r"^[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CLOUDMATCH_", env_file=ROOT / ".env", extra="ignore")
    database_url: str = "sqlite:///./cloudmatch.db"
    environment: Literal["development", "staging", "production"] = "development"
    auth_mode: Literal["local_key", "oidc"] = "local_key"
    public_url: str = Field(default_factory=lambda: os.environ.get("RENDER_EXTERNAL_URL", "http://127.0.0.1:3000"))
    oidc_issuer: str = "https://accounts.google.com"
    oidc_client_id: str = ""
    oidc_client_secret: SecretStr = SecretStr("")
    session_secret: SecretStr = SecretStr("")
    session_seconds: int = Field(28800, ge=300, le=86400)
    build_id: str = Field(default_factory=lambda: os.environ.get("RENDER_GIT_COMMIT", "development"))
    workspace_clouds: bool = False
    self_service_signup: bool = False
    connection_keys: SecretStr = SecretStr("")
    web_dir: Path = ROOT / "out"
    artifact_bucket: str = ""
    artifact_region: str = "ap-south-1"
    artifact_limit_bytes: int = Field(10 * 1024 * 1024, ge=1, le=100 * 1024 * 1024)
    project_storage_bytes: int = Field(100 * 1024 * 1024, ge=1)
    maximum_task_compute_usd: float = Field(.5, gt=0, le=100)
    maximum_active_attempts: int = Field(2, ge=1, le=20)
    config_dir: Path = ROOT / "config"
    execution_mode: Literal["disabled", "real"] = "disabled"
    monitor_interval_seconds: float = Field(2, gt=0)
    signal_cache_seconds: int = Field(900, ge=60)
    signal_timeout_seconds: float = Field(10, gt=0, le=30)
    api_key: str = ""
    gcp_api_key: SecretStr = SecretStr("")
    # Explicit regional meter IDs avoid guessing which Cloud Run billing SKU applies.
    gcp_price_meters: dict[str, dict[str, str]] = Field(default_factory=dict)
    aws_deployments: dict[str, AWSDeployment] = Field(default_factory=dict)
    gcp_deployments: dict[str, GCPDeployment] = Field(default_factory=dict)
    azure_deployments: dict[str, AzureDeployment] = Field(default_factory=dict)
    ibm_deployments: dict[str, IBMDeployment] = Field(default_factory=dict)
    ibm_api_key: SecretStr = SecretStr("")
    worker_callback_url: str = Field(default_factory=lambda: os.environ.get("RENDER_EXTERNAL_URL", ""))
    worker_country_code: str = Field("", pattern=r"^([A-Z]{2})?$")
    worker_startup_seconds: int = Field(60, ge=1, le=600)
    destination_concurrency: dict[str, int] = Field(default_factory=dict)
    plan_ttl_seconds: int = Field(600, ge=30, le=3600)
    attempt_timeout_seconds: int = Field(1800, ge=60, le=172800)

    @field_validator("database_url", mode="before")
    @classmethod
    def postgres_driver(cls, value):
        for scheme in ("postgres://", "postgresql://"):
            if value.startswith(scheme):
                return "postgresql+psycopg://" + value[len(scheme):]
        return value

    @model_validator(mode="after")
    def production_configuration(self):
        if os.environ.get("RENDER") == "true" and self.environment == "development":
            raise ValueError("Render requires an explicit staging or production environment; local-key development mode must not be exposed")
        if self.workspace_clouds and self.environment != "development" and (len(self.connection_keys.get_secret_value()) < 32 or len(self.api_key) < 32):
            raise ValueError("Hosted workspace connections require separate random encryption and worker secrets")
        if ".neon.tech" in self.database_url:
            from sqlalchemy.engine import make_url
            target = make_url(self.database_url)
            if target.host and target.host.endswith(".neon.tech") and target.query.get("sslmode") != "verify-full":
                raise ValueError("Neon requires sslmode=verify-full with a trusted root certificate (sslrootcert=/etc/ssl/certs/ca-certificates.crt on the Linux image)")
        public = urlsplit(self.public_url)
        if public.scheme not in ("http", "https") or not public.hostname or public.username or public.password or public.query or public.fragment or public.path not in ("", "/"):
            raise ValueError("public_url must be an origin without credentials, query or path")
        if self.auth_mode == "oidc":
            issuer = urlsplit(self.oidc_issuer)
            if issuer.scheme != "https" or not issuer.hostname or issuer.query or issuer.fragment or issuer.username:
                raise ValueError("OIDC issuer must be a trusted HTTPS URL")
            if not self.oidc_client_id or not self.oidc_client_secret.get_secret_value() or len(self.session_secret.get_secret_value()) < 32:
                raise ValueError("OIDC requires client credentials and a random session secret of at least 32 characters")
        if self.environment in ("staging", "production"):
            if self.auth_mode != "oidc" or public.scheme != "https":
                raise ValueError("Deployed environments require OIDC and an HTTPS public origin")
            if not self.database_url.startswith("postgresql"):
                raise ValueError("Deployed environments require PostgreSQL")
            if self.build_id == "development":
                raise ValueError("Deployed environments require a release build ID")
        return self


class BrokerError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, details=None):
        self.code, self.message, self.status, self.details = code, message, status, details or {}
