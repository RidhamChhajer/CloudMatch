import json
from types import SimpleNamespace
import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from cloudmatch.database import CloudConnection, RepositoryBuild
from cloudmatch.service import Coordinator
from cloudmatch.sources import RepositoryInput, BuildReconcile, tick, reconcile
from test_assets import identity_client
from test_workflow_execution import configured


def test_repository_build_review_is_free_approval_is_once_and_digest_is_verified(identity_client,tmp_path,monkeypatch):
    client=identity_client
    configured(client,tmp_path,monkeypatch)
    with client.app.state.sessions() as db:
        db.add(CloudConnection(id="build-account",project_id="a",provider="gcp",region="asia-south1",name="Owned build",configuration={"deployment":{"project":"owned","job":"base"},"build_repository":"asia-south1-docker.pkg.dev/owned/programs","build_service_account":"projects/owned/serviceAccounts/builder@owned.iam.gserviceaccount.com"},encrypted_credentials="unused-in-isolated-transport",revision="r1",enabled=True,state="ready"))
        db.commit()
    payload={"connection_id":"build-account","repository":"https://github.com/company/application","commit":"a"*40}
    response=client.post("/api/v1/builds",json=payload)
    assert response.status_code==201,response.text
    identifier=response.json()["id"]
    assert response.json()["status"]=="review"
    assert client.post(f"/api/v1/builds/{identifier}/approve").json()["status"]=="queued"
    assert client.post(f"/api/v1/builds/{identifier}/approve").json()["status"]=="queued"
    calls=[]; mode={"bad":True}
    operation="projects/123/locations/asia-south1/operations/accepted"
    image="asia-south1-docker.pkg.dev/owned/programs/cloudmatch:"+identifier
    def transport(request):
        calls.append(request)
        if request.method=="POST":
            body=json.loads(request.content)
            assert body["source"]["gitSource"]=={"url":payload["repository"],"revision":payload["commit"]}
            assert body["timeout"]=="300s" and body["images"]==[image]
            return httpx.Response(200,json={"name":operation})
        return httpx.Response(200,json={"done":True,"response":{"name":"projects/123/locations/asia-south1/builds/build-id","projectId":"someone-else" if mode["bad"] else "owned","status":"SUCCESS","tags":["cloudmatch-"+identifier],"source":{"gitSource":{"url":payload["repository"],"revision":payload["commit"]}},"results":{"images":[{"name":image,"digest":"sha256:"+"b"*64}]}}})
    with httpx.Client(transport=httpx.MockTransport(transport)) as http:
        registry=SimpleNamespace(real={"gcp:asia-south1":SimpleNamespace(http=SimpleNamespace(client=http,token=lambda:"scoped-test-token"))})
        with client.app.state.sessions() as db:
            svc=Coordinator(db,client.app.state.settings,client.app.state.signals,registry,"a")
            tick(svc)
            assert db.get(RepositoryBuild,identifier).status=="running"
            tick(svc)
            assert db.get(RepositoryBuild,identifier).status=="running" and db.get(RepositoryBuild,identifier).result_image is None
            mode["bad"]=False
            tick(svc)
            row=db.get(RepositoryBuild,identifier)
            assert row.status=="succeeded" and row.result_image==image.split(":")[0]+"@sha256:"+"b"*64
            row.status="submission_unknown"; row.operation=None; db.commit()
            assert reconcile(svc,identifier,BuildReconcile(operation=operation))["status"]=="running"
    assert len([call for call in calls if call.method=="POST"])==1


def test_repository_boundary_rejects_mutable_refs_local_urls_and_traversal():
    base={"connection_id":"owned","repository":"https://github.com/company/application","commit":"a"*40}
    for extra in ({"repository":"http://127.0.0.1/private"},{"repository":"https://github.com@attacker.example/repo"},{"commit":"main"},{"dockerfile":"../../Dockerfile"},{"dockerfile":"/Dockerfile"}):
        with pytest.raises(ValidationError): RepositoryInput(**{**base,**extra})
