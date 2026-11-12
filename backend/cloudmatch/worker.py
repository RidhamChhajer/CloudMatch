"""Finite worker: approved programs run inside the cloud job, never on the API."""
import hashlib
import json
import os
import re
from pathlib import Path
import signal
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        return None


def redact_log(text, secrets=()):
    for value in secrets:
        if value and len(value) >= 8:
            text = text.replace(value, "[redacted]")
    return re.sub(r"(?i)(\b(?:password|token|secret|api[_-]?key|authorization|CLOUDMATCH_WORKER_TOKEN|AWS_SECRET_ACCESS_KEY|AWS_ACCESS_KEY_ID|x-amz-signature|x-amz-credential|x-amz-security-token)\b\s*[:=]\s*)(?:Bearer\s+)?[^\s,;]+", r"\1[redacted]", text)


def run_artifact_job(job, exchange, open_url):
    if job.get("protocol") != "artifact-v1":
        raise ValueError("Unsupported worker protocol")
    def storage_url(value):
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Artifact URLs require HTTPS without credentials")
        return value
    with tempfile.TemporaryDirectory(prefix="cloudmatch-") as directory:
        root = Path(directory)
        (root / "inputs").mkdir(); (root / "outputs").mkdir()
        manifest = {"parameters": job["parameters"], "inputs": {}, "outputs": {}}
        for port, item in job["inputs"].items():
            if not port.replace("_", "").replace("-", "").isalnum():
                raise ValueError("Invalid input port")
            expected = item["size_bytes"]
            if not 0 < expected <= 100 * 1024 * 1024:
                raise ValueError("Input exceeds worker bounds")
            path = root / "inputs" / port
            digest, length = hashlib.sha256(), 0
            with open_url(storage_url(item["url"]), timeout=30) as response, path.open("wb") as output:
                while chunk := response.read(256 * 1024):
                    length += len(chunk)
                    if length > expected:
                        raise ValueError("Input is larger than its sealed length")
                    digest.update(chunk); output.write(chunk)
            if length != expected or digest.hexdigest() != item["sha256"]:
                raise ValueError("Input checksum does not match its immutable manifest")
            manifest["inputs"][port] = {"path": str(path), "sha256": item["sha256"], "size_bytes": length}
        for port, contract in job["outputs"].items():
            if not port.replace("_", "").replace("-", "").isalnum():
                raise ValueError("Invalid output port")
            manifest["outputs"][port] = {**contract, "path": str(root / "outputs" / (port + ".out"))}
        path = root / "manifest.json"
        path.write_text(json.dumps(manifest, allow_nan=False), encoding="utf-8")
        environment = {name: value for name, value in os.environ.items() if not name.startswith(("CLOUDMATCH_", "AWS_", "GOOGLE_", "AZURE_", "MSI_", "IDENTITY_"))}
        environment["CLOUDMATCH_JOB_MANIFEST"] = str(path)
        command = job["command"]
        if not isinstance(command, list) or not command or any(not isinstance(argument, str) or not argument for argument in command):
            raise ValueError("Approved command must be an argument list")
        child = subprocess.Popen(command, cwd=root, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=os.name != "nt")
        captured, truncated = bytearray(), False
        def drain():
            nonlocal truncated
            with child.stdout as stream:
                while chunk := stream.read(4096):
                    remaining = 32768 - len(captured)
                    captured.extend(chunk[:remaining])
                    truncated = truncated or len(chunk) > remaining
        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        expired = False
        try:
            result = child.wait(timeout=min(86400, max(1, job["timeout_seconds"])))
        except subprocess.TimeoutExpired:
            expired = True
            if os.name != "nt":
                os.killpg(child.pid, signal.SIGKILL)
            else:
                child.kill()
            result = child.wait()
        if os.name != "nt":
            try:
                os.killpg(child.pid, signal.SIGKILL)  # Reap unjoined program descendants before sealing outputs.
            except ProcessLookupError:
                pass
        reader.join(timeout=2)
        text = redact_log(captured.decode("utf-8", errors="replace"), (os.environ.get("CLOUDMATCH_WORKER_TOKEN", ""),))
        try:
            exchange("/logs", {"text": text[:32768], "truncated": truncated or len(text) > 32768})
        except Exception:
            print(json.dumps({"logs_delivered": False}), flush=True)
        if expired:
            raise RuntimeError("Approved program exceeded its runtime limit")
        if result:
            raise RuntimeError("Approved program exited unsuccessfully")
        for port, item in manifest["outputs"].items():
            path = Path(item["path"])
            if path.is_symlink() or not path.is_file() or path.resolve().parent != (root / "outputs").resolve():
                raise ValueError("Program output is missing or links outside its output directory")
            size = path.stat().st_size
            if not 0 < size <= min(item["maximum_bytes"], 100 * 1024 * 1024):
                raise ValueError("Program output exceeds its approved byte limit")
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                while chunk := stream.read(256 * 1024):
                    digest.update(chunk)
            authorization = exchange("/outputs/" + port, {"size_bytes": size, "sha256": digest.hexdigest()})
            headers = {**authorization["headers"], "Content-Length": str(size)}
            with path.open("rb") as stream:
                request = urllib.request.Request(storage_url(authorization["upload_url"]), data=stream, headers=headers, method="PUT")
                try:
                    with open_url(request, timeout=60):
                        pass
                except urllib.error.HTTPError as error:
                    # A lost successful PUT response can be retried safely:
                    # the API verifies the already-existing version and digest.
                    if error.code != 412:
                        raise
        exchange("/result", {})


def main():
    base = os.environ["CLOUDMATCH_BROKER_URL"].rstrip("/")
    identifier = os.environ["CLOUDMATCH_ATTEMPT_ID"]
    token = os.environ["CLOUDMATCH_WORKER_TOKEN"]
    if not base.startswith("https://"):
        raise ValueError("A reachable HTTPS broker is required")
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    opener = urllib.request.build_opener(NoRedirect())

    def request(path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        error = None
        for delay in (0, 5, 15, 30, 30):
            time.sleep(delay)
            try:
                with opener.open(urllib.request.Request(base + path, data=data, headers=headers), timeout=30) as response:
                    return json.load(response)
            except urllib.error.HTTPError as failure:
                if 400 <= failure.code < 500 and failure.code not in (408, 429):
                    raise RuntimeError("Broker rejected this attempt; no retry") from failure
                error = failure
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as failure:
                error = failure
        raise RuntimeError("Broker request failed after bounded retries") from error

    prefix = "/api/v1/worker/" + identifier
    job = request(prefix + "/input")
    run_artifact_job(job, lambda path, payload: request(prefix + path, payload), opener.open)
    print(json.dumps({"attempt_id": identifier, "result_delivered": True}), flush=True)


if __name__ == "__main__":
    main()
