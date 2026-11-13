# CloudMatch architecture

## Fixed product and stack

The authoritative contract is project.md. A user submits a developer container, commit-pinned public Dockerfile repository or registered program. CloudMatch validates the execution contract, generates supported stages, compares public-price placements before connections, then validates selected workspace-owned destinations for execution and waits for explicit approval. Native jobs report confirmed exit; artifact programs additionally return verified integrated output. Unknown arbitrary code is not semantically split or executed on the control plane.

Keep Next.js/React/TypeScript, FastAPI/Pydantic, SQLAlchemy/Alembic, PostgreSQL and official cloud credential/SDK clients. The frontend is a static Next.js export served by FastAPI at the same origin as the API and OIDC callbacks. Node is a build/development dependency, not another production server. There is no custom production reverse proxy or duplicated API.

The durable coordinator is a separate Python process. Docker Compose runs it separately for development. The small Render target uses Supervisor to manage API and coordinator in one service, reducing fixed cost while sharing a failure/scaling domain. This is a bounded installation, not a high-availability deployment. Separate hosts can run the same image/process commands when measured capacity justifies them; no microservice rewrite is needed.

## Data flow

Implemented paths now include native containers, customer-owned Cloud Build for public commit-pinned repositories, and registered artifact workflows. Reuse the current modules/tree; do not introduce another application.

Hosted boundary: Identity → authorized workspace → workspace-owned cloud/storage connection → immutable workload revision → analysis/plan → scoped execution adapter. Connection ownership must be checked on every read, quote, approval, dispatch, reconciliation and artifact request. Never select another customer's credentials through a global provider/region key. Queued attempts retain the approved connection/resource identity; reconnecting cannot silently redirect them. Disconnect blocks new dispatch and retains a safe cancellation/reconciliation procedure for running work.

Provider credentials stay server-side, encrypted through a maintained library or managed secret store, with a separately protected key, audit and revocation. Prefer short-lived delegated provider identities. Application login is not cloud authorization. Customer registries, builds, storage and execution are charged to customer accounts; the shared control plane has its own bounded operating costs.

For free Render, durable database state must survive service sleep and callbacks must tolerate cold starts. Cloud-native execution timeouts must remain effective without the coordinator. Browser activity must not be required for a safe stop. Do not claim uninterrupted scheduling, immediate cancellation or automatic recovery until a deployed sleep/wake acceptance check passes. Hosted requests/coordinator ticks resolve SDK clients and S3 settings per authorized workspace, close them after use and never fall back to installation identities. Legacy installation profiles remain only for trusted local/operator mode.

Objective + inspected data + approved program
→ deterministic analysis / missing-information questions
→ registered batch or independent-experiment strategy
→ validated executable DAG / typed artifact ports
→ hard constraints and real public price evidence
→ per-stage and whole-workflow alternatives
→ explicit user approval of one persisted snapshot
→ durable dispatch intents / exact attempt identities
→ cloud workers / shared private S3 artifacts
→ provider-confirmed completion and verified dependencies
→ integration stage / accepted final output.

Every artifact-v1 input/output uses workspace-owned versioned S3, including stages on the same cloud. Native containers use their own external data contracts and no managed artifact ports. The API reads output bytes for bounded format/checksum verification. Placement does not remove those handoffs. Transfer/storage/verification/request prices and queue waits remain explicit unknowns until evidenced. A required unverifiable total budget or deadline cannot be approved.

## Responsibilities and invariants

- Identity authenticates through Authlib OIDC; database membership separately authorizes project/role access. API keys are development/operator credentials and cannot bypass production project authorization. Self-service signup creates an administrator only for that verified identity’s own personal workspace; existing workspace membership is never inferred.
- Asset uploads bind project, size, checksum, conditional creation, encryption and origin. Country constraints are checked before a signed upload is issued. Stored versions/origins remain pinned. ZIPs stay quarantined; the privileged API never executes uploaded code.
- Program configuration is operator-controlled and uses immutable image digests, explicit stages, resources, limits and optional approved defaults. Ordinary submitters do not choose partition counts or write cloud commands. Business semantics live in the approved container, not guessed/generated code.
- One Task stores the submitted specification and versioned analysis. Each approval references an immutable Plan snapshot. The parts table stores executable nodes; its older CSV fields remain only for historical compatibility. Datasets/models are not copied into database JSON.
- Queued Attempt rows are the transactional dispatch outbox. Approval and output quota reservations commit together with the authorizing actor's audit event. A durable intent and claim token precede each provider submission. Expired submission leases become uncertain; they never cause a blind resubmission.
- Task/project/capacity locks serialize cancellation and active-slot reservations across coordinators and projects. Default limits are two installation-wide active attempts and two per project, further constrained by destination slots. Unknown submissions occupy capacity until reconciled.
- Nodes wait for provider-confirmed successful predecessors and immutable verified artifacts. A callback alone or a zero exit without required artifact output cannot complete an artifact node. Native nodes are explicitly marked and complete on provider-confirmed zero exit without claiming verified external results. Cancellation intent persists across unknown submissions. No automatic cloud-execution retries are authorized.
- Workers run approved commands inside finite cloud containers. They receive only attempt-scoped callbacks and signed artifact URLs. Operator credentials are not passed to program subprocesses. Bounded private console logs are captured/redacted after execution; missing delivery is explicit.
- Public health separates HTTP/database liveness from durable coordinator health and reports installed source fingerprint, build ID and migration version. Project-scoped operations expose queue counts and quotas. Stale coordinator health blocks approval.
- Previous AWS tables/records and permanent migration history are preserved read-only. Obsolete active planners/workers and frontend sample flows are removed as replacements pass checks.

## Sole project structure

Modules exist only for implemented requirements. Do not create a competing phase/v2/old application tree.

```text
cloudmatch/
├── app/                         # Static Next.js route, metadata and canonical theme
├── components/
│   ├── broker-dashboard.tsx     # Intake, generated workflow, comparison, approval, tracking
│   ├── cloud-connections.tsx    # Trusted local/operator profile inspection
│   ├── account-connections.tsx  # Workspace-owned account setup/check/disconnect
│   ├── repository-builds.tsx    # Repository review/build approval and image handoff
│   └── ui/                     # Shared accessible controls and confirmation dialog
├── lib/api.ts                   # Typed same-origin API and session access
├── lib/utils.ts
├── public/                      # Used routing illustration, fonts and licenses
├── backend/
│   ├── cloudmatch/
│   │   ├── main.py             # HTTP routes, bounded bodies and static frontend
│   │   ├── core.py             # Validated settings and domain errors
│   │   ├── connections.py      # Encrypted workspace accounts and scoped SDK/storage lifetime
│   │   ├── sources.py          # Reviewed, commit-pinned customer Cloud Build lifecycle
│   │   ├── identity.py         # OIDC sessions, roles and operator provisioning
│   │   ├── assets.py           # Private versioned assets, inspection and quota/deletion
│   │   ├── schemas.py          # Submission, executable DAG and artifact contracts
│   │   ├── database.py         # ORM, sessions, durable state and coordinator health
│   │   ├── analysis.py         # Evidence, program selection and missing information
│   │   ├── decomposition.py    # Registered batch/experiment strategies
│   │   ├── planner.py          # Per-stage placements and whole-DAG estimates
│   │   ├── service.py          # Scoped application operations and immutable approval
│   │   ├── execution.py        # Durable coordinator, dispatch, recovery and cancellation
│   │   ├── worker.py           # Artifact protocol and approved container program runner
│   │   ├── providers.py        # AWS adapter and provider registry
│   │   ├── cloud_jobs.py       # GCP/Azure job clients and ownership proof
│   │   ├── operations.py       # Read-only provider definition/readiness checks
│   │   ├── signals.py          # Persistent real-price cache and provenance
│   │   ├── pricing.py          # Strict public meter readers
│   │   ├── processing.py       # Safe export of preserved historical results only
│   │   └── release.py          # Installed Python source fingerprint
│   ├── migrations/             # Permanent schema history; preserve user records
│   ├── tests/                  # Risk-focused contracts, lifecycle and integration checks
│   ├── Worker.Dockerfile       # Finite worker base; actual programs extend this image
│   ├── requirements.lock       # Pinned runtime/provider/deployment dependencies
│   ├── pyproject.toml
│   └── alembic.ini
├── config/
│   ├── programs.yaml           # Actual operator-approved programs; empty until configured
│   └── provider_catalog.yaml   # Supported provider/region/country identities
├── tests/e2e/broker.spec.ts
├── docs/                       # Product, architecture, rules, setup, operations, progress
├── IMPLEMENTATION.md            # Phase gates and production release checklist
├── DESIGN.md / UX-CONTRACT.md / premium-ui.json
├── Dockerfile                  # Cached frontend build, API and small Render targets
├── supervisord.conf             # Existing process manager; no homemade process supervisor
├── render.yaml                  # Free Render web + external Neon staging; not auto-provisioned
├── compose.yaml / compose.aws.yaml
├── next.config.ts / package.json / package-lock.json
└── README.md / .env.example / used tool configuration
```

## Production release boundary

Local tests, SDK stubs and a readable job definition do not establish live provider acceptance, total-cost accuracy, operational SLOs or production readiness. IMPLEMENTATION.md defines the gates; progress.md records evidence and remaining work. Paid deployment/live tests require concrete reviewed resources and budget. Hosting/storage/requests/egress may be billed even when no workflow is allocated.


## Public recommendations and IBM provider

Analysis and comparison do not require customer cloud credentials. SignalService reads public catalog prices; planners use declared resource/runtime inputs and keep execution readiness separate. Fresh-priced advisory single-cloud baselines support estimated compute savings without connected accounts. Approval rechecks compatible workspace-owned profiles, exact fingerprints and other allocation gates. Unconnected comparisons cannot enqueue attempts. GCP's public Catalog API still requires an operator catalog key and regional SKU configuration; this is separate from customer execution accounts. Missing/stale rates are excluded, never fabricated.

IBM Code Engine uses the same provider boundary in cloud_jobs.py, workspace credential encryption in connections.py and existing approval/coordinator lifecycle. The official IBM SDK supplies IAM and API serialization; job runs copy the reviewed base configuration with fixed attempt identity, single-instance task mode, zero retries and bounded timeout. Catalog memory GB is converted to GiB; actual allocated base memory is quoted. Only us-south, eu-de and jp-tok are initially supported. Native CPU execution and SDK contracts are implemented; live acceptance is pending. No new service, table or alternate project tree is introduced.


## Independent-item allocation contract

ContainerJob optionally carries up to 32 unique independent_items and explicit independence confirmation. analysis.py substitutes each item into exactly one complete {item} command argument after the executable, producing deterministic native WorkflowNodes. Item strings are literal arguments, not generated shell fragments. The developer's entry point owns item semantics, independent side effects and data access; unknown code is not inspected/executed to infer safety. Ordinary containers remain single nodes. Nodes reuse the existing pricing/planner, immutable approval, attempt dispatch and native provider adapters; no new persistence layer or schema migration.

planner.py records estimated peak overlapping workers and requested CPU/RAM-time including declared startup. Aggregate compute does not decrease merely because execution overlaps. Lowest-compute ranking and schedule explanations remain distinct from execution readiness and unknown total costs. Existing JSON snapshots stay readable; no history is rewritten.


## Review-driven planning extensions

Existing schemas.py owns optimization, same-work alternative, external-data/tariff and profile-reference contracts plus typed API responses. Existing service.py resolves workspace ownership, creates primary/intact alternatives, groups exclusions and binds allocated resources and timing evidence to approval fingerprints. Existing planner.py handles cost/time/explicit monetary trade-off, comparable declared-data economics, modeled deadline/cap diagnostics and requested/allocated footprints. Execution selects the persisted variant's graph and requires explicit structured-requirement review acknowledgement; immutable history is retained. No new service, database table, credential path or alternate engine is introduced.

Tariffs and native source locations are operator assertions, never promoted to verified billing/residency. Unknown/stale prices remain unknown; total budgets remain unverified with missing charges. Data-aware ranking applies only when alternatives have comparable declared coverage. The source-local break-even is a compute-saving allowance per modeled GiB, not an actual tariff. Data bindings are bounded to 512 per comparison.

Optional observations reference completed provider-confirmed native attempts through project-scoped access. Exact executable, runtime/worker, allocation and declared-data context must match. Median/range uses observed elapsed including coordinator polling overhead; missing or old context falls back to declared estimates. Task data and completed histories are never rewritten for profiling. JSON manifests use TaskSubmission validation and cannot run import/build scripts. Public status and OpenAPI documentation do not alter runtime authorization.
