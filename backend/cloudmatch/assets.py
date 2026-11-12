"""Scoped private uploads. A successful upload is quarantined until inspected."""
import base64
import csv
import hashlib
import io
import json
import re
import threading
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update
from .core import BrokerError
from .database import Asset, Project, Task, TaskAsset, NodeOutput, Part, uid, now
from .signals import age_seconds, read_yaml


class AssetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    size_bytes: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    allowed_countries: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("allowed_countries")
    @classmethod
    def countries(cls, value):
        if any(not re.fullmatch(r"[A-Z]{2}", code) for code in value):
            raise ValueError("Use uppercase two-letter country codes")
        return value

    @field_validator("name")
    @classmethod
    def safe_name(cls, value):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]*\.(csv|json|zip)", value) or ".." in value:
            raise ValueError("Use a simple CSV, JSON or ZIP filename without directory paths")
        return value


def inspect_bytes(name, raw):
    if name.endswith(".jsonl"):
        rows = 0
        for line in io.BytesIO(raw):
            if line.strip():
                inspect_bytes("record.json", line)
                rows += 1
                if rows > 50000:
                    raise ValueError("JSONL inspection supports at most 50,000 records")
        if not rows:
            raise ValueError("JSONL has no records")
        return {"format": "jsonl", "records": rows}
    if name.endswith(".csv"):
        csv.field_size_limit(4096)
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        headers = next(reader)
        if not headers or len(headers) > 128 or len(set(headers)) != len(headers) or any(not h.strip() or len(h) > 128 for h in headers):
            raise ValueError("CSV needs unique bounded column headers")
        rows = 0
        for row in reader:
            if not row:
                continue
            if len(row) != len(headers):
                raise ValueError("CSV records have inconsistent column counts")
            rows += 1
            if rows > 50000:
                raise ValueError("CSV inspection supports at most 50,000 records")
        if not rows:
            raise ValueError("CSV has no data records")
        return {"format": "csv", "columns": headers, "records": rows}
    if name.endswith(".json"):
        def pairs(items):
            result = {}
            for key, value in items:
                if key in result:
                    raise ValueError("Duplicate JSON object key")
                result[key] = value
            return result
        def constant(value):
            raise ValueError("Nonfinite JSON number")
        value = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
        if not isinstance(value, (dict, list)):
            raise ValueError("JSON asset must contain an object or list")
        return {"format": "json", "container": "object" if isinstance(value, dict) else "list", "entries": len(value)}
    raise ValueError("Unsupported inspection format")


class AssetStore:
    def __init__(self, settings):
        self.settings, self.client, self.lock = settings, None, threading.Lock()

    def s3(self):
        if not self.settings.artifact_bucket:
            raise BrokerError("storage_unconfigured", "Private versioned artifact storage is not configured. No upload or storage charge has been started.", 409)
        with self.lock:
            if self.client is None:
                import boto3
                from botocore.config import Config
                self.client = boto3.client("s3", region_name=self.settings.artifact_region,
                    config=Config(signature_version="s3v4", connect_timeout=5, read_timeout=15, retries={"total_max_attempts": 2, "mode": "standard"}))
        return self.client

    def close(self):
        if self.client:
            self.client.close()

    def country(self):
        catalog = self.settings.config_dir / "provider_catalog.yaml"
        return next((entry["country_code"] for entry in read_yaml(catalog) if entry["provider"] == "aws" and entry["region"] == self.settings.artifact_region), None) if catalog.exists() else None

    def check_countries(self, countries):
        if countries and (self.settings.worker_country_code not in countries or self.country() not in countries):
            raise BrokerError("asset_residency", "Configured broker and artifact-storage countries must satisfy the task policy before uploading or executing", 422)

    def storage_origin(self, row):
        if (row.bucket is not None and row.bucket != self.settings.artifact_bucket) or (row.region is not None and row.region != self.settings.artifact_region):
            raise BrokerError("storage_changed", "This asset belongs to a different storage configuration. An operator must restore or migrate its origin explicitly.", 409)

    def owned(self, db, project_id, identifier):
        row = db.get(Asset, identifier)
        if not row or row.project_id != project_id:
            raise BrokerError("not_found", "Asset not found", 404)
        return row

    def initiate(self, db, project_id, data):
        if not getattr(self, "uploads_enabled", True):
            raise BrokerError("storage_disconnected", "Reconnect workspace storage before uploading new inputs", 409)
        self.check_countries(data.allowed_countries)
        self.s3()
        if data.size_bytes > self.settings.artifact_limit_bytes:
            raise BrokerError("too_large", "Asset exceeds the configured upload limit", 413)
        project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
        if not project:
            raise BrokerError("not_found", "Project not found", 404)
        if project.storage_reserved_bytes + data.size_bytes > self.settings.project_storage_bytes:
            raise BrokerError("storage_quota", "Project storage quota is exhausted. Remove unused assets before uploading.", 409)
        identifier = uid()
        row = Asset(id=identifier, project_id=project_id, name=data.name, object_key=f"projects/{project_id}/assets/{identifier}", size_bytes=data.size_bytes, reserved_bytes=data.size_bytes, sha256=data.sha256,
            bucket=self.settings.artifact_bucket, region=self.settings.artifact_region, country_code=self.country())
        authorization = self.upload_authorization(row)
        project.storage_reserved_bytes += data.size_bytes
        db.add(row); db.commit()
        return authorization

    def upload_authorization(self, row):
        self.storage_origin(row)
        client = self.s3()
        checksum = base64.b64encode(bytes.fromhex(row.sha256)).decode()
        url = client.generate_presigned_url("put_object", Params={"Bucket": self.settings.artifact_bucket, "Key": row.object_key,
            "ContentType": "application/octet-stream", "ContentLength": row.size_bytes, "ChecksumSHA256": checksum, "IfNoneMatch": "*", "ServerSideEncryption": "AES256"}, ExpiresIn=300, HttpMethod="PUT")
        return {"id": row.id, "upload_url": url, "expires_in": 300, "headers": {"Content-Type": "application/octet-stream", "x-amz-checksum-sha256": checksum, "If-None-Match": "*", "x-amz-server-side-encryption": "AES256"},
            "notice": "Storage, requests and transfer may incur charges even before compute allocation. Uploaded content remains quarantined until inspection."}

    def finalize(self, db, project_id, identifier):
        # Serialize pinning with deletion. The second conditional update below
        # also fences deletion that happens while the pinned bytes are inspected.
        row = db.scalar(select(Asset).where(Asset.id == identifier, Asset.project_id == project_id).with_for_update().execution_options(populate_existing=True))
        if not row:
            raise BrokerError("not_found", "Asset not found", 404)
        self.storage_origin(row)
        if row.status in ("verified", "rejected"):
            return {"id": row.id, "status": row.status, "inspection": row.inspection}
        if row.status == "deleted":
            raise BrokerError("asset_deleted", "This asset has been deleted", 409)
        if row.status == "awaiting_output":
            raise BrokerError("output_pending", "The assigned worker has not sealed this output yet", 409)
        client = self.s3()
        params = {"Bucket": self.settings.artifact_bucket, "Key": row.object_key, "ChecksumMode": "ENABLED"}
        if row.version_id:
            params["VersionId"] = row.version_id
        head = client.head_object(**params)
        if not head.get("VersionId") or head["VersionId"] == "null":
            raise BrokerError("versioning_required", "Enable private bucket versioning before accepting immutable assets", 409)
        row.version_id = head["VersionId"]
        row.status = "quarantined"
        db.commit()
        try:
            if head["ContentLength"] != row.size_bytes or head.get("ChecksumSHA256") != base64.b64encode(bytes.fromhex(row.sha256)).decode() or head.get("ServerSideEncryption") not in ("AES256", "aws:kms"):
                raise ValueError("Stored size, checksum or encryption does not match the upload contract")
            result = client.get_object(Bucket=self.settings.artifact_bucket, Key=row.object_key, VersionId=row.version_id)
            with result["Body"] as body:
                raw = body.read(row.size_bytes + 1)
            if len(raw) != row.size_bytes or hashlib.sha256(raw).hexdigest() != row.sha256:
                raise ValueError("Asset bytes do not match their expected digest")
            if row.name.endswith(".zip"):
                inspection = {"format": "zip", "state": "awaiting_isolated_inspection", "executable_trust": "untrusted"}
                status = "quarantined"
            elif row.name.endswith(".bin"):
                inspection, status = {"format": "binary", "executable_trust": "untrusted"}, "verified"
            else:
                inspection = inspect_bytes(row.name, raw)
                status = "verified"
        except (ValueError, UnicodeError, csv.Error, StopIteration, RecursionError):
            status, inspection = "rejected", {"error": "File content failed bounded format/security validation. It was not executed."}
        db.execute(update(Asset).where(Asset.id == row.id, Asset.status == "quarantined", Asset.version_id == row.version_id).values(status=status, inspection=inspection))
        db.commit()
        db.refresh(row)
        return {"id": row.id, "status": row.status, "inspection": row.inspection}

    def remove(self, db, project_id, identifier):
        row = db.scalar(select(Asset).where(Asset.id == identifier, Asset.project_id == project_id).with_for_update())
        if not row:
            raise BrokerError("not_found", "Asset not found", 404)
        self.storage_origin(row)
        if row.status == "deleted":
            return {"deleted": True}
        active_reference = db.scalar(select(TaskAsset.task_id).join(Task, Task.id == TaskAsset.task_id).where(TaskAsset.asset_id == identifier, Task.status.not_in(("succeeded", "failed", "cancelled"))).limit(1))
        if active_reference:
            raise BrokerError("asset_in_use", "Cancel or complete tasks using this asset before deleting it", 409)
        output_reference = db.scalar(select(NodeOutput.part_id).join(Part, Part.id == NodeOutput.part_id).join(Task, Task.id == Part.task_id).where(NodeOutput.asset_id == identifier, Task.status.not_in(("succeeded", "failed", "cancelled"))).limit(1))
        if output_reference:
            raise BrokerError("asset_in_use", "This output belongs to an active workflow", 409)
        if age_seconds(row.created_at) <= 300:
            raise BrokerError("upload_active", "Upload authorization is still active. Retry deletion after its five-minute window closes.", 409)
        client = self.s3()
        if not row.version_id:
            try:
                head = client.head_object(Bucket=self.settings.artifact_bucket, Key=row.object_key)
                version = head.get("VersionId")
                if not version or version == "null":
                    raise BrokerError("versioning_required", "Operator must reconcile an unversioned upload before quota can be released", 409)
                row.version_id = version
            except client.exceptions.ClientError as error:
                if error.response.get("Error", {}).get("Code") not in ("404", "NoSuchKey"):
                    raise
        if row.version_id:
            client.delete_object(Bucket=self.settings.artifact_bucket, Key=row.object_key, VersionId=row.version_id)
        project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
        project.storage_reserved_bytes = max(0, project.storage_reserved_bytes - (row.reserved_bytes or row.size_bytes))
        row.status = "deleted"
        db.commit()
        return {"deleted": True}

    def download(self, db, project_id, identifier):
        row = self.owned(db, project_id, identifier)
        self.storage_origin(row)
        if row.status != "verified" or not row.version_id:
            raise BrokerError("asset_quarantined", "Only inspected, version-pinned assets can be downloaded", 409)
        return {"url": self.s3().generate_presigned_url("get_object", Params={"Bucket": self.settings.artifact_bucket, "Key": row.object_key, "VersionId": row.version_id,
            "ResponseContentType": "application/octet-stream", "ResponseContentDisposition": 'attachment; filename="' + row.name + '"'}, ExpiresIn=60)}
