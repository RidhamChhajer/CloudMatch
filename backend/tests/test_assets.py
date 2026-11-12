import base64
import hashlib
import io
import json
import zipfile
from urllib.parse import parse_qs, urlsplit
import pytest
from botocore.response import StreamingBody
from botocore.stub import Stubber
from botocore.config import Config
from cloudmatch.assets import AssetInput, inspect_bytes
from cloudmatch.database import Asset, Project
from test_identity import identity_client, login_cookie


def setup_store(client):
    import boto3
    login_cookie(client)
    client.app.state.settings.artifact_bucket = "private-test-assets"
    sdk = boto3.client("s3", region_name="ap-south-1", aws_access_key_id="testing", aws_secret_access_key="testing", config=Config(signature_version="s3v4"))
    client.app.state.asset_store.client = sdk
    return sdk


def initiate(client, raw, name="input.json"):
    response = client.post("/api/v1/assets", json={"name": name, "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
    assert response.status_code == 201, response.text
    return response.json()


def responses(stub, identifier, raw, version="version-1"):
    checksum = base64.b64encode(hashlib.sha256(raw).digest()).decode()
    key = "projects/a/assets/" + identifier
    stub.add_response("head_object", {"ContentLength": len(raw), "ChecksumSHA256": checksum, "VersionId": version, "ServerSideEncryption": "AES256"},
        {"Bucket": "private-test-assets", "Key": key, "ChecksumMode": "ENABLED"})
    stub.add_response("get_object", {"Body": StreamingBody(io.BytesIO(raw), len(raw))}, {"Bucket": "private-test-assets", "Key": key, "VersionId": version})


def test_asset_integrity_scope_encryption_versioning_and_quarantine(identity_client):
    client = identity_client; sdk = setup_store(client)
    raw = b'{"dataset":"ready"}'
    upload = initiate(client, raw)
    signed = parse_qs(urlsplit(upload["upload_url"]).query)
    bound = signed["X-Amz-SignedHeaders"][0].split(";")
    assert {"content-length", "if-none-match", "x-amz-checksum-sha256", "x-amz-server-side-encryption"}.issubset(bound)
    assert upload["headers"]["If-None-Match"] == "*"
    assert upload["headers"]["x-amz-server-side-encryption"] == "AES256"
    assert client.get(f"/api/v1/assets/{upload['id']}/download").status_code == 409
    assert client.get(f"/api/v1/assets/{upload['id']}", headers={"X-Project-ID": "b"}).status_code == 403
    with Stubber(sdk) as stub:
        responses(stub, upload["id"], raw)
        finalized = client.post(f"/api/v1/assets/{upload['id']}/finalize")
        assert finalized.status_code == 200 and finalized.json()["status"] == "verified"
        stub.assert_no_pending_responses()
    link = client.get(f"/api/v1/assets/{upload['id']}/download").json()["url"]
    assert parse_qs(urlsplit(link).query)["versionId"] == ["version-1"]
    assert client.post(f"/api/v1/assets/{upload['id']}/finalize").json()["status"] == "verified"
    with client.app.state.sessions() as db:
        assert db.get(Project, "a").storage_reserved_bytes == len(raw)
    client.app.state.settings.project_storage_bytes = len(raw)
    assert client.post("/api/v1/assets", json={"name": "next.json", "size_bytes": 1, "sha256": "0" * 64}).status_code == 409


def test_bad_content_rejected_and_zip_never_inspected_on_privileged_api(identity_client):
    client = identity_client; sdk = setup_store(client)
    bad = b'not-json'
    upload = initiate(client, bad)
    with Stubber(sdk) as stub:
        responses(stub, upload["id"], bad)
        assert client.post(f"/api/v1/assets/{upload['id']}/finalize").json()["status"] == "rejected"
    assert client.get(f"/api/v1/assets/{upload['id']}/download").status_code == 409
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("code.py", "raise RuntimeError('never execute')")
    raw = buffer.getvalue(); upload = initiate(client, raw, "workflow.zip")
    with Stubber(sdk) as stub:
        responses(stub, upload["id"], raw)
        result = client.post(f"/api/v1/assets/{upload['id']}/finalize").json()
        assert result["status"] == "quarantined"
        assert result["inspection"]["state"] == "awaiting_isolated_inspection"
    assert client.get(f"/api/v1/assets/{upload['id']}/download").status_code == 409


def test_no_bucket_never_generates_fake_storage_or_accepts_unsafe_names(identity_client):
    client = identity_client; login_cookie(client)
    result = client.post("/api/v1/assets", json={"name": "data.json", "size_bytes": 5, "sha256": "0" * 64})
    assert result.status_code == 409
    for name in ("../data.json", "C:data.json", "data.exe", "data.json\r\nHeader:bad"):
        with pytest.raises(ValueError):
            AssetInput(name=name, size_bytes=1, sha256="0" * 64)


def test_deletion_releases_quota_once_and_fences_inflight_inspection(identity_client):
    client = identity_client; sdk = setup_store(client)
    raw = b'{"records": [1, 2]}'
    upload = initiate(client, raw); identifier = upload["id"]
    path = f"/api/v1/assets/{identifier}"
    # A still-valid upload URL must not be able to recreate a deleted object.
    assert client.delete(path).status_code == 409
    with client.app.state.sessions() as db:
        db.get(Asset, identifier).created_at = "2020-01-01T00:00:00+00:00"
        db.commit()
    def delete_during_inspection(**kwargs):
        assert client.delete(path).status_code == 200
    sdk.meta.events.register("after-call.s3.GetObject", delete_during_inspection)
    with Stubber(sdk) as stub:
        responses(stub, identifier, raw)
        stub.add_response("delete_object", {}, {"Bucket": "private-test-assets", "Key": "projects/a/assets/" + identifier, "VersionId": "version-1"})
        assert client.post(path + "/finalize").json()["status"] == "deleted"
        stub.assert_no_pending_responses()
    sdk.meta.events.unregister("after-call.s3.GetObject", delete_during_inspection)
    assert client.delete(path).json() == {"deleted": True}
    assert client.post(path + "/finalize").status_code == 409
    with client.app.state.sessions() as db:
        assert db.get(Project, "a").storage_reserved_bytes == 0


def test_ambiguous_json_and_unversioned_uploads_are_not_accepted(identity_client):
    for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}'):
        with pytest.raises(ValueError):
            inspect_bytes("input.json", raw)
    client = identity_client; sdk = setup_store(client)
    raw = b'{"valid":true}'; upload = initiate(client, raw)
    with Stubber(sdk) as stub:
        stub.add_response("head_object", {"ContentLength": len(raw), "ServerSideEncryption": "AES256"},
            {"Bucket": "private-test-assets", "Key": "projects/a/assets/" + upload["id"], "ChecksumMode": "ENABLED"})
        assert client.post(f"/api/v1/assets/{upload['id']}/finalize").status_code == 409
        stub.assert_no_pending_responses()
    assert client.get(f"/api/v1/assets/{upload['id']}/download").status_code == 409


def test_residency_is_checked_before_upload_authorization_and_storage_origin_is_pinned(identity_client):
    client = identity_client; setup_store(client)
    payload = {"name": "private.json", "size_bytes": 2, "sha256": hashlib.sha256(b"{}").hexdigest(), "allowed_countries": ["US"]}
    response = client.post("/api/v1/assets", json=payload)
    assert response.status_code == 422 and response.json()["error"]["code"] == "asset_residency"
    with client.app.state.sessions() as db:
        assert db.get(Project, "a").storage_reserved_bytes == 0
    payload["allowed_countries"] = ["IN"]
    upload = client.post("/api/v1/assets", json=payload)
    assert upload.status_code == 201
    identifier = upload.json()["id"]
    with client.app.state.sessions() as db:
        asset = db.get(Asset, identifier)
        assert asset.country_code == "IN" and asset.bucket == "private-test-assets"
    client.app.state.settings.artifact_bucket = "different-storage"
    assert client.post(f"/api/v1/assets/{identifier}/finalize").json()["error"]["code"] == "storage_changed"
