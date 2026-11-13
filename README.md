# CloudMatch

Bring a container or commit-pinned repository. Connect your workspace-owned AWS/Google Cloud/Azure/IBM accounts only when ready to allocate. Compare supported plans using public prices first, then approve what runs. Registered batch/ML programs additionally generate dependency-aware workflows with verified integrated artifacts.

CloudMatch is being built for production use. It is **not yet ready for production**: live Google/storage/cloud acceptance, complete cost evidence, operating limits and pilot sign-off remain open in [the implementation plan](IMPLEMENTATION.md) and [current progress](docs/progress.md). There are no preloaded example jobs, simulated deployments or sample prices in the application.

## Implemented scope

- Developer container intake without mandatory datasets; native finite CPU jobs and public GitHub Dockerfile builds through customer-owned Google Cloud Build, with separate build approval. Private repository consent is not implemented.
- Self-service OIDC personal workspaces and encrypted workspace-owned cloud connections, checks, credential renewal and disconnect. Direct cloud bills stay with the account owner; no platform payment collection.
- Automatic DAG generation for operator-approved batch programs and independent CPU ML experiment campaigns. Arbitrary unknown code is not automatically split.
- Real program/model containers supply business semantics. One-time program registration replaces repeated cloud-specific setup by task submitters.
- Private version-pinned assets, bounded inspection, project authorization and OIDC sessions. ZIP uploads remain quarantined and cannot execute.
- Per-node public-price comparisons and whole-workflow scheduling, including fair parallel single-cloud baselines. Unknown transfer/storage costs and timing stay explicit; a required total budget/deadline cannot pass on incomplete evidence.
- Explicit approval of persisted plans; transactional dispatch intents, dependency scheduling, shared capacity reservations and uncertain-submission reconciliation.
- Verified integrated artifacts, bounded private program logs, cancellation and preserved earlier AWS history. No automatic cloud-execution retries.
- A static Next.js frontend served by FastAPI. The coordinator runs separately from HTTP serving. The Render target co-locates two supervised processes to reduce fixed hosting cost.

## Run locally

Install Docker Desktop, then from this directory:

```powershell
docker compose -p cloudmatch up --build -d
```

Open http://127.0.0.1:3000. API health is at /api/v1/health. Execution is disabled by default. If CLOUDMATCH_API_KEY is configured, enter it in Settings; it stays only in browser memory. Container analysis needs no connected cloud account. The registered-program route can also save an incomplete objective and return missing-information questions. Actual dataset uploads require private configured storage. Actual processing requires an approved program and compatible cloud definitions.

For a fresh local checkout, enable CLOUDMATCH_WORKSPACE_CLOUDS=true and configure a separate random 32+ character CLOUDMATCH_CONNECTION_KEYS secret to use owned account setup. The current working installation already has these local settings; their secret values are ignored and never printed. Trusted installation/operator profiles remain available with workspace mode off. Never expose local-key development mode publicly.

Do not use down --volumes for routine cleanup: PostgreSQL contains user-owned history. Back up before schema/data changes. No cloud job, bucket or hosted service is created by starting the local application.

For source development:

```powershell
npm ci
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock
.\.venv\Scripts\python.exe -m pip install -e './backend[test]'
.\.venv\Scripts\alembic.exe -c backend/alembic.ini upgrade head
.\.venv\Scripts\uvicorn.exe cloudmatch.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

In another terminal run npm run dev. Its development-only rewrite forwards API calls to port 8000. For full local execution coordination, run python -m cloudmatch.execution in the same configured environment. Production builds use npm run build and FastAPI's static directory; there is no separate Node runtime/API proxy.

## Necessary checks

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
npm run typecheck
npm run build
npm audit
$env:PLAYWRIGHT_CHANNEL='chrome'
npm run test:e2e
```

PostgreSQL concurrency/migration checks additionally require CLOUDMATCH_TEST_DATABASE_URL pointing to a disposable database whose name ends in _test. The tests create/drop isolated schemas; never point them at the application database. Browser/provider fixtures stay inside tests and do not seed deployed data or establish live cloud acceptance.

## Setup and operating costs

Start with [the account/program guide](docs/provider-setup.md), then [Google sign-in and Render operations](docs/operations.md). render.yaml is a reviewable **free Render web service + external Neon PostgreSQL** staging blueprint; it has not been applied. It creates no Render database. Keep execution disabled until setup and a bounded live-test budget are approved.

Not allocating a task avoids workload compute launches. Hosting, databases, storage, requests, registry retention, logs and egress can still be billed. The default USD 0.50 per-task compute-exposure policy is not an invoice cap. Free Render sleep is accepted for this initial installation. Dispatch/monitoring pause while asleep; provider-side timeouts and deployed sleep/wake acceptance are required. Neon TLS connections/migrations still need live verification.

[Product and MVP](docs/project.md) · [Architecture and sole project tree](docs/architecture.md) · [Development rules](docs/rules.md) · [Evidence model](docs/signals.md)


Allocation review now supports explicit cost/time/monetary trade-offs, effective structured requirements, feasible service profiles, same-work intact alternatives, JSON workload manifests, operator-declared data economics and opt-in completed-run observations. These are bounded planning contracts, not arbitrary code splitting or verified total-cost predictions. Review and allocation remain separate; new approvals explicitly acknowledge the structured requirement scope. See docs/provider-setup.md for field semantics and IMPLEMENTATION.md for checked implementation items versus external acceptance gates.
