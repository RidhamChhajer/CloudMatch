"""Opt-in real PostgreSQL checks; never use the user's application database."""
import os
import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from cloudmatch.assets import AssetInput
from cloudmatch.core import BrokerError
from cloudmatch.database import Asset, Project
from test_assets import identity_client, setup_store

pytestmark = pytest.mark.skipif(not os.environ.get("CLOUDMATCH_TEST_DATABASE_URL"), reason="Requires the disposable PostgreSQL acceptance database")


def test_concurrent_uploads_cannot_overspend_project_storage(identity_client):
    client = identity_client; setup_store(client)
    settings = client.app.state.settings
    settings.project_storage_bytes = 100
    gate = Barrier(2)
    def upload():
        with client.app.state.sessions() as db:
            gate.wait(timeout=5)
            try:
                client.app.state.asset_store.initiate(db, "a", AssetInput(name="input.json", size_bytes=80, sha256=hashlib.sha256(b"input").hexdigest()))
                return "reserved"
            except BrokerError as error:
                db.rollback()
                return error.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: upload(), range(2)))
    assert sorted(results) == ["reserved", "storage_quota"]
    with client.app.state.sessions() as db:
        assert db.get(Project, "a").storage_reserved_bytes == 80


def test_postgres_schema_matches_models_and_uses_real_foreign_keys(identity_client):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from cloudmatch.database import Base
    client = identity_client
    with client.app.state.sessions() as db:
        differences = compare_metadata(MigrationContext.configure(db.connection()), Base.metadata)
        # Tables retained exclusively as historical AWS data are intentionally
        # absent from the active ORM. Other differences are real migration drift.
        historical = {"allocations", "executions", "job_migrations", "schedules", "workloads"}
        assert not [difference for difference in differences if not (difference[0] == "remove_table" and difference[1].name in historical)
            and not (difference[0] == "remove_index" and difference[1].table.name in historical)], differences


def test_duplicate_approvals_and_competing_coordinators_reserve_once(identity_client, tmp_path, monkeypatch):
    from test_workflow_execution import configured
    from cloudmatch.database import Attempt, Part
    from cloudmatch.service import Coordinator
    from sqlalchemy import select, func
    client = identity_client
    _, workers, identifier, plan, _ = configured(client, tmp_path, monkeypatch)
    gate = Barrier(2)
    def approve():
        with client.app.state.sessions() as db:
            service = Coordinator(db, client.app.state.settings, client.app.state.signals, client.app.state.adapters, "a", assets=client.app.state.asset_store)
            gate.wait(timeout=5)
            return service.approve(identifier, plan["id"], review_acknowledged=True)["approved_plan_id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: approve(), range(2))) == [plan["id"], plan["id"]]
    with client.app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Part)) == 5
        assert db.scalar(select(func.count()).select_from(Attempt)) == 5
        assert db.get(Project, "a").storage_reserved_bytes == 70000
    def tick():
        with client.app.state.sessions() as db:
            Coordinator(db, client.app.state.settings, client.app.state.signals, client.app.state.adapters, assets=client.app.state.asset_store).tick()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: tick(), range(2)))
    assert sum(len(worker.calls) for worker in workers.values()) == 1


def test_installation_capacity_is_reserved_across_different_projects(identity_client, tmp_path, monkeypatch):
    from test_workflow_execution import configured, approve
    from test_identity import login_cookie
    from cloudmatch.database import Membership, Attempt
    from cloudmatch.service import Coordinator
    from sqlalchemy import select, func
    client = identity_client
    client.app.state.settings.maximum_active_attempts = 1
    _, workers, first, plan, _ = configured(client, tmp_path, monkeypatch)
    approve(client, first, plan)
    with client.app.state.sessions() as db:
        db.scalar(select(Membership).where(Membership.subject == "bob")).role = "administrator"
        db.add(Asset(id="dataset-b", project_id="b", name="data.csv", object_key="b/input", size_bytes=10, sha256="b" * 64,
            version_id="v1", status="verified", inspection={"format": "csv", "records": 5}))
        db.commit()
    login_cookie(client, "bob")
    second = client.post("/api/v1/tasks", json={"name": "B processing", "objective": "Process the second project's dataset", "program_id": "approved-program", "asset_ids": ["dataset-b"]})
    assert second.status_code == 201, second.text
    identifier = second.json()["id"]
    comparison = client.post(f"/api/v1/tasks/{identifier}/compare").json()
    approve(client, identifier, next(plan for plan in comparison["task"]["plans"] if plan["snapshot"]["allocatable"]))
    def tick():
        with client.app.state.sessions() as db:
            Coordinator(db, client.app.state.settings, client.app.state.signals, client.app.state.adapters, assets=client.app.state.asset_store).tick()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: tick(), range(2)))
    assert sum(len(worker.calls) for worker in workers.values()) == 1
    with client.app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Attempt).where(Attempt.status == "running")) == 1
