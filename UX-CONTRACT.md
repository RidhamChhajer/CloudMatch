# CloudMatch workflow UX contract

## Canonical UI Map

The product contract is docs/project.md: one task → valid analysis/decomposition → destination comparison → explicit approval → execution → integrated result. app/globals.css owns runtime visual tokens; DESIGN.md records the accepted powder/lavender/peach glass identity.

| Capability | Canonical owner | Source of truth | Allowed variants | Verification |
|---|---|---|---|---|
| Select/Listbox | components/ui/select.tsx | Radix + DESIGN.md | authored | keyboard browser flow |
| Form | components/ui/field.tsx and backend schemas | TaskSubmission, asset and program contracts | task, workspace key | inline errors, preserved draft |
| Scrollbar | app/globals.css | DESIGN.md | page, bounded tables/logs | mobile overflow and screenshot |
| Toast | broker-dashboard feedback region | API outcomes | error/info | live regions |
| CRUD | service.py, execution.py and main.py | persisted workflow transitions and roles | create/read/compare/approve/cancel | lifecycle and PostgreSQL checks |
| Dialog | components/ui/dialog.tsx | Radix + approval/deletion contracts | paid approval/cancel/delete/unsaved leave | safe initial focus, Escape, recovery |

## Navigation and access

URL owns view, selected task and committed local list search. Task summaries contain no full DAG, parameters, input contents or logs. Search applies to the latest 100 visible project tasks and says so. Asset lists use explicit cursor-based Load more. Historical AWS records remain read-only and do not claim new-workflow acceptance.

OIDC sign-in and cloud execution access are separate. Multiple projects require selection. A project change with an unsaved draft first confirms disposal; cancelling preserves the original project/draft. Confirming clears prior data and invalidates stale requests before changing scope. Credentials, CSRF values and drafts are not saved in browser storage. Expired sessions return to a recoverable sign-in state.

## Task intake and analysis

The primary flow asks for a container image, name/outcome and run settings; data is optional and external storage is allowed through the cloud runtime identity. Source choices also include public GitHub repository builds and registered dataset programs. Repository builds have their own review/paid confirmation before any workload approval. Cloud connections are workspace-owned, use masked secrets/file input, and require administrator access; disconnect has an explicit confirmation and does not delete cloud resources. There are no manual CSV operations, partition counts or provider commands. Parameters, budget and location constraints are advanced. Approved defaults can supply ordinary program settings and ML trial configurations. No programs are preloaded as examples.

Validation is inline, associated with its field and focuses the first invalid input. Errors preserve the selected file/draft. Saved asset references are reused when revising a task. A failed upload may retain a private asset; Settings offers explicit protected deletion, never a silent destructive cleanup.

Analysis uses executable/inspected evidence. Missing code/model/data produces concrete questions and a Revise task action. Unsupported work does not receive an invented DAG. ZIPs remain quarantined. Upload costs are disclosed separately from the zero-compute analysis/comparison boundary. Country restrictions travel with upload authorization before bytes move.

## Generated workflow and comparison

Task detail replaces the intake form. It shows generated stages, dependencies, declared outputs, actual state and expandable resources/attempt diagnostics. No elapsed-time animation pretends to measure progress. Counts represent provider-confirmed stages with verified outputs.

Plans identify each stage's destination, compute-only estimate, timing source, price provenance, expiry, readiness and fair parallel single-cloud baselines. Unverified advisory offers cannot be confused with configured executable definitions. One cloud can be the preferred placement. Unknown storage/transfer/verification/IP/registry costs and queue waits stay explicit. All workers use shared S3 handoffs even when stages share a destination.

The user selects a plan, then sees a separate paid confirmation naming scope/exclusions and no-retry policy. Dismissal/decline calls no approval endpoint. Missing evidence for a required total budget/deadline, stale coordinator health, changed definitions or expired quotes cannot silently enable allocation or remove the user's constraint. UI permissions guide actions; server roles enforce them.

## Execution, logs and results

Approved graph/input/image/placement versions remain frozen. Worker result delivery alone cannot mark a stage successful. Failed prerequisites block dependents; uncertain submissions require provider-backed ownership reconciliation and never trigger a blind replacement.

Cancellation remains pending until actual providers confirm termination. Incurred charges remain. A final download appears only after required integration and artifact verification complete. Native jobs show provider-confirmed completion and external-output guidance instead of inventing a verified downloadable artifact. Unknown execution/build reconciliation is an advanced role-checked action; it verifies ownership and never starts a replacement. Signed download access is short lived, scoped and attachment-only.

Program logs are private, bounded and redacted, fetched explicitly under attempt details. They arrive after the program finishes; forced termination or a failed callback may leave them unavailable. Status/list responses never embed log text. These are not promised as a live tail of every native cloud log.

## Resilience and presentation

Requests and lists are bounded; duplicate mutations are disabled while pending. Stale reads are ignored, readable saved data is retained after a failed refresh, and selected-task polling preserves context. Active tasks protect their assets; a live upload URL delays deletion for five minutes. Deletion requires an app-owned confirmation and server acknowledgment.

Shared controls own focus, keyboard behavior, hover/pressed/disabled/busy states, errors and reduced motion. Semantic tables scroll locally. The mobile document remains naturally scrollable; navigation wraps and log regions own their overflow. Images are decorative and do not carry the only instructions.


## Allocation-first review

The primary output is the decomposition and allocation decision. Native independent-item intake uses existing Field controls and ContainerJob validation: unique bounded item identifiers, a literal {item} argument and explicit independence confirmation. No per-cloud stage authoring or manual partition count. Missing independence/contract blocks submission with preserved input.

Review explains why the task stays intact or splits, each generated part's executable/dependencies, its assigned cloud, estimated start/finish and readiness. A recommendation is explicitly lowest estimated CPU/RAM cost among generated alternatives, never guaranteed cheapest total cost. Requested vCPU/GiB-seconds and scheduled peak concurrency are separate from elapsed time. Single-stage plans never claim parallelism. Older plan snapshots omit new optional evidence without breaking display. Existing outputs/logs stay available as operational details; do not add ML/model-quality flows.


## Review correctness evidence

Resource evidence distinguishes requested limits from feasible allocated service profiles; public advisory quotes reject unsupported shapes. Deadline review shows requested time and known modeled misses separately from unresolved timing. New plan snapshots store grouped destination exclusions with affected-node counts/IDs; existing snapshots remain readable. No apparent deadline fit or resource-profile match establishes account capacity or verified execution.


## Effective requirements and decision review

Description text is not automatically enforced policy. Intake/detail show structured requirements, broker country, optimization and assumptions. Paid confirmation explicitly acknowledges this scope; the backend requires review_acknowledged for new plan snapshots. Cost/time trade-off requires an explicit monetary time value. Preferences affect generated alternatives/ranking without claiming a measured fastest cloud.

Plan headings identify provider/region. Selected review appears before long alternatives with nearby constraints, expiry, image verification status, blockers and setup actions. Per-part rows collapse for larger plans. Same-work alternatives require a supplied runnable intact contract and explicit equivalence declaration; selected variant determines review graph and actual approved parts. Missing alternatives remain unavailable rather than inferred. Declared data/tariff evidence is expandable and labeled unverified; known data subtotal is not a total invoice estimate. No registry-pull success is fabricated.

Manifest input is bounded JSON and uses the existing typed contract. Invalid imports preserve the form; imports never execute code. Public feed availability and intake/capacity limits are visible. Native output rows explain external responsibility. Provider setup separates login, broker-management identity and container runtime identity. Existing visual tokens/shared controls remain canonical.


Execution readiness must not filter public-price recommendations. A selected plan with unready destinations offers "Set up clouds to run" and a dialog identifying the provider/region destinations that need connection or configuration. Opening setup never approves or queues work. A fresh comparison is required after connection changes. Only a fully ready plan can reach paid-execution confirmation.
