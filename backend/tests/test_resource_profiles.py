"""Public quotes must describe feasible service profiles, not arbitrary unit-price multiplication."""
from datetime import datetime, timezone
import pytest
from cloudmatch.cloud_jobs import resource_profile
from cloudmatch.schemas import WorkloadInput
from test_identity import identity_client, login_cookie
from test_native_jobs import IMAGE


def test_exact_service_limits_and_ibm_decimal_rounding():
    for provider, cpu, ram in [("aws", .3, 3.7), ("aws", 32, 256), ("azure", .3, 3.7), ("azure", 32, 256), ("gcp", 3, 4), ("gcp", 8, 33)]:
        with pytest.raises(ValueError): resource_profile(provider, cpu, ram)
    for provider, cpu, ram in [("aws", .5, 4), ("aws", 32, 244), ("azure", 4, 8), ("gcp", 6, 24)]:
        assert resource_profile(provider, cpu, ram) == {"cpu_cores": cpu, "memory_gb": ram}
    assert resource_profile("ibm", 1, 2)["memory_gb"] == pytest.approx(4e9 / 2**30)


def test_invalid_shapes_are_explained_and_never_quoted(identity_client):
    browser=identity_client;login_cookie(browser)
    signals=browser.app.state.signals
    signals.cache={row["id"]: {"price": {"rates": {"cpu_hour": .04, "memory_gb_hour": .005}, "source_url": "https://example.com/isolated-fixture", "observed_at": datetime.now(timezone.utc).isoformat()}} for row in signals.catalog}
    for cpu,ram in [(.3,3.7),(32,256)]:
        request=WorkloadInput(name="Unsupported",container_image=IMAGE,cpu_cores=cpu,memory_gb=ram)
        candidates=signals.candidates(request)
        assert len(candidates)==len(signals.catalog)
        assert all(row["cost"] is None and row["rejection_reason"] for row in candidates)
        task=browser.post("/api/v1/tasks",json={"name":"Profile rejection","objective":"Compare finite processing resources","container":{"image":IMAGE,"command":["python","main.py"],"resources":{"cpu_cores":cpu,"memory_gb":ram}}}).json()
        response=browser.post(f"/api/v1/tasks/{task['id']}/compare")
        assert response.status_code==200,response.text
        assert not response.json()["task"]["plans"]
        assert {r["candidate_id"] for r in response.json()["rejected"]}=={r["id"] for r in signals.catalog}
        assert all("Unsupported" in r["reason"] or "IBM" in r["reason"] for r in response.json()["rejected"])

    task=browser.post("/api/v1/tasks",json={"name":"GPU unavailable","objective":"Compare two independent rendering parts","container":{"image":IMAGE,"command":["python","main.py","{item}"],"independent_items":["a","b"],"independence_confirmed":True,"resources":{"gpu_count":1}}}).json()
    result=browser.post(f"/api/v1/tasks/{task['id']}/compare").json()
    assert not result["task"]["plans"]
    assert "GPU executor" in result["message"] and "refresh" not in result["message"].lower()
    assert len(result["exclusion_summary"])==len(signals.catalog)
    assert all(group["affected_parts"]==2 and len(group["node_ids"])==2 for group in result["exclusion_summary"])

    # Simulate a previously persisted contract that predates stricter validation.
    from cloudmatch.database import Task
    with browser.app.state.sessions() as db:
        saved=db.get(Task,task["id"])
        saved.specification={**saved.specification,"container":{**saved.specification["container"],"estimated_seconds":901}}
        db.commit()
    rejected=browser.post(f"/api/v1/tasks/{task['id']}/compare")
    assert rejected.status_code==422 and rejected.json()["error"]["code"]=="invalid_saved_contract"
    assert browser.get(f"/api/v1/tasks/{task['id']}").status_code==200
