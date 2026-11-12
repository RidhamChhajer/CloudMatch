from datetime import datetime, timezone
from uuid import uuid4
import time
from sqlalchemy import JSON, String, Float, Integer, Boolean, ForeignKey, UniqueConstraint, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class SignalCache(Base):
    __tablename__ = "signal_cache"
    candidate_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    snapshot: Mapped[dict] = mapped_column(JSON)


class ServiceHeartbeat(Base):
    __tablename__ = "service_heartbeats"
    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    observed_at: Mapped[float] = mapped_column(Float)
    build_id: Mapped[str] = mapped_column(String(100))
    last_error: Mapped[str | None] = mapped_column(String(100), nullable=True)


def coordinator_health(db):
    heartbeat = db.get(ServiceHeartbeat, "coordinator")
    age = max(0, time.time() - heartbeat.observed_at) if heartbeat else None
    return {"healthy": age is not None and age < 120 and heartbeat.last_error is None, "age_seconds": age,
        "build_id": heartbeat.build_id if heartbeat else None, "last_error": heartbeat.last_error if heartbeat else None}


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(120))
    storage_reserved_bytes: Mapped[int] = mapped_column(Integer, default=0)


class Asset(Base):
    __tablename__ = "assets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    object_key: Mapped[str] = mapped_column(String(255), unique=True)
    bucket: Mapped[str | None] = mapped_column(String(255), nullable=True)
    region: Mapped[str | None] = mapped_column(String(100), nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    reserved_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24), default="awaiting_upload")
    version_id: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    inspection: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class CloudConnection(Base):
    __tablename__ = "cloud_connections"
    __table_args__ = (UniqueConstraint("project_id", "provider", "region"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    provider: Mapped[str] = mapped_column(String(10))
    region: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(120))
    configuration: Mapped[dict] = mapped_column(JSON)
    encrypted_credentials: Mapped[str] = mapped_column(String(32768), deferred=True)
    revision: Mapped[str] = mapped_column(String(36), default=uid)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    state: Mapped[str] = mapped_column(String(32), default="check_required")
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class RepositoryBuild(Base):
    __tablename__ = "repository_builds"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    connection_id: Mapped[str] = mapped_column(ForeignKey("cloud_connections.id"))
    connection_revision: Mapped[str] = mapped_column(String(36))
    specification: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(32), default="review")
    operation: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    result_image: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    started_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("issuer", "subject", "project_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    issuer: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(255))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))


class LoginSession(Base):
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    issuer: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(255))
    expires_at: Mapped[int] = mapped_column(Integer, index=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    issuer: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(255))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    specification: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    options: Mapped[dict] = mapped_column(JSON)
    headers: Mapped[list] = mapped_column(JSON)
    row_count: Mapped[int] = mapped_column(Integer)
    input_bytes: Mapped[int] = mapped_column(Integer)
    input_sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="draft")
    approved_plan_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class TaskAsset(Base):
    __tablename__ = "task_assets"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), primary_key=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"), primary_key=True, index=True)


class Part(Base):
    __tablename__ = "parts"
    __table_args__ = (UniqueConstraint("task_id", "position"), UniqueConstraint("task_id", "node_key"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    node_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    specification: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    records: Mapped[list] = mapped_column(JSON)
    row_count: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default="pending")
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Attempt(Base):
    __tablename__ = "attempts"
    __table_args__ = (UniqueConstraint("part_id", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    part_id: Mapped[str] = mapped_column(ForeignKey("parts.id"), index=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("plans.id"))
    number: Mapped[int] = mapped_column(Integer, default=1)
    candidate_id: Mapped[str] = mapped_column(String(100))
    native: Mapped[bool] = mapped_column(Boolean, default=False)
    provider_job_id: Mapped[str | None] = mapped_column(String(1024), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    claim_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_expires_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    log_text: Mapped[str | None] = mapped_column(String(32768), nullable=True, deferred=True)
    logs_available: Mapped[bool] = mapped_column(Boolean, default=False)
    logs_truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    started_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class NodeOutput(Base):
    __tablename__ = "node_outputs"
    part_id: Mapped[str] = mapped_column(ForeignKey("parts.id"), primary_key=True)
    port: Mapped[str] = mapped_column(String(64), primary_key=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"), unique=True)


def connect(url):
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 20} if url.startswith("sqlite") else {"prepare_threshold": None}, pool_pre_ping=True, **({"pool_size": 2, "max_overflow": 0, "pool_timeout": 10, "pool_recycle": 300} if url.startswith("postgresql") else {}))
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def configure_sqlite(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
    return engine, sessionmaker(engine, expire_on_commit=False)


def serialize(row):
    # Evidence has its own bounded, authenticated endpoint; keep it out of history responses.
    return {column.name: getattr(row, column.name) for column in row.__table__.columns if column.name not in ("records", "result", "log_text", "encrypted_credentials")}
