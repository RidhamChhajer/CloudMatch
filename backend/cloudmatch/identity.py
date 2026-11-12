"""OIDC validates identity; database membership separately authorizes each project."""
import argparse
import hashlib
import hmac
import secrets
import time
from authlib.integrations.starlette_client import OAuth, OAuthError
from joserfc.errors import JoseError
from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select, delete, text
from starlette.middleware.sessions import SessionMiddleware
from .core import BrokerError, Settings
from .database import LoginSession, Membership, Project, AuditEvent, connect


def hashed(token):
    return hashlib.sha256(token.encode()).hexdigest()


def cookie_name(settings):
    return "__Host-cloudmatch" if settings.public_url.startswith("https://") else "cloudmatch-session"


def csrf_token(settings, token):
    return hmac.new(settings.session_secret.get_secret_value().encode(), ("csrf:" + token).encode(), hashlib.sha256).hexdigest()


def session_identity(request, settings, sessions):
    token = request.cookies.get(cookie_name(settings), "")
    if not token or len(token) > 200:
        raise BrokerError("unauthorized", "Sign in to your workspace", 401)
    with sessions() as db:
        row = db.get(LoginSession, hashed(token))
        if not row or row.expires_at <= int(time.time()):
            raise BrokerError("unauthorized", "Session expired or revoked. Sign in again.", 401)
        memberships = list(db.scalars(select(Membership).where(Membership.issuer == row.issuer, Membership.subject == row.subject)))
        if not memberships:
            raise BrokerError("forbidden", "No project access is assigned to this account", 403)
        return row.issuer, row.subject, memberships, token


def authorize(request, settings, sessions):
    issuer, subject, memberships, token = session_identity(request, settings, sessions)
    project_id = request.headers.get("X-Project-ID", "")
    if not project_id and len(memberships) == 1:
        project_id = memberships[0].project_id
    membership = next((m for m in memberships if m.project_id == project_id), None)
    if not membership:
        raise BrokerError("forbidden", "Choose a project you have access to", 403)
    method, path = request.method, request.url.path
    if method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("Origin", "").rstrip("/") != settings.public_url.rstrip("/") or not hmac.compare_digest(request.headers.get("X-CSRF-Token", ""), csrf_token(settings, token)):
            raise BrokerError("csrf", "Refresh your session before changing workspace data", 403)
        allowed = {"administrator"}
        if path in ("/api/v1/tasks", "/api/v1/builds") or path.startswith("/api/v1/assets") or path.endswith("/compare"):
            allowed.add("submitter")
        elif path.endswith("/approve") or path.endswith("/cancel") or path.endswith("/reconcile"):
            allowed.add("approver")
        if membership.role not in allowed:
            raise BrokerError("forbidden", "Your role does not allow this action", 403)
    if path.startswith("/api/v1/history"):
        raise BrokerError("not_found", "Historical records need explicit project assignment before remote access", 404)
    request.state.project_id, request.state.identity = project_id, (issuer, subject)


def install_identity(app, settings, sessions):
    @app.get("/api/v1/auth/config")
    def config():
        return {"workspace_clouds": settings.workspace_clouds, "mode": settings.auth_mode, "login_url": "/api/v1/auth/login" if settings.auth_mode == "oidc" else None}

    @app.get("/api/v1/auth/me")
    def me(request: Request):
        if settings.auth_mode != "oidc":
            raise BrokerError("auth_disabled", "OIDC sign-in is not configured in this local environment", 409)
        issuer, subject, memberships, token = session_identity(request, settings, sessions)
        return {"subject": subject, "projects": [{"id": m.project_id, "role": m.role} for m in memberships], "csrf_token": csrf_token(settings, token)}

    if settings.auth_mode != "oidc":
        return
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret.get_secret_value(), session_cookie="cloudmatch-oidc-state",
        max_age=600, same_site="lax", https_only=settings.public_url.startswith("https://"), path="/api/v1/auth")
    oauth = OAuth()
    oauth.register("identity", client_id=settings.oidc_client_id, client_secret=settings.oidc_client_secret.get_secret_value(),
        server_metadata_url=settings.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration",
        client_kwargs={"scope": "openid profile email", "code_challenge_method": "S256", "timeout": 10})
    app.state.oauth = oauth

    @app.get("/api/v1/auth/login")
    async def login(request: Request):
        request.session.clear()
        return await oauth.identity.authorize_redirect(request, settings.public_url.rstrip("/") + "/api/v1/auth/callback")

    @app.get("/api/v1/auth/callback")
    async def callback(request: Request):
        try:
            token = await oauth.identity.authorize_access_token(request)
            user = token.get("userinfo")
            if not user or user.get("iss") != settings.oidc_issuer or not isinstance(user.get("sub"), str) or not 1 <= len(user["sub"]) <= 255:
                raise BrokerError("invalid_identity", "Identity provider response was not valid", 401)
            with sessions() as db:
                grant = db.scalar(select(Membership).where(Membership.issuer == user["iss"], Membership.subject == user["sub"]))
                if not grant and settings.self_service_signup:
                    # Stable ID plus database uniqueness fences simultaneous first logins.
                    project_id = hashed(user["iss"] + "\0" + user["sub"])[:36]
                    db.execute(text("INSERT INTO projects (id,name,storage_reserved_bytes) VALUES (:id,'Personal workspace',0) ON CONFLICT (id) DO NOTHING"), {"id": project_id})
                    db.execute(text("INSERT INTO memberships (id,issuer,subject,project_id,role) VALUES (:id,:issuer,:subject,:project,'administrator') ON CONFLICT (issuer,subject,project_id) DO NOTHING"),
                        {"id": secrets.token_hex(18), "issuer": user["iss"], "subject": user["sub"], "project": project_id})
                    grant = db.scalar(select(Membership).where(Membership.issuer == user["iss"], Membership.subject == user["sub"], Membership.project_id == project_id))
                if not grant:
                    db.add(AuditEvent(issuer=user["iss"], subject=user["sub"], action="access_requested"))
                    db.commit()
                    raise BrokerError("access_unassigned", "Sign-in was verified. An operator must assign project access before you can enter.", 403)
                raw = secrets.token_urlsafe(48)
                old = request.cookies.get(cookie_name(settings), "")
                if old:
                    db.execute(delete(LoginSession).where(LoginSession.token_hash == hashed(old)))
                db.add(LoginSession(token_hash=hashed(raw), issuer=user["iss"], subject=user["sub"], expires_at=int(time.time()) + settings.session_seconds))
                db.add(AuditEvent(issuer=user["iss"], subject=user["sub"], project_id=grant.project_id, action="signed_in"))
                db.commit()
            response = RedirectResponse("/?view=overview", status_code=303)
            response.set_cookie(cookie_name(settings), raw, max_age=settings.session_seconds, httponly=True,
                secure=settings.public_url.startswith("https://"), samesite="lax", path="/")
            return response
        except (OAuthError, JoseError):
            raise BrokerError("invalid_login", "Login could not be verified. Start sign-in again.", 401)
        finally:
            request.session.clear()

    @app.post("/api/v1/auth/logout")
    def logout(request: Request):
        _, _, _, raw = session_identity(request, settings, sessions)
        if request.headers.get("Origin", "").rstrip("/") != settings.public_url.rstrip("/") or not hmac.compare_digest(request.headers.get("X-CSRF-Token", ""), csrf_token(settings, raw)):
            raise BrokerError("csrf", "Refresh your session before signing out", 403)
        with sessions() as db:
            db.execute(delete(LoginSession).where(LoginSession.token_hash == hashed(raw)))
            db.commit()
        response = JSONResponse({"signed_out": True})
        response.delete_cookie(cookie_name(settings), path="/", secure=settings.public_url.startswith("https://"), httponly=True, samesite="lax")
        return response


def main():
    parser = argparse.ArgumentParser(description="Operator-only project access management. Uses the configured database, never an unauthenticated HTTP endpoint.")
    parser.add_argument("action", choices=("requests", "grant", "revoke"))
    parser.add_argument("--issuer")
    parser.add_argument("--subject")
    parser.add_argument("--project")
    parser.add_argument("--role", choices=("administrator", "submitter", "approver", "viewer"))
    args = parser.parse_args()
    engine, sessions = connect(Settings().database_url)
    try:
        with sessions() as db:
            if args.action == "requests":
                for row in db.scalars(select(AuditEvent).where(AuditEvent.action == "access_requested").order_by(AuditEvent.created_at.desc()).limit(50)):
                    print(row.issuer, row.subject, row.created_at)
                return
            if not args.issuer or not args.subject or not args.project or (args.action == "grant" and not args.role):
                parser.error("issuer, subject, project and (for grants) role are required")
            if len(args.project) > 36 or len(args.issuer) > 255 or len(args.subject) > 255:
                parser.error("Identity/project identifiers exceed storage limits")
            row = db.scalar(select(Membership).where(Membership.issuer == args.issuer, Membership.subject == args.subject, Membership.project_id == args.project))
            if args.action == "grant":
                if not db.get(Project, args.project):
                    db.add(Project(id=args.project, name=args.project))
                    db.flush()
                if row:
                    row.role = args.role
                else:
                    db.add(Membership(issuer=args.issuer, subject=args.subject, project_id=args.project, role=args.role))
            elif row:
                db.delete(row)
                db.execute(delete(LoginSession).where(LoginSession.issuer == args.issuer, LoginSession.subject == args.subject))
            db.add(AuditEvent(issuer=args.issuer, subject=args.subject, project_id=args.project if db.get(Project, args.project) else None, action="operator_" + args.action))
            db.commit()
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
