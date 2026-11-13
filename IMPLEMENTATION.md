# CloudMatch — production implementation and release plan

Status: bounded implementation and local acceptance recorded; production release gates remain open. Updated 2026-11-12.

Current evidence is in docs/progress.md. The bounded task/asset/DAG/planner/worker/coordinator/UI implementation is present. No phase is called production-complete solely from local tests. Real identity/storage/provider acceptance, complete cost evidence, hosting/restore/alert checks and pilot sign-off still apply.

Deployment/cost decision: the user accepts free Render sleep for the initial hosted installation, using Google OIDC after client configuration. The blueprint now selects a free Render web service and external Neon PostgreSQL, with no Render database. It remains unapplied; actual Neon TLS/migrations and Render sleep/wake acceptance are pending. Keep paid execution/builds and external paid AI disabled until explicitly approved; do not provision paid services as a side effect. Analysis/comparison starts no workload compute, but hosting, databases, storage, requests and transfer have their own allowances/costs. User acceptance of sleep does not waive authentication, tenant isolation, recoverability or truthful availability claims.

## 1. Product contract

CloudMatch accepts one business task with its executable/data assets and requirements, automatically identifies valid parts and dependencies, compares destinations per part and for the whole workflow, recommends an allocation, waits for the user's decision, executes only the approved plan and returns verified integrated outputs.

**Submit → inspect and understand → decompose → compare → recommend → user approves → execute → integrate and monitor.**

This is real software handling real credentials, data, workloads and costs. No simulated deployment, random live metrics, fake success or preloaded sample work is part of the production product. Test fixtures remain isolated in automated tests.

Broad workload coverage is an expansion goal. Production readiness is assessed for explicitly supported workload families and deployment environments, not an untestable promise to split any arbitrary company application. A natural-language request can begin analysis, but cannot replace missing code, data, models or executable semantics.

## 2. Initial production release and boundaries

### Users and deployment model

- Updated hosted target: individual users and shared workspaces with their own AWS/GCP/Azure/IBM connections and direct provider billing. Trusted local/operator mode and the new workspace-owned hosted path are locally tested; public multi-customer production hosting still requires deployment/tenant acceptance.
- Roles: administrator connects cloud accounts and manages policies; submitter creates tasks; approver authorizes paid execution; viewer reads permitted tasks/results. Roles may be combined only through explicit grants.
- Public multi-customer access is a release gate. Do not host unrelated companies until tenant isolation is implemented and verified across API, database, artifacts, background work and cloud identities.
- Reusable execution integrations are configured once by an operator. Task submitters are not asked to build cloud definitions, manually choose shard counts or write provider commands for each task.

### Proposed launch workload coverage

The implemented developer entry points are immutable finite containers, explicit native workflows and public commit-pinned Dockerfile builds through customer Google Cloud Build. Containers run intact without invented semantic splitting. The following registered workload families additionally generate structured artifact workflows; broader families can be added without replacing the generic task contract.

Use a generic task/workflow contract with two production validation families:

1. Batch processing/inference: inspect inputs, prepare them, process independent batches using an approved executable/model, then integrate outputs.
2. Independent ML experiment campaigns: shared preparation, separate training configurations/trials, evaluation and a combined comparison/report using approved code/configuration. Start with CPU-compatible workloads; GPUs need an actual supported executor and separate live acceptance.

These are initial execution capabilities, not separate products or a permanent image/CSV-only identity. A custom workflow bundle can declare existing logical executable stages and artifact contracts; CloudMatch validates them and automatically chooses applicable partitioning and allocation. Ordinary submitters use supported objectives/assets rather than authoring a DAG.

Explicitly excluded from the first production claim: automatic semantic splitting of unknown arbitrary programs; generating and executing unreviewed application code; splitting one tightly synchronized model across unrelated clouds; managed database migration; persistent web/streaming-service deployment without dedicated executors; arbitrary live process migration; unlimited scale; and guaranteed cost or CPU reductions.

A task that is unsupported, incomplete or unsafe receives an actionable needs-information/unsupported result. It must not receive an invented runnable plan.

## 3. Keep the current stack and reuse verified code

Keep Next.js/React/TypeScript (static export served by FastAPI), FastAPI/Pydantic, SQLAlchemy/Alembic, PostgreSQL and existing provider authentication/price clients. Keep the selected UI theme and used primitives. The sole project structure remains in docs/architecture.md; this file does not create a competing tree.

Reuse and strengthen persisted plan approval, attempt records, scoped worker access, result confirmation, cancellation and uncertainty protections. Replace the public CSV-only intake, record-specific parent/part contracts and homogeneous independent-part planning. Retain processing code only where an actual supported strategy uses it.

Production additions are justified by current requirements:

- Private durable object storage for input/model/output artifacts; PostgreSQL holds metadata, hashes, state and audit events instead of large dataset records.
- Standards-based OIDC authentication through a maintained integration, with server-side project/role authorization. No homemade identity or token-validation framework.
- A separate coordinator/worker process from the HTTP API, using durable PostgreSQL job records/outbox, atomic claims, leases and fencing. This is still one modular application/package, not a microservice rewrite.
- Managed PostgreSQL with backups, secure networking, TLS and secrets management for the production deployment. Docker Compose remains the development environment.
- Reproducible infrastructure/deployment definitions and immutable release images.

Do not add Kubernetes, Redis, Celery, a service mesh or a custom distributed workflow framework by default. Use standard-library graph algorithms, existing ORM/database primitives and official provider libraries where sufficient. If an existing maintained workflow engine becomes necessary, evaluate it against actual recovery/concurrency requirements before choosing it; do not run it alongside a competing custom engine.

## 4. Non-negotiable invariants

1. Upload, inspection, classification, decomposition, comparison and a dismissed confirmation start zero paid workload executions.
2. Optional external paid AI analysis/profiling needs separately disclosed authorization and its own budget. It never inherits permission to launch the main workload.
3. Execution uses a persisted, approved version of the executable graph, assets, images, destinations, resource requests, estimate scope and retry policy. Material changes invalidate approval.
4. Hard capability, project, data-location, permission and budget-policy requirements cannot be bypassed by scores, model suggestions or fallback data.
5. Every physical provider submission has a durable attempt identity recorded before the call. Unknown responses require reconciliation, not a blind retry.
6. Exactly-once execution across networks is not promised. Duplicate calls/callbacks are handled idempotently; one accepted output per logical node is committed. Business side effects need an explicit idempotency contract.
7. Nodes run only after required predecessor artifacts are verified. Failed prerequisites cannot release dependent work or create a falsely successful parent.
8. Cancellation fences queued dispatch, requests stops for active jobs and waits for provider confirmation. It cannot erase already incurred charges.
9. Estimates, observations, actual bills, assumptions and missing measurements have distinct provenance. A fit score is not statistical confidence or proof of savings.
10. Existing user-owned AWS records and permanent migration history survive replacement. No phase/v2/old implementation trees or production demo data remain.

## 5. Architecture and data contracts

### Core durable entities

Organization/deployment and project membership; task/assets; versioned analysis facts; executable workflow nodes/edges; artifact references and checksums; candidate estimates and evidence; immutable allocation plans and approval events; physical attempts; committed node outputs; audit events; durable coordinator jobs/outbox.

Every relevant record and artifact has project ownership, version, timestamps and retention policy. IDs are not authorization. Tasks reference approved container image digests and input/model versions. Plans retain pricing/time evidence and expiration. Historical data stays distinguishable from new workflow executions.

### Artifact flow

Authorized direct/multipart upload to private storage → quarantine/validation → immutable asset metadata → scoped worker input access → attempt-specific output location → checksum/schema/completeness verification → atomic logical output commit → dependent-node release → final result manifest/download.

Workers receive short-lived, narrowly scoped artifact access or attempt-bound credentials; never the operator API key. Cross-cloud data movement must obey permitted storage/processing locations and appear in the plan. Artifact links, credentials and sensitive file contents are redacted from ordinary logs. Retention, deletion, incomplete uploads and abandoned attempt outputs have explicit cleanup jobs.

### Task lifecycle

Received → inspecting → needs_information / unsupported / ready_to_plan → plan_ready → approved → queued → running → succeeded / failed / cancelling / cancelled / needs_attention.

Each node and attempt has a separate state machine. All important transitions are guarded, durable and auditable. Replanning unstarted work is a new plan/approval, not rewriting the existing snapshot.

## 6. Phased implementation with exit gates

### Next implementation sequence — latest user decisions

Hosting choice accepted: free Render web service plus external Neon PostgreSQL. No Render database will be provisioned. Deployment/account access waits for the user’s explicit instruction. Keep the same Docker runtime and verify Neon TLS/migrations, bounded connection pools and sleep/wake behavior.

Coding order: (1) workspace connection persistence/authorization/credential routing and signup; (2) native container workflow intake/execution plus safe repository build flow; (3) corresponding frontend and savings explanations; (4) free deployment configuration, lifecycle recovery checks and final acceptance. Preserve the existing schema/history and evolve current modules in place.

These changes extend the existing phases/modules in place. The previous local acceptance remains valid only for its old bounded scope.

1. Extend phase 1: self-service sign-in/workspace provisioning, connection lifecycle, encrypted server-side credentials or delegated identities, and customer-owned storage. Replace global account selection. Test cross-workspace denial, credential expiry/revocation and disconnect with active attempts before progressing.
2. Extend phases 2–3: developer intake beginning with immutable container references, explicit command/resources/input/output settings and optional storage references. Keep existing registered programs as one route. Add repository import only with pinned commits, safe metadata inspection and separately approved isolated builds; no arbitrary fetch URLs or API-host code execution. Test a real container job, supported decomposition, an indivisible job and unresolved/unsupported work.
3. Extend phases 4–5: connection-specific availability/prices, portable execution packaging instead of manual per-task provider definitions, and a guided developer review. Include build/registry/storage/network costs or clearly mark unknowns. Savings = comparable single-cloud estimate minus suggested estimate; percentages require a positive comparable baseline. Estimated savings and measured/billed costs remain separate.
4. Extend phase 6: resolve all workers/artifacts through approved workspace-owned connections. Preserve uncertainty, idempotency and cancellation protections. Limit dynamic provisioning to explicitly approved, tagged resources with ownership-safe cleanup. Test concurrent users using different accounts on the same provider/region.
5. Extend phase 7: prepare a free Render deployment profile without removing authentication or persistence safeguards. Explicitly handle sleep/wake, cold-start callbacks, stale coordinator and provider-native runtime limits. Use the selected external Neon PostgreSQL with verified TLS and bounded pools; no Render database is provisioned. Do not migrate existing user data implicitly or enable a paid plan.
6. Repeat phases 8–9 for the new scope: bounded live AWS/GCP/Azure acceptance, real developer submissions, bill/estimate reconciliation, sleep/wake recovery and tenant security review. Keep unverified services unavailable. No public production launch based solely on prior tests.

### Phase 0 — establish the baseline and release contract

Deliver:
- Reconcile docs with verified source and running image versions; record the existing source/container mismatch rather than assume the website contains the latest code.
- Record the supported task/submission contracts, initial workload capabilities, primary deployment model and explicit exclusions above.
- Preserve the current database/history; take and test a recoverable baseline backup before forward schema/data changes.
- Define production build IDs, dependency locking and environment separation. Replace outdated completion claims with an evidence ledger.

Gate: one agreed product contract; current data recoverable; clear distinction between implemented code, running version and unverified live capability. No paid run is needed for this phase.

### Phase 1 — identity, project access and secure intake

Deliver:
- OIDC sign-in, sessions, project-scoped administrator/submitter/approver/viewer authorization, audit events, API credentials for approved integrations and key rotation/revocation.
- A production configuration validator that fails closed for missing auth, weak secrets, development credentials, insecure callback configuration and forbidden sample sources.
- Private object storage, signed scoped uploads/downloads, upload quotas, checksum tracking and lifecycle/retention rules.
- File type/content allowlists, bounded archive extraction, path traversal/symlink/zip-bomb defenses, scanning/quarantine and a sandboxed inspection boundary. Do not trust filename extensions or execute uploaded code on the API host.
- Storage/queue/resource quotas and rate limits by project; protect cost-bearing and data-export endpoints.

Gate: unauthorized users cannot read/approve/cancel/download another project's work; hostile upload cases fail safely; sensitive data/secrets do not appear in responses/logs; administrators can revoke access without redeploying.

### Phase 2 — generic executable workflow and artifact contracts

Deliver:
- General task intake and asset references; executable nodes, dependency edges, resources, required capabilities, policy bindings, input/output schemas and integration contracts.
- Forward Alembic migrations and bounded compatibility conversion for existing records; historical AWS data remains read-only and readable.
- DAG validation with cycle/missing-input/missing-executable detection and explicit unsupported capability status.
- Reusable worker protocol supporting approved node operations and artifact manifests, isolated from operator credentials and other projects.

Gate: a graph with parallel and sequential stages validates; invalid graphs never reach approval; schema upgrades preserve history; large artifacts no longer need to pass through database JSON or ordinary API responses.

### Phase 3 — automatic task analysis and supported decomposition

Deliver:
- Safe inspection of supported task bundles/assets/models and deterministic capability facts with sources/uncertainty.
- Task and stage classification using supported metadata/rules. Optional AI assistance produces schema-constrained proposals only; validate outputs against real executables/capabilities and treat source/document instructions as untrusted data.
- Registered decomposition strategies for the two launch families. Detect dependencies, select batch sizes/parallelism within bounded limits and provide a tested final integration step automatically.
- A plain needs-information flow for missing programs/models/data; a clear unsupported explanation for unsafe/unrecognized tasks.
- Versioned analyzer/strategy decisions so results are reproducible and reviewable.

Gate: realistic tasks in each launch family become executable workflows without manual shard counts/provider commands. An inseparable task remains intact, an unsupported task is not fabricated, and integrated local results match independently checked references.

### Phase 4 — real evidence and per-part/whole-workflow planning

Deliver:
- Separate public capability/price evidence from account-specific availability, permissions and verified execution support. Advisory comparisons can precede account connection; allocation cannot bypass execution-readiness gates.
- Per-node hard filtering, task-specific priorities, normalized explanations and rejection reasons. Never score a required unsupported feature into eligibility.
- Workload timing evidence or clearly labeled calibrated estimates, resource matching, startup/billing floors, data transfer/storage, artifact locality, retry exposure and quote expiry.
- Whole-DAG cost/runtime planning that considers the critical path, concurrency and co-location, alongside node-level alternatives. A bounded deterministic heuristic is acceptable when honestly labeled.
- Fair baselines: eligible single-cloud parallel execution under comparable resource limits, not only a single slow worker. Allow the best valid recommendation to remain on one cloud when distribution is worse.
- Include lower/expected/upper estimate assumptions where supported; surface unknown costs. Do not pretend an unverifiable total-budget constraint has passed.

Gate: plans are deterministic for identical evidence, meet hard constraints, use compatible executors and expose their trade-offs. Transfer-sensitive work can remain together. No random metrics or sample fallback enables production allocation.

### Phase 5 — automation-first UI and explicit approval

Deliver:
- One task submission: objective + files/code/workflow/model references + budget/deadline/location requirements. Ask only for necessary unresolved information.
- Automatic analysis states, generated dependency graph, node details, recommended cloud/service per part, alternatives, evidence and whole-task baseline comparison.
- Review/adjust/recompare/decline; approval freezes a particular executable plan and discloses cost scope, uncertainty and retry allowance.
- No manual CSV operations/partition counts or raw cloud commands in the primary experience. Keep useful advanced inspection and one-time cloud setup separate.
- Accessible errors, keyboard/focus behavior, unsaved-input protection, bounded lists, stable URLs and responsive layouts using the retained theme/primitives.

Gate: an ordinary user submits a supported job without designing its decomposition. Declining/dismissing leads to zero provider submissions. Duplicate approval is safe; expired/changed plans require review. Browser journeys cover the real API contract, not fabricated production success.

### Phase 6 — durable execution, recovery and cost controls

Deliver:
- Move orchestration out of the web process into a durable coordinator using transactional jobs/outbox, atomic database claims, leases/fencing, heartbeats and dependency scheduling.
- Revalidate approval/readiness before dispatch; record submission intent and provider idempotency/tracking metadata. Serialize cost/concurrency reservations across competing coordinators.
- Use existing AWS/GCP/Azure clients with scoped workload identities and approved resource/image shapes. Disable hidden provider retries when the coordinator owns retry policy.
- Verified artifact handoff, accepted-output commits, downstream blocking, safe known-failure retries, uncertain-submission reconciliation and graceful shutdown/restart recovery.
- Project/task concurrency and resource limits, bounded attempt lifetimes, retry/transfer allowances, spend estimates/reservations and stop-new-work controls. A stop request is best effort and cannot guarantee an exact invoice cap.
- Cancellation across queued, dispatching, running and uncertain attempts without releasing duplicate replacements or deleting audit evidence.

Gate: process death, duplicate events, concurrent approvals/coordinators, lease loss, timeouts and failed/uncertain providers do not create unapproved jobs or false success. Killing the API does not lose the workflow. Accepted outputs contribute once. Test workload side effects under their explicit idempotency contract.

### Phase 7 — production deployment, observability and recovery operations

Deliver:
- Separate development/staging/production; TLS, private managed PostgreSQL, encrypted private artifact storage, secret manager, non-root/patched images, scoped network rules and provider identities.
- Reproducible deployment definitions, pinned/locked dependencies and immutable images with build IDs. CI promotes the tested artifact; deployed versions are inspectable and cannot silently drift from source.
- Structured/redacted logs, request/task/node/attempt correlation, metrics/traces, actionable alerts, operator dashboards and audit retention.
- Monitor API availability, scheduling lag, oldest queued work, callback failures, uncertain submissions, provider error rates, artifact integrity failures, spend anomalies and orphaned cloud resources.
- Backups/PITR where supported, object-version/retention policy, tested isolated restore and database/image rollback procedures. Reconcile existing cloud jobs after restore before permitting new dispatch.
- Runbooks for expired credentials, provider outage/quota rejection, missing artifacts, leaked credentials, stuck cancellation, exhausted estimates, database outage and orphan cleanup.

Gate: staged deployment uses only production-safe configuration; alerts reach an owner; a restore and rollback are exercised; no backup/restore drill silently launches paid duplicates. Source, image and migration versions are recorded together.

### Phase 8 — real provider and end-to-end acceptance

Deliver:
- Verify each advertised executor with real account permissions, registry pulls, callback/artifact reachability, resource combinations, logs and provider-confirmed termination.
- Run a bounded complete workflow on at least two distinct cloud providers after explicit live-test budget approval. Verify the final integrated output independently.
- Exercise a known failed node, a transient fault, cancellation, API/coordinator restart and a changed-price/expired-plan rejection in staging without uncontrolled retries.
- Measure real completion time/resource usage and available bill information against a comparable single-cloud baseline. Report non-savings honestly.
- Third-provider support is labeled unverified/unavailable until its own acceptance passes. Neither an SDK stub nor earlier AWS whole-job history verifies a new workflow executor.

Gate: evidence identifies actual task/node/attempt/provider IDs, input/image versions, outputs/checksums, cleanup and any remaining bill uncertainty. No production claim relies on synthetic metrics or screenshots of mocked responses.

### Phase 9 — bounded production pilot and release sign-off

Deliver:
- Run a limited company-controlled pilot with representative datasets, agreed operating limits and an operator/support owner.
- Complete focused authorization/upload/isolation checks, dependency/image scanning, reliability scenarios and load/soak checks against the declared capacity envelope.
- Close critical/high security/reliability defects; document any accepted lower-severity limits and recovery procedures.
- Replace/remove superseded product code, unused dependencies/assets/config and temporary compatibility paths. Keep one authoritative application and documentation set.
- Publish the tested support matrix, operational limits, retention policy, cost caveats and incident procedures.

Gate: every release item in section 9 has evidence. Production readiness is signed off for the supported scope/environment, never inferred from “all tests pass”.

## 7. Proposed measurable launch targets

These are provisional acceptance targets to validate in staging, not current capabilities or customer promises. Record measured results and adjust explicitly before launch.

- Control-plane availability target: 99.9% monthly for authenticated API operations, with the measurement boundary and provider-dependency behavior documented.
- API read latency target: p95 under one second for bounded task/status/list requests under the agreed load; long analysis/plan/execution work is asynchronous.
- Default validation envelope: 20 active parent workflows, up to 100 nodes per workflow and 20 total active cloud attempts per installation. These are configurable tested limits, not unlimited enterprise scale.
- Metadata recovery targets: RPO at most 15 minutes and RTO at most 60 minutes, subject to a successful restore drill. Artifact recovery must satisfy the workflow's declared retention/integrity contract too.
- Security/approval targets: zero successful unauthorized project accesses in the defined tests; zero paid workload starts before approval; zero duplicate accepted logical outputs.
- Correctness target: all supported workflow outputs match independent reference results within each workflow's declared numerical tolerances; failed/missing predecessor outputs never produce parent success.
- Cost integrity: estimates identify included/excluded costs, timing evidence and uncertainty; no guaranteed savings, aggregate-compute reduction or hard invoice cap is advertised without enforcement/evidence.

## 8. Necessary testing, without a bloated suite

Use a compact risk-focused set: pure graph/decomposition/merge tests; planner constraint/baseline tests; real PostgreSQL transaction/concurrency tests; official SDK/HTTP contract tests; upload/auth/project/artifact isolation tests; API lifecycle and recovery tests; a few browser journeys; real provider acceptance; representative load and restore drills.

Essential scenarios: cycles/missing artifacts, one node failing before dependents, unsplittable/unsupported work, unknown prices, unfair baseline avoidance, zero-start decline, duplicate approval/callbacks, concurrent cost reservations, lease loss, accepted submission with lost response, restart mid-dispatch, late callbacks, cancellation during submission, corrupt/missing artifacts and revoked access.

Mocks are appropriate inside tests, never as deployed behavior or evidence of live execution. Fix underlying defects rather than weaken tests. Run affected checks after a fix and full release checks at integration gates; avoid thousands of repetitive tests that merely mirror code.

## 9. Production release evidence checklist

- [x] Supported task families and explicit unsupported boundaries published.
- [ ] Safe task intake, automatic valid decomposition and final integration verified.
- [ ] Per-node and whole-workflow recommendations use real evidence and fair baselines.
- [ ] User decline/approval/version-change behavior proven.
- [ ] Identity, project authorization, scoped artifacts and cloud permissions verified.
- [ ] Durable recovery/concurrency/idempotency and cancellation gates pass.
- [ ] At least two real cloud executors accepted; unverified executors cannot be advertised as ready.
- [ ] Artifact integrity/retention/deletion and metadata migration/restore tested.
- [ ] Tested images/dependencies/configuration match deployed build IDs.
- [ ] Alerts, runbooks, cost controls, recovery drills and operating ownership exist.
- [ ] Declared capacity/SLO targets measured in staging/pilot.
- [ ] No unresolved critical/high release-blocking defects or production mock paths.
- [x] Existing user history preserved and obsolete active implementations removed.
- [ ] Final environment-specific sign-off recorded in docs/progress.md.

## 10. Current gaps and external prerequisites

Current source implements registered batch and independent CPU-experiment workflows, generic task/artifact/DAG contracts, scoped OIDC access, real-price planning, durable execution and the replacement frontend. Local PostgreSQL, actual program subprocesses, browser journeys and Linux image checks are recorded in docs/progress.md. These checks establish bounded local behavior, not live provider acceptance or production readiness. Full transfer/storage timing and pricing, deployed identity/storage/permissions, operational alerts, staged recovery/load evidence and pilot sign-off remain open.

Required external inputs before relevant gates: two usable cloud accounts with billing/permissions/quotas; approved worker images and representative datasets/models/code; primary hosting/storage region and data policies; public HTTPS/DNS; identity provider configuration; secret management; alert destination and operator; a live-test spending allowance. A third account is needed before claiming all three providers verified.

Implementation that does not depend on these inputs can proceed. Missing accounts prevent live acceptance, not honest integration coding. Do not fabricate success, silently enable charges or mark the release complete because a prerequisite is unavailable.

## 11. Standards informing the gates

- AWS Well-Architected, idempotent mutating operations: https://docs.aws.amazon.com/wellarchitected/latest/framework/rel_prevent_interaction_failure_idempotent.html
- Microsoft Well-Architected, transient faults and bounded safe retries: https://learn.microsoft.com/en-us/azure/well-architected/reliability/handle-transient-faults
- OWASP File Upload Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
- AWS SaaS tenant isolation (required before any shared multi-tenant offering): https://docs.aws.amazon.com/whitepapers/latest/saas-architecture-fundamentals/tenant-isolation.html
- Google Cloud reliability framework: https://docs.cloud.google.com/architecture/framework/reliability

These sources inform engineering controls. They do not certify CloudMatch, guarantee its availability or replace the release evidence above.


## Account-free recommendations and IBM extension

Public-price analysis/comparison is available before customer cloud setup. Keep advisory single-cloud estimates and execution readiness separate; connect profiles and recompare before allocating. No source build runs during comparison. IBM Code Engine uses the existing provider lifecycle and official SDK in three supported regions, with supported resource profiles, frozen standalone runs and account-scoped credentials. Implementation/fixture gates pass; IBM live create/status/cancel acceptance remains pending and is not replaced by local tests. See docs/provider-setup.md and docs/progress.md for setup and evidence.


## Allocation-first implementation — 2026-11-13

This plan refines the current implementation in place. No new stack, alternate app, phase directories or removal of historical jobs.

### Phase A — fixed product contract
- Main user output: executable parts/dependencies, per-part destinations/reasons, cost-only savings with fair baselines, concurrency, aggregate compute and allocation blockers.
- No ML model-quality dashboard. Retain existing dependency artifact verification and operational logs.
- Acceptance: docs/project.md and docs/rules.md agree; planning does not require connected accounts; runtime and total-compute claims remain qualified.

### Phase B — decision evidence
- Extend the existing planner snapshots with workload compute footprint, actual scheduled peak concurrency and placement reasons.
- Rank recommendations by estimated compute cost, then estimated elapsed time. Show when the recommendation uses one cloud; do not force multi-cloud distribution or imply a measured speed advantage.
- Replace misleading single-stage parallel titles. Existing snapshots remain readable through optional frontend fields.
- Acceptance: single-stage plan never claims parallel work; dependencies prevent overlap; mixed-resource case selects multiple providers only when their rates justify it. Exact CPU/RAM-second arithmetic and baseline comparisons are covered.

### Phase C — safe independent-item decomposition and review
- Extend the existing native container contract with bounded independent work-item identifiers. Developer explicitly declares independence and places {item} as a complete command argument after the executable. Substitute one literal argument, never evaluate item text as shell/code.
- Generate one native node per real item automatically, with deterministic identities, no invented tasks or manual shard counts. Keep ordinary containers unchanged. Reject unsafe/incomplete/oversized contracts before planning.
- Use existing form primitives for optional item input. Display decomposition reason, dependencies, estimated start/finish per part, peak concurrency, aggregate compute and readiness. Expose the actual command in advanced details.
- Acceptance: API decomposition, literal argument preservation, validation failures, no cloud submissions during comparison, approval gates and browser submission/review. Run affected backend tests, typecheck, production build and a small browser journey. Live multi-cloud acceptance requires two authorized accounts and approval for that workload; do not fabricate it.

### Release gate
Preserve history/secrets, no migration needed for JSON specifications/snapshots, verify existing tests, record outcomes/limits in docs/progress.md. Publishing must keep execution disabled unless separately authorized. GCP catalog configuration, production sleep/recovery and real multi-cloud runs remain independent open gates.


## Review-driven change backlog — 2026-11-13

Status: **F01–F18 and F20 implemented locally; F19 coverage/UI implemented with GCP operator configuration pending; F21 local PostgreSQL gates passed, live production gates pending**. This is the authoritative follow-up to the 15-agent comparison-only review in outputs/review-15/CloudMatch-15-agent-review.md. It supplements the delivered allocation-first phases above; it does not mark them production-accepted. Ratings are subjective and audit-environment limitations are not production defects. No model-quality dashboard or business-result product is required.

Implement the phases in order, fixing causes and running focused checks before proceeding. Keep the current stack, provider boundaries, planner, schemas and shared UI; replace superseded behavior in place. Preserve history, account isolation, approval gates and honest zero-savings outcomes. No paid job or account setup is authorized by this backlog.

### Phase 1 — planning correctness (highest priority)

- [x] **F01 — Validate service CPU/RAM profiles before ranking.** Confirm current provider documentation and distinguish exact requirements from minimums. Reject unsupported configurations or explicitly select a supported larger allocation when permitted. Show requested versus allocated resources. Carry the selected profile through price calculation, plan fingerprints, approval revalidation, executable resources and adapters; a display-only correction is incomplete. Evidence: R12, R09. Owners: schemas.py, signals.py, service.py, provider adapters, planner.py. Acceptance: the reproduced 0.3 CPU/3.7 GiB and 32 CPU/256 GiB requests never receive an impossible exact-service quote; rounded profiles are priced and executed consistently, without executing jobs in tests.
- [x] **F02 — Enforce estimate/timeout consistency for every workflow node.** Reuse validation across intact containers and submitted/generated nodes. Reject or identify the precise conflicting node before comparison. Evidence: R06. Owner: schemas.py and analysis.py. Acceptance: a 900-second estimate with a 60-second node timeout fails clearly; valid mixed-stage workflows remain accepted.
- [x] **F03 — Report known modeled deadline violations.** Track deadline, modeled finish and slack separately from unknown transfer/queue/performance factors. A modeled miss must not disappear behind unverifiable; a modeled fit must not become a guarantee. Evidence: R01, R04, R06. Owner: planner.py and review UI. Acceptance: 1,200 modeled seconds against a 480-second requirement shows a 720-second modeled miss plus uncertainty.
- [x] **F04 — Explain every excluded destination/profile.** Preserve missing-price, impossible-shape, country-policy and incompatible-executor reasons. Stop silently dropping IBM profile failures. Group common exclusions by provider/reason with affected-part counts; retain per-node evidence where needed. Evidence: R04, R09, R11, R12. Owners: signals.py, service.py, API/UI summaries. Acceptance: every catalog candidate has an explainable outcome; GPU rejection does not suggest price refresh as its remedy.

Phase gate: focused profile/units, timeout, deadline and exclusion regressions; affected approval/provider tests. No new cloud credentials or live execution needed.

### Phase 2 — requirements and assumptions the user can trust

- [x] **F05 — Show an effective-requirements review.** Present structured budget/deadline/country/resource settings and explicitly state which description-only requirements were not evaluated. Do not silently turn prose into enforced compliance or claim a general natural-language policy parser. Ask the user to confirm supported fields; mark unsupported requirements unevaluated. Evidence: R05, R08, R13, R15. Owners: TaskSubmission/analysis and shared form/review components.
- [x] **F06 — Add a supported optimization preference.** Expose lowest known cost / shortest modeled schedule / explicit trade-off, with the reason it changes ranking. If runtime evidence cannot distinguish clouds, say so; identical runtimes must not imply a fastest-provider result. Evidence: R15, R11. Owners: schemas.py, planner.py, task intake. Keep one policy implementation on the backend.
- [x] **F07 — Make resource, timing and capacity assumptions explicit.** Show whole-task versus per-item work, startup allowance, configured concurrency, requested/allocated compute footprint, omitted queue waits and evidence type (declared/measured/unknown). Do not multiply a whole-job estimate across items without clear confirmation. Retain bounded concurrency; account quota/capacity remains unknown without verification. Evidence: R02, R08, R09, R13, R15.
- [x] **F08 — Explain residency scope before submission.** Show broker/control-plane country separately from compute and native external-data locations. Give a concrete configuration-owner/recovery action when a mandatory policy cannot be supported. Preserve the policy and fail-closed checks. Evidence: R05, R07, R08. Do not treat the audit's blank broker country as proof of a production outage.

Phase gate: browser/API checks for accepted versus unevaluated requirements, explicit preferences and actionable policy rejection. Constraints in prose alone must never appear confirmed.

### Phase 3 — the core decomposition decision

- [x] **F09 — Compare equivalent-work execution alternatives together.** Show intact, split on one cloud and distributed placements for the same workload where executable contracts support them. Never invent a runnable intact/batch entry point or assume semantic equivalence. If an alternative cannot be constructed, state the missing contract. Evidence: R02, R15. Owners: analysis.py/decomposition.py, planner.py, persisted snapshots and review UI.
- [x] **F10 — Show the actual decomposition trade-off.** Report cost, elapsed-time and allocated/requested compute deltas, repeated startup, and known/unknown transfer overhead. Explicitly say when splitting is faster but more expensive, when one cloud wins, and when no distribution benefit is evidenced. Use meaningful more-expensive wording instead of relying on negative savings alone. Evidence: R01, R02, R11, R15.
- [x] **F11 — Add a developer workload-manifest intake using the existing contracts.** Import/validate inspectable independent items or supported workflow/dependency metadata, including per-item/stage resources and estimates. Reuse native workflow and registered-program schemas; do not introduce another workflow engine. Make clear what was declared, derived or measured. Existing repositories still need an explicit supported build/run contract. Evidence: R03, R07, R09. Unknown code remains intact or needs information.

Phase gate: fair equal-work cases with a declared executable basis; cases where splitting loses; homogeneous one-cloud win and heterogeneous mixed-placement case; unsupported/indivisible inputs. Compare-only tests must create zero attempts.

### Phase 4 — data-aware economics

- [x] **F12 — Add minimal native external-data planning metadata.** Capture provider/region/country, bytes read/written, output destination, shared dependencies, repeated fan-out reads and replication/cache permissions. Label operator-asserted, verified and unknown fields. Planning declarations must not require connected accounts or pretend to verify storage ownership/location. This metadata supports allocation economics, not an ML/business-results dashboard. Evidence: R03, R05, R10, R11.
- [x] **F13 — Model evidenced data costs and break-even thresholds.** Price applicable transfer/storage/request/network charges with source, unit and timestamp where known; keep unknowns explicit. Compare a source-local baseline, count repeated reads and show how much transfer cost would erase compute savings. Native locality alternatives must use declared/verified native-data origins, not an unrelated default artifact region. Evidence: R10, R11, R13, R15.
- [x] **F14 — Distinguish known-compute policy, estimated total and unknown charges.** Show cost coverage and ranges/sensitivity where assumptions exist. A supplied total budget remains unverified when required costs are unknown; offer an explicit compute-only policy where appropriate, never silently reinterpret the user's total budget or promise an invoice cap. Evidence: R01, R02, R03, R14.

Phase gate: same compute with materially different data volumes, same-cloud versus cross-cloud movement, shared fan-out reads, missing tariff/location and source-local break-even cases. No fabricated total costs or invented data transfers.

### Phase 5 — decision UI and developer integration

- [x] **F15 — Lead with a compact allocation decision.** Put provider/region, meaningful strategy, per-part assignments, comparison baseline, cost/time/compute deltas and reason together before repeated detail. Group common evidence and collapse large item lists. Preserve accessible shared primitives and mobile readability. Evidence: R08, R09, R11, R13.
- [x] **F16 — Put decision-critical constraints beside the action.** Show requested budget/deadline, feasibility/uncertainty, expiry, image-verification status and exact next steps near Review/Allocate. Replace empty native Outputs labels. Distinguish intentionally disabled execution from an unhealthy enabled coordinator. Evidence: R07, R08, R13, R14.
- [x] **F17 — Clarify cloud setup and identities.** Give provider-specific prerequisites and least-privilege runbooks separating broker management identity from container runtime/data identity. Connect accounts only for allocation; billing/discount access remains separate and optional future scope. Evidence: R14.
- [x] **F18 — Publish typed API responses and auth/error contracts.** Document actual task/analysis/plan/error responses and supported authentication. Surface semantic constraints such as native-only submitted workflows and item placeholders. Add an explicit current-comparison identifier/grouping while retaining immutable history. Evidence: R06, R07, R09. Historical recommendations are not a demonstrated duplicate-current-UI defect.
- [ ] **F19 — Make supported scale and price coverage visible.** Explain current item/node/concurrency bounds and supported batching/import paths before users hit them. Show fresh/unavailable/stale feeds and recovery actions before claiming broad cloud coverage. Complete the platform GCP catalog configuration separately from customer execution setup. Do not raise safety limits blindly or call the audit's transient stale cache a production outage. Evidence: R01, R09, R11.

Phase gate: a few end-to-end browser journeys for primary intake/review, policy error recovery and API integration; mobile readability and grouped large-case summaries. Separate code changes from environment-only feed configuration.

### Phase 6 — stronger evidence and release acceptance

- [x] **F20 — Add optional measured profiles and sensitivity support.** Reuse accepted program/workload identities to distinguish measurements from declared estimates and provide ranges where justified. Benchmarks require a separately approved execution budget; no automatic paid profiling. Evidence: R01, R02, R03, R11, R15.
- [ ] **F21 — Complete the outstanding production gates.** Isolated PostgreSQL checks, live hosted sign-in/tenant isolation, sleep/wake and restore/monitoring acceptance remain separate from this comparison audit. Verify selected provider profiles, registry access and bounded real multi-cloud allocation only when accounts and explicit workload approval are available. Do not rate live reliability from disabled controls or synthetic digest images.

### Scope controls

No new stack/repo reorganization, extra providers, ML-quality dashboard, arbitrary-code splitting promise, forced multi-cloud placement, unbounded concurrency or mandatory cloud login for recommendations. Keep fixed caps until a tested batching strategy justifies changes. Personal account pricing remains a later optional improvement; public rates stay the default. Initial harness health errors, agent automation timeouts and deliberately disabled coordinator/execution are not product defects to fix.

Completion requires each checkbox's actual implementation and relevant evidence in docs/progress.md. Completion checkboxes track implementation; deployment and live-provider acceptance are recorded separately in docs/progress.md.


### Remaining external gates after coding

- F19: GCP price coverage cannot be verified without the operator Catalog API key and regional meter configuration. The UI/API report that gap; no customer execution account is required for recommendations.
- F21: live two-cloud allocation/termination, additional real-user OIDC isolation, Render sleep/wake, production restore/alerts and pilot sign-off still need accounts, operator ownership and explicit workload/spend approval. Local tests and staging deployment must not be described as those acceptances.
- F20 observations are opt-in provider-confirmed coordinator elapsed from matching completed native attempts in the same workspace/runtime/data context. They include polling/queue overhead and do not establish dataset identity or future performance. No benchmark is started by planning.
