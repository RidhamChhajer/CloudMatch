import time
from urllib.parse import urlsplit, parse_qs
import httpx
import pytest
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import RSAKey
from pydantic import SecretStr, ValidationError
from sqlalchemy import select
from cloudmatch.core import Settings
from cloudmatch.database import Project, Membership, LoginSession, Task, Plan, Part, Attempt, AuditEvent
from cloudmatch.identity import hashed, cookie_name
from cloudmatch.main import create_app


@pytest.fixture
def identity_client(client):
    settings = client.app.state.settings.model_copy(update={"auth_mode": "oidc", "public_url": "https://workspace.example", "oidc_issuer": "https://identity.example",
        "oidc_client_id": "client", "oidc_client_secret": SecretStr("provider-secret"), "session_secret": SecretStr("s" * 48)})
    app = create_app(settings, monitor=False)
    with app.state.sessions() as db:
        db.add_all([Project(id="a", name="Project A"), Project(id="b", name="Project B")])
        db.flush()
        db.add_all([Membership(issuer=settings.oidc_issuer, subject="alice", project_id="a", role="submitter"),
            Membership(issuer=settings.oidc_issuer, subject="viewer", project_id="a", role="viewer"),
            Membership(issuer=settings.oidc_issuer, subject="bob", project_id="b", role="approver")])
        db.commit()
    with TestClient(app, base_url=settings.public_url) as browser:
        yield browser


def login_cookie(client, subject="alice"):
    token = "session-for-" + subject
    with client.app.state.sessions() as db:
        db.add(LoginSession(token_hash=hashed(token), issuer="https://identity.example", subject=subject, expires_at=int(time.time()) + 300))
        db.commit()
    client.cookies.set(cookie_name(client.app.state.settings), token)
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    client.headers.update({"Origin": "https://workspace.example", "X-CSRF-Token": me.json()["csrf_token"]})


def test_waiting_for_identity_database_does_not_block_other_requests(identity_client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from cloudmatch import main
    login_cookie(identity_client)
    entered, released = Event(), Event()
    original = main.authorize

    def waiting_authorization(*args):
        entered.set()
        if not released.wait(3):
            raise RuntimeError("Identity database wait blocked the event loop")
        return original(*args)

    monkeypatch.setattr(main, "authorize", waiting_authorization)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(identity_client.get, "/api/v1/tasks")
        assert entered.wait(3)
        try:
            assert identity_client.get("/api/v1/health").status_code == 200
        finally:
            released.set()
        assert pending.result(timeout=5).status_code == 200


def test_endpoint_releases_database_connection_before_request_audit(identity_client):
    from sqlalchemy import create_engine
    client = identity_client
    login_cookie(client)
    sessions = client.app.state.sessions
    original = sessions.kw["bind"]
    url = client.app.state.settings.database_url
    bounded = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {"prepare_threshold": None},
                            pool_size=1, max_overflow=0, pool_timeout=0.2)
    sessions.configure(bind=bounded)
    try:
        response = client.post("/api/v1/tasks", json={"name": "Audit connection reuse", "objective": "Review a finite application workload"})
        assert response.status_code == 201, response.text
        with sessions() as db:
            assert db.scalar(select(AuditEvent).where(AuditEvent.action == "POST:/api/v1/tasks:201")) is not None
    finally:
        sessions.configure(bind=original)
        bounded.dispose()


def test_deployed_configuration_cannot_fall_back_to_local_key_or_sqlite():
    with pytest.raises(ValidationError, match="OIDC"):
        Settings(environment="production")
    with pytest.raises(ValidationError, match="client credentials"):
        Settings(auth_mode="oidc")


def test_neon_url_requires_certificate_validation_without_connecting():
    with pytest.raises(ValueError, match="verify-full"):
        Settings(database_url="postgresql://user:unused@ep-example.neon.tech/db?sslmode=require")
    value=Settings(database_url="postgresql://user:unused@ep-example.neon.tech/db?sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt")
    assert value.database_url.startswith("postgresql+psycopg://")


def test_render_cannot_accidentally_expose_default_development_access(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(ValidationError, match="explicit staging or production"):
        Settings()


def test_project_roles_csrf_revocation_and_key_bypass(identity_client):
    client = identity_client
    assert client.get("/api/v1/tasks", headers={"X-API-Key": client.app.state.settings.api_key}).status_code == 401
    login_cookie(client)
    specification = {"name": "Private report", "objective": "Prepare our private company report"}
    response = client.post("/api/v1/tasks", json=specification)
    assert response.status_code == 201
    task_id = response.json()["id"]
    assert response.json()["project_id"] == "a"
    assert client.get("/api/v1/tasks", headers={"X-Project-ID": "b"}).status_code == 403
    assert client.post(f"/api/v1/tasks/{task_id}/approve", json={"plan_id": "not-a-plan"}).status_code == 403
    assert client.post("/api/v1/signals/refresh").status_code == 403
    assert client.post("/api/v1/tasks", json=specification, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/v1/tasks", json=specification, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert client.get("/api/v1/history").status_code == 404
    with client.app.state.sessions() as db:
        grant = db.scalar(select(Membership).where(Membership.subject == "alice"))
        db.delete(grant); db.commit()
    assert client.get("/api/v1/tasks").status_code == 403


def test_cross_project_task_plan_and_download_are_hidden(identity_client):
    client = identity_client
    with client.app.state.sessions() as db:
        task = Task(project_id="b", name="B private", options={}, headers=[], row_count=2, input_bytes=3, input_sha256="hash")
        db.add(task); db.flush()
        plan = Plan(task_id=task.id, snapshot={})
        db.add(plan); db.commit()
        identifier = task.id
        part = Part(task_id=identifier, position=1, records=[], row_count=0)
        db.add(part); db.flush()
        attempt = Attempt(part_id=part.id, plan_id=plan.id, candidate_id="aws:region", log_text="B private log", logs_available=True)
        db.add(attempt); db.commit(); attempt_id = attempt.id
    login_cookie(client)
    assert client.get("/api/v1/tasks").json() == []
    for path in (f"/api/v1/tasks/{identifier}", f"/api/v1/tasks/{identifier}/result/json"):
        assert client.get(path).status_code == 404
    assert client.post(f"/api/v1/tasks/{identifier}/compare").status_code == 404
    assert client.get(f"/api/v1/attempts/{attempt_id}/logs").status_code == 404


def test_oidc_signature_nonce_audience_state_and_cookie_flow(identity_client):
    client = identity_client
    key = RSAKey.generate_key(2048, parameters={"kid": "test-key"})
    state = {"nonce": "", "failure": "", "exchanges": 0}
    def provider(request):
        path = request.url.path
        if path.endswith("openid-configuration"):
            return httpx.Response(200, json={"issuer": "https://identity.example", "authorization_endpoint": "https://identity.example/authorize",
                "token_endpoint": "https://identity.example/token", "jwks_uri": "https://identity.example/keys", "id_token_signing_alg_values_supported": ["RS256"]})
        if path == "/keys":
            return httpx.Response(200, json={"keys": [key.as_dict(private=False)]})
        if path == "/token":
            state["exchanges"] += 1
            form = parse_qs(request.content.decode())
            assert form.get("code_verifier"), "PKCE verifier must accompany the code exchange"
            claims = {"iss": "https://identity.example", "sub": state.get("subject", "alice"), "aud": "wrong" if state["failure"] == "audience" else "client", "iat": int(time.time()), "exp": int(time.time()) - 300 if state["failure"] == "expired" else int(time.time()) + 300, "nonce": "wrong" if state["failure"] == "nonce" else state["nonce"]}
            signing_key = RSAKey.generate_key(2048, parameters={"kid": "test-key"}) if state["failure"] == "signature" else key
            signed = jwt.encode({"alg": "RS256", "kid": "test-key"}, claims, signing_key)
            return httpx.Response(200, json={"access_token": "not-stored", "token_type": "Bearer", "id_token": signed})
        raise AssertionError("Unexpected identity request")
    client.app.state.oauth.identity.client_kwargs["transport"] = httpx.MockTransport(provider)
    start = client.get("/api/v1/auth/login", follow_redirects=False)
    assert start.status_code == 302
    parameters = parse_qs(urlsplit(start.headers["location"]).query)
    state["nonce"] = parameters["nonce"][0]
    assert parameters["code_challenge_method"] == ["S256"]
    assert client.get("/api/v1/auth/callback?code=code&state=wrong").status_code == 401
    assert state["exchanges"] == 0
    # Invalid state consumes the browser's pending login; restart instead of replaying it.
    for failure in ("audience", "nonce", "signature", "expired"):
        start = client.get("/api/v1/auth/login", follow_redirects=False)
        parameters = parse_qs(urlsplit(start.headers["location"]).query); state["nonce"] = parameters["nonce"][0]
        state["failure"] = failure
        rejected = client.get("/api/v1/auth/callback", params={"code": "code", "state": parameters["state"][0]}, follow_redirects=False)
        assert rejected.status_code == 401, failure
        with client.app.state.sessions() as db:
            assert not list(db.scalars(select(LoginSession)))
    state["failure"] = ""
    start = client.get("/api/v1/auth/login", follow_redirects=False)
    parameters = parse_qs(urlsplit(start.headers["location"]).query); state["nonce"] = parameters["nonce"][0]
    success = client.get("/api/v1/auth/callback", params={"code": "code", "state": parameters["state"][0]}, follow_redirects=False)
    assert success.status_code == 303
    assert "HttpOnly" in success.headers["set-cookie"] and "Secure" in success.headers["set-cookie"]
    assert "not-stored" not in success.headers["set-cookie"]
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200 and me.json()["projects"][0]["id"] == "a"
    assert client.post("/api/v1/auth/logout", headers={"Origin": "https://workspace.example", "X-CSRF-Token": me.json()["csrf_token"]}).status_code == 200
    assert client.get("/api/v1/tasks").status_code == 401
    client.app.state.settings.self_service_signup = True
    state["subject"] = "new-customer"
    start = client.get("/api/v1/auth/login", follow_redirects=False)
    parameters = parse_qs(urlsplit(start.headers["location"]).query); state["nonce"] = parameters["nonce"][0]
    created = client.get("/api/v1/auth/callback", params={"code": "code", "state": parameters["state"][0]}, follow_redirects=False)
    assert created.status_code == 303
    personal = client.get("/api/v1/auth/me").json()["projects"]
    assert len(personal) == 1 and personal[0]["id"] not in ("a", "b") and personal[0]["role"] == "administrator"
    assert client.get("/api/v1/tasks", headers={"X-Project-ID": "a"}).status_code == 403
