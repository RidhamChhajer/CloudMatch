# CloudMatch implementation status

Updated 2026-11-12. The developer-first coding pass is implemented and locally tested for the bounded support matrix below. Remote deployment and production acceptance are not complete. IMPLEMENTATION.md remains the release-gate authority.

## Phase record

| Phase | Delivered coding/local evidence | Remaining release gate |
| --- | --- | --- |
| 0 — baseline | Verified PostgreSQL/SQLite recovery; preserved AWS history; source/image fingerprints | Maintain backups/version evidence for deployment |
| 1 — identity/accounts/intake | Cryptographic OIDC, personal workspaces, roles, encrypted owned connections, credential renewal, disconnect, scoped assets and quota | Real Google consent/redirect; actual provider IAM/storage/CORS; operating security policy |
| 2 — executable contracts | Immutable developer containers/native DAGs, registered artifact contracts, additive migrations 0015–0017 | Real transport/provider acceptance |
| 3 — analysis/source | Native executable intake, public commit-pinned Dockerfile builds, registered batch/CPU-experiment strategies | Representative company workloads; private repository consent remains unsupported |
| 4 — planning | Real public-price readers, compatible-resource filtering, fair single-cloud baselines, compute-only savings and unknown-cost blockers | Complete transfer/storage/timing evidence and actual bill reconciliation |
| 5 — frontend/approval | Container-first intake, repo build review, masked cloud setup, separate paid confirmations, advanced reconciliation and source-aware result states | Actual deployed login/upload/user acceptance |
| 6 — execution/recovery | Durable intents/leases, scoped adapters, shared build/job capacity, dependencies, cancellation, unknown-outcome reconciliation and cold-start retries | Live failure/termination/sleep-wake acceptance |
| 7 — hosting/operations | Free Render web-only blueprint + external Neon URL, verified-TLS configuration, bounded pools, non-root supervised image and runbooks | Actual Neon TLS/migrations; Render sleep/wake, backups/alerts/rollback |
| 8 — live providers | AWS/GCP/Azure request contracts and native/artifact code paths tested locally | Bounded live acceptance on the actual accounts; no new executor is advertised as live-accepted |
| 9 — pilot | Superseded active paths removed, one architecture/tree, focused tests and local runtime checks | Representative load/soak, complete image/security review, operator ownership and pilot sign-off |

## Supported user journeys

- Sign in through configured Google OIDC. Self-service signup creates an administrator for that verified identity's own personal workspace, never for another user's workspace or the installation.
- Connect AWS/GCP/Azure with explicitly scoped SDK credentials and one reusable execution profile per provider/region. Hosted mode never falls back to installation identities. Secrets are encrypted through maintained Fernet/MultiFernet, bounded, masked/file-based on entry, never returned and never persisted in browser storage.
- Renew credentials for an unchanged configuration even during uncertain work. Resource changes are blocked while work is active. Frozen connection IDs/revisions and fresh definition fingerprints are checked before dispatch; disconnect blocks new dispatch/uploads while retaining access for safe stop/reconciliation. Disconnect does not revoke provider credentials or delete billable resources.
- Submit an immutable Linux/amd64 container image, argument list, CPU/RAM, estimated work and timeout without a mandatory dataset. Native jobs use their configured runtime identity for external inputs/outputs. They remain intact unless a supported workflow/strategy declares independent work.
- Submit a public GitHub Dockerfile repository and full commit SHA for a separately reviewed customer-funded Google Cloud Build. Build preparation starts zero builds. Approved builds run under a configured dedicated customer build identity, publish only to its configured Artifact Registry, and accept the exact expected digest. Building never authorizes workload execution. Private repository consent and arbitrary-language packaging are not implemented.
- Compare compatible destinations and whole-workflow alternatives with equivalent concurrency. Compute-only savings use the lowest-compute eligible single-cloud parallel baseline, including zero/negative/unavailable savings. Full transfer/storage/registry/log costs and provider performance remain unverified. Required unverifiable budgets/deadlines block allocation. Strict residency also blocks native jobs whose external data locations are opaque.
- Explicitly approve one persisted plan. Native AWS uses a bounded PID-1 shell watchdog (image needs /bin/sh and sleep); Google uses an attempt-specific job and native timeout; Azure uses frozen execution overrides and a compatible finite base timeout. Successful native exit does not claim verified external business output or invent an integrated download.
- Registered batch/independent CPU-experiment programs still automatically generate preparation, parallel processing/training, evaluation and integration. Their artifact-v1 worker verifies pinned S3 inputs/outputs and captured private logs. ZIPs remain quarantined; uploaded code never executes on the API.
- Track/cancel/reconcile through project-scoped detail controls. Unknown cloud/build submissions keep capacity and require exact provider ownership evidence; no automatic replacement or execution retry. Queued attempts are transactional outbox records; leases fence dispatch. Missing artifact output fails dependents even after exit zero.

## Verification evidence

- Linux/Python 3.12 image + disposable PostgreSQL 16: **54 passed**, with two existing Starlette/Authlib HTTP-client deprecation warnings. The image does not contain test dependencies; tests are mounted read-only into disposable checks.
- Real batch subprocess outputs: sum 15/count 5. Real two-trial CPU regression/evaluation/integration: reference y=2x+1, winning MSE 0, regularized MSE 11. Injected provider/storage transports are not live multi-cloud evidence.
- PostgreSQL: migration/model agreement, real foreign keys, concurrent storage reservations, duplicate approval, competing coordinators and installation capacity across projects. Credential ownership/encryption/revocation, safe renewal during unknown work, token-endpoint injection rejection and source/commit/image ownership checks are covered.
- Linux native watchdog actually interrupted a long-running program and returned 124. Worker cold-start HTML responses were retried with bounded backoff without reexecuting the program. Provider terminal state is checked before cancellation so an already-finished job does not become stuck on a rejected stop.
- Six Chrome journeys passed against the production-style static image: registered artifact submission/approval/download, needs-information/mobile validation, project draft isolation, native container submission without data, masked workspace account save/disconnect, and repository build review/separate approval/image handoff. The mobile connection overflow was fixed through shared form sizing; no assertion was weakened to hide it.
- Focused PostgreSQL native-contract checks also verify that opaque data locations cannot satisfy a mandatory residency policy. Native parameter settings that would be ignored are rejected; the form only exposes consumed settings for its source type.
- TypeScript, static production build, strict premium UI audit and DESIGN.md lint passed. Existing dependency locks were retained; previous npm/Linux pip audits reported zero known package advisories. This is not a complete OS image scan, application security certification or production load test.
- Local Render image smoke: staging/OIDC/workspace mode, static frontend/API on PORT=10000, migration 0017, matching installed source fingerprint, healthy coordinator and operator-key denial without a login session. Killing the API triggered Supervisor restart while the coordinator survived. This does not prove actual Render sleep/wake or live Google login.
- Final preservation checks compare ordered row hashes with the verified backup: **3 original workloads, 3 allocations and 2 executions** unchanged. Local execution remains disabled. Current version/image metadata is in ignored outputs/local-acceptance.json.

## Deployment preparation and cleanup

render.yaml selects one free Render web service and external Neon PostgreSQL, no Render database and no paid plan. It enables OIDC/personal workspaces, uses separately generated protected secrets, disables auto-deploy and leaves execution off. Settings requires verified Neon TLS; API/coordinator pools are bounded with transaction-pool-compatible driver settings. Actual Neon connection/migration checks wait for authorized account access.

The local app now enables workspace-owned connection mode with a separate ignored encryption secret; original installation configuration/history is retained rather than silently assigned to a customer. Static Next.js is served by FastAPI; Compose uses API/coordinator plus the original database volume. No production Node proxy/server or duplicate backend Dockerfile remains. New connections.py/sources.py and their UI owners are permanent domain modules, not alternate phase implementations.

The original PostgreSQL dump was restored in a network-isolated disposable container and all 11 original tables matched count/ordered row SHA-256. SQLite backup passed integrity/foreign-key checks. Ignored backups contain private data and never enter images/Git. Preserve them and the live database volume; disposable test/runtime containers and temporary local servers are removed after checks.

## Still required before production use

1. Actual Google OAuth consent/client/redirect setup and deployed self-service/role isolation acceptance.
2. Authorized Render + Neon deployment, real TLS/migrations, cold starts/sleep recovery, backup/rollback and alert ownership.
3. Actual restricted account identities, compatible base jobs/runtime roles, registry pulls, and optional versioned S3/CORS/callback acceptance. Creating an account alone is insufficient.
4. Small explicitly reviewed live workloads on AWS/GCP/Azure, independently verified results, termination and remaining bill uncertainty. Earlier AWS whole-job history does not verify the replacement executor.
5. Agreed operating/retention limits, representative load/soak, complete security review and pilot sign-off. There is no guaranteed availability, total-cost saving or hard invoice cap.

No paid job, build, bucket, hosted service or paid AI request was created in this coding pass. No Render/Neon/cloud account was accessed or deployed. Native cloud console logs/external outputs, private repository consent, automatic cloud-definition cleanup, GPU/persistent-service/database executors and universal arbitrary-program splitting are not advertised capabilities. Customer accounts pay their cloud usage; platform hosting/database quotas remain the operator's responsibility.


## Authorized hosted deployment — 2026-11-12

CloudMatch is deployed as one free Docker web service in Singapore at https://cloudmatch.onrender.com, backed by the user's Neon PostgreSQL 18.6 database. Automatic deploys and cloud execution remain disabled. OIDC client credentials, the verified-TLS database URL and distinct generated encryption/session/worker secrets are configured on Render; private operator backups remain under ignored outputs, outside Git and the Docker context.

The first startup rejected missing OIDC credentials as intended. Once the user created the Google Web client, the next startup exposed a database TLS trust-path issue. An actual Linux-image connection verified that explicitly selecting /etc/ssl/certs/ca-certificates.crt fixes it while retaining sslmode=verify-full. Render then applied migration 0017 and reported a healthy coordinator. No sample tasks or customer credentials were seeded, and existing local history was untouched.

Hosted checks passed: frontend HTTP 200, database-backed health, migration 0017, healthy coordinator, anonymous task access denied, operator API-key bypass denied in OIDC mode, Google authorization redirect with exact HTTPS callback and S256 PKCE, and Secure/HttpOnly login-state cookie. Three focused configuration tests passed; existing two dependency deprecation warnings remain. Ignored outputs/hosted-acceptance.json records the checks. A completed user sign-in/token exchange, isolation between real users, Render sleep/wake, restore/alerts and restricted live AWS/GCP/Azure execution still require acceptance; a healthy service alone is not production sign-off.


## Public comparison without accounts and IBM integration — 2026-11-12

Cloud connections are optional for recommendations and required before allocation. Updated onboarding/empty states and public-price single-cloud baselines make this explicit. An API regression submits a native task with zero accounts, returns AWS/Azure/IBM advisory plans and savings, rejects approval for an authorized administrator and confirms no attempts were created. Runtime remains declared rather than provider-benchmarked. GCP pricing still needs operator Catalog API key/SKU configuration; users do not need GCP execution credentials to compare.

IBM Code Engine integration now covers workspace credentials, read-only readiness, immutable reviewed job-run configuration, attempt ownership, provider-confirmed completion, bounded runtime, zero retries, cancellation and public pricing in three regions. Real public catalog reads passed for us-south/eu-de/jp-tok. Comparing a real response exposed an incorrect assumption about catalog type: IBM labels the plan free while publishing paid usage meters. The parser now validates actual meters/units/effective dates, not that label. Decimal GB conversion and full allocated-memory quoting are tested. Conservative IBM planning floors are labelled assumptions. No IBM job was started and no IBM account/billing was configured.

Verification: backend suite 55 passed, 4 PostgreSQL-only checks skipped without a dedicated test database; additional allocated-memory regression passed separately. TypeScript and static production build passed. Browser checks and deployment status are recorded after final verification below. No secrets or historical jobs were removed.

Final checks: six existing Chrome journeys passed; the new IBM masked-key/save/mobile journey passed after fixing its test selector to the actual Cloud provider label. Seven focused IBM/planner checks and sixteen final affected-area checks passed. IBM profile selection now rounds advisory RAM to supported decimal-GB combinations and rejects unsupported CPU/RAM rather than quoting an impossible shape. pip check and changed-source secret scan passed. Windows sandbox initially blocked asyncio socketpair initialization; API tests ran successfully with the approved local-socket permission. PostgreSQL integration and real IBM execution remain untested in this pass. Deployment acceptance passed for commit 5b0ac99 at https://cloudmatch.onrender.com: exact build ID, migration 0017, healthy coordinator, execution disabled, IBM/optional-account frontend content and anonymous task denial. Existing hosted account credentials were preserved. No IBM account or live job was created.


## Allocation-first scope and independent-item planning — 2026-11-13

Product clarification is persisted in docs/project.md and docs/rules.md: decomposition/placement/approval/tracking are the main product; model quality and a model-results product are not required. IMPLEMENTATION.md contains the three-phase implementation and release gates. Existing stack, modules, history, artifact verification and account boundaries are preserved.

Phase A: corrected the authoritative scope and account-free planning journey. Phase B: planner records actual estimated peak concurrency, requested vCPU/GiB-seconds, per-part placement explanation and lowest-compute recommendation. Cost ranking precedes locality; no claim of complete total-cost optimality. Single-stage/sequential plans stop claiming parallelism. Controlled tests show lower elapsed time without lower aggregate compute, plus justified mixed-provider placement with positive compute savings.

Phase C: optional native independent-item contract generates one deterministic executable node per real supplied item. Requires a unique bounded list and explicit developer independence confirmation with one complete {item} argument after the executable. Literal substitution preserves item bytes without constructing shell commands. The entry point still owns semantics and independent side effects; this is not arbitrary source splitting. Existing schema validation/approval/fingerprints/dispatch and providers are reused. New UI uses shared fields and exposes breakdown reason, per-part schedule, estimated concurrency/compute and readiness. Ordinary containers stay intact; existing tasks are not rewritten.

Verification so far: 59 backend tests passed, four PostgreSQL-only tests skipped without an isolated database. TypeScript and static build passed. API regression generated two independent nodes, compared with no submissions, then dispatched two attempts only after approval using injected providers. It rejects missing independence/placeholder, executable substitution, duplicate and oversized item lists. Browser/release results follow after final checks. No billable jobs were run. Live multi-cloud acceptance still requires two configured clouds and explicit workload approval. GCP pricing feed configuration and production operating gates remain open.

Final local gates: all eight Chrome journeys passed, including independent-item validation and generated-part review. Nine final affected API/planner cases passed after correcting sequential labels. Strict shared-UI audit passed with zero findings; final production build passed. Source private-value scan passed. No dependency, migration, alternate implementation tree or model-quality UI was added. Release status is pending deployed version verification.

Release review caught another readiness mismatch: compatible profiles could make a comparison appear allocatable while server execution was disabled. compare_workflow now records the disabled-server blocker and disables allocation in the saved snapshot; the existing approval gate remains intact. Five native API tests passed, including the configured-but-disabled case. The first Render rollout reported the requested commit live but public health and frontend still served the prior version; a clean rebuild was requested and exact-version verification is still required.
