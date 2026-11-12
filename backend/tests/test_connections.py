import json
from types import SimpleNamespace
from cryptography.fernet import Fernet
from sqlalchemy import select
from cloudmatch.connections import ConnectionInput, save, summary, decrypt, workspace_runtime
from cloudmatch.database import CloudConnection, Membership
from test_identity import identity_client, login_cookie


def payload(key="owned-key"):
    return {"name": "My account", "provider": "aws", "region": "ap-south-1", "deployment": {"cluster": "owned", "task_definition": "owned", "container_name": "worker", "subnets": ["subnet-owned"], "security_groups": ["sg-owned"]}, "credentials": {"access_key_id": key, "secret_access_key": "private-credential-value"}}


def test_workspace_secrets_are_encrypted_scoped_and_never_returned(identity_client, monkeypatch):
    client = identity_client
    settings = client.app.state.settings
    settings.workspace_clouds = True
    settings.connection_keys = __import__("pydantic").SecretStr(Fernet.generate_key().decode())
    login_cookie(client)
    assert client.post("/api/v1/accounts", json=payload()).status_code == 403
    with client.app.state.sessions() as db:
        db.scalar(select(Membership).where(Membership.subject == "alice")).role = "administrator"
        db.commit()
    saved = client.post("/api/v1/accounts", json=payload())
    assert saved.status_code == 201, saved.text
    identifier = saved.json()["id"]
    assert "private-credential-value" not in saved.text and "encrypted_credentials" not in saved.text
    with client.app.state.sessions() as db:
        row = db.get(CloudConnection, identifier)
        assert "private-credential-value" not in row.encrypted_credentials
        assert decrypt(settings, row)["access_key_id"] == "owned-key"
    from cloudmatch.database import RepositoryBuild
    with client.app.state.sessions() as db:
        db.add(RepositoryBuild(project_id="a", connection_id=identifier, connection_revision=saved.json()["revision"], specification={}, status="submission_unknown"))
        db.commit()
    renewed = client.post("/api/v1/accounts", json=payload("renewed-owned-key"))
    assert renewed.status_code == 201 and renewed.json()["revision"] == saved.json()["revision"]
    changed = payload(); changed["deployment"]["cluster"] = "different-resource"
    assert client.post("/api/v1/accounts", json=changed).status_code == 409
    # No host SDK credentials are used even when the installation has deployments.
    captured = []
    import boto3
    class Session:
        def __init__(self, **kwargs): captured.append(kwargs)
        def client(self, *args, **kwargs): return SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(boto3, "Session", Session)
    monkeypatch.setattr("cloudmatch.connections.AWSAdapter", lambda *args: SimpleNamespace())
    with client.app.state.sessions() as db:
        with workspace_runtime(db, settings, "a") as (_, registry, __):
            assert registry.real["aws:ap-south-1"].connection_id == identifier
        with workspace_runtime(db, settings, "b") as (_, registry, __):
            assert registry.real == {}
    assert len(captured) == 1 and captured[0]["aws_access_key_id"] == "renewed-owned-key"
    login_cookie(client, "bob")
    assert client.get("/api/v1/accounts").json() == []
    assert client.post(f"/api/v1/accounts/{identifier}/disconnect").status_code == 403
    with client.app.state.sessions() as db:
        db.scalar(select(Membership).where(Membership.subject == "bob")).role = "administrator"
        db.commit()
    assert client.post(f"/api/v1/accounts/{identifier}/disconnect").status_code == 404


def test_credential_payload_rejects_token_endpoint_injection_and_unknown_fields():
    import pytest
    from pydantic import ValidationError
    value={"name":"GCP", "provider":"gcp", "region":"asia-south1", "deployment":{"project":"owned", "job":"worker"}, "credentials":{"service_account_json":json.dumps({"type":"service_account", "project_id":"owned", "token_uri":"http://127.0.0.1/private"})}}
    with pytest.raises(ValidationError): ConnectionInput(**value)
    value=payload(); value["deployment"]["endpoint_url"]="https://attacker.example"
    with pytest.raises(ValidationError): ConnectionInput(**value)


def test_encrypted_credential_payload_fits_database_bound():
    import pytest
    from pydantic import ValidationError
    value=payload(); value["credentials"]={"access_key_id":"a"*16000,"secret_access_key":"b"*16000}
    with pytest.raises(ValidationError,match="combined credential"):
        ConnectionInput(**value)
