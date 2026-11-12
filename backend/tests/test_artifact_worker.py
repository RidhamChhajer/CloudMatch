import hashlib
import io
import json
import sys
from pathlib import Path
import pytest
from cloudmatch.worker import run_artifact_job


def test_approved_program_consumes_verified_inputs_and_returns_exact_output(tmp_path, monkeypatch):
    program = tmp_path / "program.py"
    program.write_text('''import json, os
from pathlib import Path
assert "CLOUDMATCH_WORKER_TOKEN" not in os.environ
assert "AWS_SECRET_ACCESS_KEY" not in os.environ
print("token=private-value")
job = json.loads(Path(os.environ["CLOUDMATCH_JOB_MANIFEST"]).read_text())
values = json.loads(Path(job["inputs"]["dataset"]["path"]).read_text())
Path(job["outputs"]["result"]["path"]).write_text(json.dumps({"sum": sum(values), "count": len(values)}))
''', encoding="utf-8")
    raw = b'[1, 2, 3, 4]'
    job = {"protocol": "artifact-v1", "command": [sys.executable, str(program)], "parameters": {}, "timeout_seconds": 5,
        "inputs": {"dataset": {"url": "https://objects.example/input", "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}},
        "outputs": {"result": {"format": "json", "maximum_bytes": 1024}}}
    monkeypatch.setenv("CLOUDMATCH_WORKER_TOKEN", "never-inherit")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "never-inherit")
    uploaded, digests, callbacks, logs = [], [], [], []
    def transport(request, **kwargs):
        if isinstance(request, str):
            return io.BytesIO(raw)
        assert request.method == "PUT"
        uploaded.append(request.data.read())
        return io.BytesIO(b"")
    def exchange(path, payload):
        if path == "/logs":
            logs.append(payload)
            return {"saved": True}
        if path == "/result":
            callbacks.append(payload)
            return {"saved": True}
        assert path == "/outputs/result"
        digests.append(payload)
        return {"upload_url": "https://objects.example/output", "headers": {"If-None-Match": "*"}}
    run_artifact_job(job, exchange, transport)
    assert json.loads(uploaded[0]) == {"sum": 10, "count": 4}
    assert digests == [{"size_bytes": len(uploaded[0]), "sha256": hashlib.sha256(uploaded[0]).hexdigest()}]
    assert callbacks == [{}]
    assert "private-value" not in logs[0]["text"] and "token=[redacted]" in logs[0]["text"]
    # Corrupt data is rejected before starting the real program or callback.
    job["inputs"]["dataset"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="checksum"):
        run_artifact_job(job, exchange, transport)
    assert len(uploaded) == 1 and len(callbacks) == 1


def test_worker_cold_start_html_is_retried_without_reexecuting_the_program(monkeypatch):
    from cloudmatch import worker
    monkeypatch.setenv("CLOUDMATCH_BROKER_URL", "https://broker.example")
    monkeypatch.setenv("CLOUDMATCH_ATTEMPT_ID", "attempt")
    monkeypatch.setenv("CLOUDMATCH_WORKER_TOKEN", "scoped-token")
    calls, sleeps, executions = [], [], []
    class Opener:
        def open(self, request, **kwargs):
            calls.append(request)
            if len(calls) < 3: return io.BytesIO(b"<html>Service is waking up</html>")
            return io.BytesIO(b'{"protocol":"artifact-v1"}')
    monkeypatch.setattr(worker.urllib.request, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(worker.time, "sleep", sleeps.append)
    monkeypatch.setattr(worker, "run_artifact_job", lambda job, exchange, open_url: executions.append(job))
    worker.main()
    assert sleeps == [0, 5, 15] and len(executions) == 1
