from pathlib import Path
import os
from uuid import uuid4
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from cloudmatch.core import Settings
from cloudmatch.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    test_server = os.environ.get("CLOUDMATCH_TEST_DATABASE_URL")
    schema, control = None, None
    if test_server:
        target = make_url(test_server)
        if not target.drivername.startswith("postgresql") or not (target.database or "").endswith("_test"):
            raise ValueError("PostgreSQL test target must be an explicitly separate *_test database")
        schema = "test_" + uuid4().hex
        control = create_engine(target)
        with control.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        url = target.update_query_dict({"options": "-csearch_path=" + schema}).render_as_string(hide_password=False)
    monkeypatch.setenv("CLOUDMATCH_DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    app = create_app(Settings(database_url=url, api_key="test-workspace-" + "x" * 32, workspace_clouds=False, self_service_signup=False, connection_keys="", aws_deployments={}, gcp_deployments={}, azure_deployments={}, ibm_deployments={}, worker_callback_url="https://broker.example", worker_country_code="IN"), monitor=False)
    try:
        with TestClient(app, headers={"X-API-Key": app.state.settings.api_key}) as client:
            yield client
    finally:
        if control:
            with control.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            control.dispose()
