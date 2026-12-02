import asyncio
import json
import logging
import secrets
import hmac
import hashlib
from contextlib import asynccontextmanager, suppress
from threading import Lock
from uuid import uuid4
from fastapi import FastAPI, Depends, Request
from fastapi.responses import JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from sqlalchemy import select, text, or_, and_, func
from .core import Settings, BrokerError
from .database import connect, Task, Asset, Attempt, Part, Project, AuditEvent, coordinator_health, serialize
from .schemas import TaskSummaryResponse, TaskResponse, CompareResponse, ErrorResponse, TaskSubmission, OutputDigest, WorkerLogs, ApproveInput, ReconcileInput
from .signals import SignalService
from .providers import AdapterRegistry
from .service import Coordinator
from .processing import result_csv
from . import operations
from .identity import authorize, install_identity
from .release import backend_digest
from .assets import AssetStore, AssetInput


class RequestLimits:
    """Bound request memory before JSON parsing, including chunked bodies."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            return await self.app(scope, receive, send)
        limit = 1024 * 1024
        messages, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            size += len(message.get("body", b""))
            if size > limit:
                response = JSONResponse({"error": {"code": "request_too_large", "message": "Request exceeds the configured body limit. Use private asset storage for large inputs."}}, status_code=413)
                return await response(scope, receive, send)
            messages.append(message)
            if not message.get("more_body", False):
                break
        iterator = iter(messages)
        async def replay():
            try:
                return next(iterator)
            except StopIteration:
                return await receive()
        await self.app(scope, replay, send)


def create_app(settings=None, *, monitor=True):
    settings = settings or Settings()
    engine, sessions = connect(settings.database_url)
    registry = AdapterRegistry(settings)
    signals = SignalService(settings.config_dir, sessions, settings)
    mutations = Lock()
    code_digest = backend_digest()
    asset_store = AssetStore(settings)

    def tick():
        with sessions() as session:
            Coordinator(session, settings, signals, registry, assets=asset_store).tick()

    async def prices():
        while True:
            try:
                from .analysis import load_programs
                if settings.workspace_clouds or load_programs(settings.config_dir):
                    await asyncio.to_thread(signals.refresh)
            except Exception:
                logging.getLogger("cloudmatch").exception("price_refresh_failed")
            await asyncio.sleep(settings.signal_cache_seconds)

    @asynccontextmanager
    async def lifespan(app):
        with sessions() as session:
            session.execute(text("SELECT id FROM tasks LIMIT 1"))
            session.commit()
            if settings.auth_mode == "local_key":
                session.execute(text("INSERT INTO projects (id,name,storage_reserved_bytes) VALUES ('local','Local workspace',0) ON CONFLICT (id) DO NOTHING"))
                session.commit()
        signals.load()
        loops = [asyncio.create_task(prices())] if monitor else []
        yield
        for loop in loops:
            loop.cancel()
            with suppress(asyncio.CancelledError):
                await loop
        registry.close()
        asset_store.close()
        engine.dispose()

    app = FastAPI(title="CloudMatch Distributed Tasks", version="0.2.0", lifespan=lifespan, responses={code: {"model": ErrorResponse} for code in (400,401,403,404,409,413,422,500)})
    app.state.sessions, app.state.tick, app.state.adapters = sessions, tick, registry
    app.state.settings, app.state.signals = settings, signals
    app.state.asset_store = asset_store

    @app.middleware("http")
    async def context(request, call_next):
        identifier = str(uuid4())
        request.state.request_id = identifier
        protected = request.url.path.startswith("/api/v1/") and request.url.path != "/api/v1/health" and not request.url.path.startswith(("/api/v1/worker/", "/api/v1/auth/"))
        if protected and settings.auth_mode == "oidc":
            try:
                await asyncio.to_thread(authorize, request, settings, sessions)
            except BrokerError as error:
                return JSONResponse({"error": {"code": error.code, "message": error.message}}, status_code=error.status, headers={"Cache-Control": "no-store"})
        if protected and settings.auth_mode == "local_key" and settings.api_key and not secrets.compare_digest(request.headers.get("X-API-Key", ""), settings.api_key):
            return JSONResponse({"error": {"code": "unauthorized", "message": "A valid workspace API key is required"}}, status_code=401, headers={"Cache-Control": "no-store"})
        response = await call_next(request)
        if protected and settings.auth_mode == "oidc" and request.method not in ("GET", "HEAD", "OPTIONS"):
            def record_audit():
                with sessions() as audit:
                    issuer, subject = request.state.identity
                    audit.add(AuditEvent(issuer=issuer, subject=subject, project_id=request.state.project_id, action=f"{request.method}:{request.url.path}:{response.status_code}"[:120]))
                    audit.commit()
            await asyncio.to_thread(record_audit)
        response.headers["X-Request-ID"] = identifier
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if request.url.path.startswith("/_next/static/") else "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(BrokerError)
    async def domain_error(request, error):
        return JSONResponse({"error": {"code": error.code, "message": error.message}}, status_code=error.status)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return JSONResponse({"error": {"code": "invalid_request", "message": "; ".join(e["msg"] for e in error.errors())}}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected(request, error):
        logging.getLogger("cloudmatch").error("request_failed id=%s type=%s", request.state.request_id, type(error).__name__)
        return JSONResponse({"error": {"message": "Request failed. Check server logs with request ID " + request.state.request_id}}, status_code=500)

    def service(request: Request):
        with sessions() as session:
            project = getattr(request.state, "project_id", None)
            if settings.workspace_clouds:
                if request.url.path.startswith("/api/v1/worker/"):
                    identifier = request.path_params.get("identifier", "")
                    token = hmac.new(settings.api_key.encode(), ("cloudmatch-part:" + identifier).encode(), hashlib.sha256).hexdigest()
                    if not hmac.compare_digest(request.headers.get("Authorization", ""), "Bearer " + token):
                        raise BrokerError("unauthorized", "An attempt-scoped worker token is required", 401)
                    project = session.scalar(select(Task.project_id).join(Part).join(Attempt).where(Attempt.id == identifier))
                project = project or ("local" if settings.auth_mode == "local_key" else None)
                if not project:
                    raise BrokerError("project_required", "Choose an authorized workspace", 403)
                path = request.url.path
                needs_runtime = path.startswith(("/api/v1/worker/", "/api/v1/assets", "/api/v1/connections")) or path.endswith(("/compare", "/approve", "/reconcile")) or "/outputs/" in path
                if not needs_runtime:
                    yield Coordinator(session, settings, signals, registry, project, assets=asset_store, actor=getattr(request.state, "identity", None))
                    return
                from .connections import workspace_runtime
                with workspace_runtime(session, settings, project) as (scoped, adapters, assets):
                    yield Coordinator(session, scoped, signals, adapters, project, assets=assets, actor=getattr(request.state, "identity", None))
            else:
                yield Coordinator(session, settings, signals, registry, project, assets=asset_store, actor=getattr(request.state, "identity", None))

    @app.get("/api/v1/health")
    def health():
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        with sessions() as db:
            coordinator = coordinator_health(db)
            migration = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        return {"status": "ok", "build_id": settings.build_id, "backend_digest": code_digest, "execution_mode": settings.execution_mode,
            "migration_version": migration, "coordinator": coordinator, "worker_callback_configured": bool(settings.worker_callback_url)}

    @app.get("/api/v1/operations")
    def operational_state(svc=Depends(service, scope="function")):
        query = select(Attempt.status, func.count()).join(Part).join(Task)
        if svc.project_id is not None:
            query = query.where(Task.project_id == svc.project_id)
        project = svc.db.get(Project, svc.project_id or "local")
        return {"coordinator": coordinator_health(svc.db), "attempt_counts": dict(svc.db.execute(query.group_by(Attempt.status)).all()),
            "storage_reserved_bytes": project.storage_reserved_bytes if project else 0, "storage_quota_bytes": settings.project_storage_bytes,
            "maximum_task_compute_usd": settings.maximum_task_compute_usd, "execution_mode": settings.execution_mode}

    @app.get("/api/v1/connections")
    def connections(svc=Depends(service, scope="function")):
        return {"mode": settings.execution_mode, "connections": operations.connections(svc.settings, svc.registry), "templates": operations.templates(svc.registry),
            "worker_callback_configured": bool(settings.worker_callback_url), "broker_country": settings.worker_country_code}

    from .connections import ConnectionInput

    @app.get("/api/v1/accounts")
    def accounts(svc=Depends(service, scope="function")):
        from .connections import rows, summary
        return [summary(row) for row in rows(svc.db, svc.project_id or "local")]

    @app.post("/api/v1/accounts", status_code=201)
    def connect_account(payload: ConnectionInput, svc=Depends(service, scope="function")):
        from .connections import save
        result = save(svc.db, settings, svc.project_id or "local", payload)
        svc.audit(svc.project_id, "cloud_connection_saved:" + result["id"])
        svc.db.commit()
        return result

    @app.post("/api/v1/accounts/{identifier}/disconnect")
    def disconnect_account(identifier: str, svc=Depends(service, scope="function")):
        from .connections import owned, summary
        row = owned(svc.db, svc.project_id or "local", identifier)
        row.enabled, row.state = False, "disconnected"
        svc.audit(row.project_id, "cloud_connection_disconnected:" + row.id)
        svc.db.commit()
        return summary(row)

    @app.post("/api/v1/accounts/{identifier}/check")
    def check_account(identifier: str, svc=Depends(service, scope="function")):
        from .connections import owned, summary, workspace_runtime
        row = owned(svc.db, svc.project_id or "local", identifier)
        with workspace_runtime(svc.db, settings, row.project_id, check=True) as (_, adapters, __):
            error = adapters.connection_errors.get(row.provider + ":" + row.region)
            result = {**summary(row), "check": error or {"state": "ready", "message": "Definition access checked; no job launched. Billing/termination acceptance remains required."}}
        svc.db.commit()
        return result

    from .sources import RepositoryInput, BuildReconcile

    @app.get("/api/v1/builds")
    def builds(svc=Depends(service, scope="function")):
        from .database import RepositoryBuild
        return [serialize(row) for row in svc.db.scalars(select(RepositoryBuild).where(RepositoryBuild.project_id == svc.project_id).order_by(RepositoryBuild.created_at.desc()).limit(25))]

    @app.post("/api/v1/builds", status_code=201)
    def prepare_build(payload: RepositoryInput, svc=Depends(service, scope="function")):
        from .sources import create
        return create(svc, payload)

    @app.post("/api/v1/builds/{identifier}/approve")
    def approve_build(identifier: str, svc=Depends(service, scope="function")):
        from .sources import approve
        return approve(svc, identifier)

    @app.post("/api/v1/builds/{identifier}/cancel")
    def cancel_build(identifier: str, svc=Depends(service, scope="function")):
        from .sources import cancel
        return cancel(svc, identifier)

    @app.post("/api/v1/builds/{identifier}/reconcile")
    def reconcile_build(identifier: str, payload: BuildReconcile, svc=Depends(service, scope="function")):
        from .sources import reconcile
        return reconcile(svc, identifier, payload)

    @app.get("/api/v1/programs")
    def programs():
        from .analysis import load_programs
        return [{"id": program.id, "name": program.name, "family": program.family, "input_format": program.input_format} for program in load_programs(settings.config_dir).values()]

    @app.post("/api/v1/tasks", status_code=201, response_model=TaskResponse, response_model_exclude_unset=True)
    def submit_task(payload: TaskSubmission, svc=Depends(service, scope="function")):
        return svc.submit(payload)

    @app.post("/api/v1/connections/{provider}/check")
    def check_connection(provider: str, svc=Depends(service, scope="function")):
        if settings.workspace_clouds:
            return {"provider": provider, "connections": operations.connections(svc.settings, svc.registry), "templates": operations.templates(svc.registry)}
        return operations.check_connection(provider, settings)

    @app.get("/api/v1/signals/status")
    def price_status():
        from .signals import age_seconds
        return {"destinations": [{"id": row["id"], "provider": row["provider"], "region": row["region"],
            "fresh": bool((price := signals.cache.get(row["id"], {}).get("price")) and age_seconds(price["observed_at"]) <= settings.signal_cache_seconds),
            "observed_at": price["observed_at"] if price else None, "message": signals.cache.get(row["id"], {}).get("price_error") or ("Public pricing available" if price else "No public pricing loaded")} for row in signals.catalog]}

    @app.post("/api/v1/signals/refresh")
    def refresh_prices():
        signals.refresh()
        return {"message": "Price refresh completed. Failed or stale prices remain excluded from allocation plans."}

    def asset_project(svc):
        if svc.project_id is None:
            if settings.auth_mode == "local_key":
                return "local"
            raise BrokerError("project_required", "Sign in with a project-scoped identity to manage private assets", 403)
        return svc.project_id

    @app.post("/api/v1/assets", status_code=201)
    def initiate_asset(payload: AssetInput, svc=Depends(service, scope="function")):
        return svc.assets.initiate(svc.db, asset_project(svc), payload)

    @app.get("/api/v1/assets")
    def assets(before: str = "", svc=Depends(service, scope="function")):
        project = asset_project(svc)
        query = select(Asset).where(Asset.project_id == project, Asset.status != "deleted")
        if before:
            anchor = svc.assets.owned(svc.db, project, before)
            query = query.where(or_(Asset.created_at < anchor.created_at, and_(Asset.created_at == anchor.created_at, Asset.id < anchor.id)))
        rows = list(svc.db.scalars(query.order_by(Asset.created_at.desc(), Asset.id.desc()).limit(26)))
        return {"items": [{"id": row.id, "name": row.name, "size_bytes": row.size_bytes, "reserved_bytes": row.reserved_bytes, "status": row.status, "created_at": row.created_at} for row in rows[:25]],
            "next_cursor": rows[24].id if len(rows) > 25 else None}

    @app.post("/api/v1/assets/{identifier}/finalize")
    def finalize_asset(identifier: str, svc=Depends(service, scope="function")):
        return svc.assets.finalize(svc.db, asset_project(svc), identifier)

    @app.get("/api/v1/assets/{identifier}")
    def asset_detail(identifier: str, svc=Depends(service, scope="function")):
        row = svc.assets.owned(svc.db, asset_project(svc), identifier)
        return {"id": row.id, "name": row.name, "status": row.status, "size_bytes": row.size_bytes, "sha256": row.sha256, "inspection": row.inspection}

    @app.get("/api/v1/assets/{identifier}/download")
    def download_asset(identifier: str, svc=Depends(service, scope="function")):
        return svc.assets.download(svc.db, asset_project(svc), identifier)

    @app.delete("/api/v1/assets/{identifier}")
    def remove_asset(identifier: str, svc=Depends(service, scope="function")):
        return svc.assets.remove(svc.db, asset_project(svc), identifier)

    @app.get("/api/v1/tasks", response_model=list[TaskSummaryResponse], response_model_exclude_unset=True)
    def tasks(svc=Depends(service, scope="function")):
        query = select(Task.id, Task.name, Task.status, Task.created_at,
            Task.analysis["classification"]["family"].as_string().label("family"), Task.specification.is_not(None).label("workflow"))
        if svc.project_id is not None:
            query = query.where(Task.project_id == svc.project_id)
        return [{"id": row.id, "name": row.name, "status": row.status, "created_at": row.created_at, "family": row.family,
            "kind": "workflow" if row.workflow else "historical"} for row in svc.db.execute(query.order_by(Task.created_at.desc()).limit(100))]

    @app.get("/api/v1/tasks/{identifier}", response_model=TaskResponse, response_model_exclude_unset=True)
    def task(identifier: str, svc=Depends(service, scope="function")):
        return svc.detail(identifier)

    @app.get("/api/v1/tasks/{identifier}/observations")
    def observations(identifier: str, svc=Depends(service, scope="function")):
        return svc.observations(identifier)

    @app.post("/api/v1/tasks/{identifier}/compare", response_model=CompareResponse, response_model_exclude_unset=True)
    def compare(identifier: str, svc=Depends(service, scope="function")):
        with mutations:
            return svc.compare(identifier)

    @app.post("/api/v1/tasks/{identifier}/approve", response_model=TaskResponse, response_model_exclude_unset=True)
    def approve(identifier: str, payload: ApproveInput, svc=Depends(service, scope="function")):
        with mutations:
            return svc.approve(identifier, payload.plan_id, payload.review_acknowledged)

    @app.post("/api/v1/tasks/{identifier}/cancel")
    def cancel(identifier: str, svc=Depends(service, scope="function")):
        with mutations:
            return svc.cancel(identifier)

    @app.post("/api/v1/attempts/{identifier}/reconcile")
    def reconcile(identifier: str, payload: ReconcileInput, svc=Depends(service, scope="function")):
        with mutations:
            return svc.reconcile(identifier, payload.provider_job_id)

    @app.get("/api/v1/worker/{identifier}/input")
    def worker_input(identifier: str, request: Request, svc=Depends(service, scope="function")):
        return svc.worker_input(identifier, request.headers.get("Authorization", ""))

    @app.post("/api/v1/worker/{identifier}/logs")
    def worker_logs(identifier: str, payload: WorkerLogs, request: Request, svc=Depends(service, scope="function")):
        return svc.save_logs(identifier, request.headers.get("Authorization", ""), payload)

    @app.get("/api/v1/attempts/{identifier}/logs")
    def attempt_logs(identifier: str, svc=Depends(service, scope="function")):
        attempt = svc.get(Attempt, identifier)
        return {"available": attempt.logs_available, "text": attempt.log_text if attempt.logs_available else "", "truncated": attempt.logs_truncated}

    @app.post("/api/v1/worker/{identifier}/outputs/{port}")
    def worker_output(identifier: str, port: str, digest: OutputDigest, request: Request, svc=Depends(service, scope="function")):
        from .execution import WorkflowExecution
        attempt, part, task = svc.worker(identifier, request.headers.get("Authorization", ""))
        if not task.specification:
            raise BrokerError("unsupported_protocol", "This attempt does not use artifact outputs", 409)
        return WorkflowExecution(svc).output_upload(attempt, part, task, port, digest)

    @app.get("/api/v1/tasks/{identifier}/outputs/{name}")
    def final_output(identifier: str, name: str, svc=Depends(service, scope="function")):
        task = svc.get(Task, identifier)
        if task.status != "succeeded" or not task.specification or name not in (task.result or {}):
            raise BrokerError("result_unavailable", "This accepted workflow output is unavailable", 409)
        return svc.assets.download(svc.db, task.project_id, task.result[name])

    @app.post("/api/v1/worker/{identifier}/result")
    async def worker_result(identifier: str, request: Request, svc=Depends(service, scope="function")):
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 1024 * 1024:
                raise BrokerError("result_too_large", "Partial result exceeds 1 MiB", 413)
        try:
            value = json.loads(raw)
        except (ValueError, RecursionError):
            raise BrokerError("invalid_result", "Return a valid JSON partial result", 422)
        with mutations:
            return svc.result(identifier, request.headers.get("Authorization", ""), value)

    @app.get("/api/v1/tasks/{identifier}/result/{format}")
    def download(identifier: str, format: str, svc=Depends(service, scope="function")):
        task = svc.get(Task, identifier)
        if task.status != "succeeded" or task.result is None:
            raise BrokerError("result_unavailable", "All parts must complete successfully before downloading a combined result", 409)
        if format not in ("csv", "json"):
            raise BrokerError("not_found", "Choose CSV or JSON", 404)
        content = result_csv(task.result) if format == "csv" else json.dumps(task.result, indent=2)
        return Response(content, media_type="text/csv" if format == "csv" else "application/json", headers={"Content-Disposition": f'attachment; filename="result.{format}"', "X-Content-Type-Options": "nosniff"})

    @app.get("/api/v1/history")
    def history(svc=Depends(service, scope="function")):
        # Prior AWS records remain read-only; no old submission or scheduling endpoints survive.
        rows = svc.db.execute(text("SELECT w.id, w.name, w.created_at, e.status, e.evidence FROM workloads w LEFT JOIN allocations a ON a.workload_id=w.id LEFT JOIN executions e ON e.allocation_id=a.id ORDER BY w.created_at DESC LIMIT 100")).mappings()
        result = []
        for row in rows:
            evidence = row["evidence"]
            if isinstance(evidence, str):
                evidence = json.loads(evidence)
            result.append({"id": row["id"], "name": row["name"], "created_at": row["created_at"], "status": row["status"] or "not_run",
                "outputs": [{"name": o["name"], "media_type": o["media_type"]} for o in (evidence or {}).get("outputs", [])]})
        return result

    @app.get("/api/v1/history/{identifier}/outputs/{index}")
    def historical_output(identifier: str, index: int, svc=Depends(service, scope="function")):
        rows = svc.db.execute(text("SELECT e.evidence FROM executions e JOIN allocations a ON a.id=e.allocation_id WHERE a.workload_id=:identifier ORDER BY e.created_at DESC"), {"identifier": identifier})
        for row in rows:
            value = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            outputs = (value or {}).get("outputs", [])
            if 0 <= index < len(outputs):
                item = outputs[index]
                if item["name"] in ("result.json", "report.csv") and item["media_type"] in ("application/json", "text/csv"):
                    return Response(item["text"], media_type=item["media_type"], headers={"Content-Disposition": f'attachment; filename="{item["name"]}"', "X-Content-Type-Options": "nosniff"})
        raise BrokerError("not_found", "Historical output not found", 404)

    install_identity(app, settings, sessions)
    if settings.web_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="frontend")
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(RequestLimits)
    def openapi_contract():
        if app.openapi_schema:
            return app.openapi_schema
        from fastapi.openapi.utils import get_openapi
        from .identity import cookie_name
        schema=get_openapi(title=app.title,version=app.version,routes=app.routes)
        scheme="WorkspaceSession" if settings.auth_mode=="oidc" else "LocalWorkspaceKey"
        schema.setdefault("components",{})["securitySchemes"]={scheme:{"type":"apiKey","in":"cookie" if settings.auth_mode=="oidc" else "header","name":cookie_name(settings) if settings.auth_mode=="oidc" else "X-API-Key","description":"OIDC session; project membership, X-Project-ID and CSRF header required for mutations" if settings.auth_mode=="oidc" else "Development/operator only; cannot bypass hosted OIDC"}}
        schema["components"]["securitySchemes"]["AttemptToken"]={"type":"http","scheme":"bearer","description":"Attempt-scoped worker callback token, not a user or operator credential"}
        for path,methods in schema["paths"].items():
            if path.startswith("/api/v1/worker/"):
                for operation in methods.values():
                    operation["security"]=[{"AttemptToken":[]}]
            if path.startswith("/api/v1/") and path!="/api/v1/health" and not path.startswith(("/api/v1/auth/","/api/v1/worker/")):
                for method,operation in methods.items():
                    operation["security"]=[{scheme:[]}]
                    if settings.auth_mode=="oidc":
                        headers=["X-Project-ID"]+(["X-CSRF-Token","Origin"] if method not in ("get","head","options") else [])
                        operation.setdefault("parameters",[]).extend({"name":name,"in":"header","required":True,"schema":{"type":"string"}} for name in headers)
        app.openapi_schema=schema
        return schema
    app.openapi=openapi_contract
    return app
