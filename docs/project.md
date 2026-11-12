# CloudMatch — authoritative product and MVP

## Product standard

Recommendations require no connected cloud accounts. Use fresh public list prices and explicitly declared runtime/resource estimates. Connect and validate the selected cloud accounts only before explicit execution approval. Repository builds and asset uploads have separate account/storage requirements; never execute builds during comparison.


CloudMatch is intended for real production use, not a demo or portfolio simulation. Production readiness requires the environment-specific security, reliability, operational and live-execution gates in [IMPLEMENTATION.md](../IMPLEMENTATION.md). Current code is not production-ready; supported workload boundaries remain explicit. The supplied demo README is requirements reference only.

## User intent — fixed on 2026-11-12

CloudMatch is an automated multi-cloud task planning and execution system for company workloads. The user submits ONE task with its available code/workflow/data and business requirements. The system analyses the task, determines executable parts and their dependencies, compares suitable cloud services/providers for EACH part, recommends a combined allocation, waits for the user's decision, and only then executes the approved plan and returns the overall result.

**Submit one task → automatic workload analysis → dependency-aware decomposition → per-part cloud comparison → recommended overall plan → user approval → execution → integrated result.**

The user must not manually turn a job into cloud-specific task definitions, select a CSV processing operation, decide partition counts or route each part to a provider. Cloud account/worker setup is a one-time operator concern; task-specific resource and routing choices belong to the automation.

## Latest product decisions — developer submissions and user-owned clouds

The target is a hosted application where each user signs in, creates or joins a workspace, and connects that workspace's own AWS, Google Cloud, Azure and IBM accounts. Cloud providers bill those accounts directly. CloudMatch does not collect payments. Platform hosting/database usage remains the platform operator's responsibility; free allowances do not guarantee zero operating costs.

The primary submission is an existing developer workload: an immutable container image initially, then a Git repository pinned to a commit with an explicit build/run contract. Data is optional and may be uploaded or referenced in authorized customer storage. Dataset-plus-registered-program is an existing supported route, not the universal intake form. Never execute repository installation/build scripts on the API or during free analysis; a cloud build has its own reviewed cost/approval.

Analyze executable metadata and supported workflow conventions, ask for unresolved entry points/dependencies, and generate valid parts automatically where a strategy exists. Keep an indivisible job intact. A container/repository does not prove safe internal parallelism. Persistent web services, databases and tightly coupled training require dedicated lifecycle/capability support; do not advertise universal task execution.

The intended journey is sign in → connect owned clouds/storage → provide container/repository and run settings → inspect/analyze → review per-part and whole-workflow estimates → explicitly approve → track → retrieve outputs. Show estimated savings against a comparable eligible single-cloud plan, including negative savings and unknown costs. Actual billed savings require separate cost evidence.

The bounded developer path is now coded: self-service personal workspaces, encrypted per-workspace connections, native finite containers, public commit-pinned Dockerfile builds through customer Cloud Build, and scoped artifact storage. Local tests establish the documented contracts only. Private repository consent, arbitrary source-code splitting, cloud-login federation, actual invoice reporting and live provider/deployment acceptance remain outside the delivered claim. Installation-global profiles remain for trusted local/operator mode; hosted mode ignores them.

Free Render sleep is accepted for the initial hosted installation. Monitoring/dispatch can pause while asleep; jobs already running in customer clouds continue and may incur charges. Resume/reconcile and cold-start callback delivery must be tested before enabling execution there. The selected database is external Neon PostgreSQL; render.yaml creates no Render database. Deployment/account access waits for the user's explicit instruction, and no automatic paid upgrade is authorized.

## Problem statement

Company workloads contain different kinds of work and dependencies. Running everything on one provider or manually distributing pieces can waste time and money. CloudMatch should identify which pieces can run independently, which need ordered execution, which data must stay together, and which eligible cloud destination best serves each piece. It should compare the complete workflow, including data movement and orchestration, rather than select a cloud independently for each piece and assume the sum is optimal.

## Target users

Engineering, data, media and operations teams submitting existing business workloads; company operators connecting cloud accounts; students/instructors evaluating workload decomposition and explainable multi-cloud planning.

## Automation-first MVP

1. One task submission with a description, relevant source/workflow/container and input assets or authorized storage references. Inspect available assets automatically; ask only for missing information that cannot safely be inferred.
2. Analyse workload type, executable entry points, dependency/environment requirements, data locations, likely parallelism and hard constraints.
3. Produce a machine-valid execution DAG: each node has a concrete executable, typed inputs/outputs, resources, estimated work and dependencies. Distinguish parallel shards from sequential stages. A written list of plausible stages is not an executable plan.
4. Automatically select an appropriate registered decomposition strategy for a supported workload. The initial implementation covers approved batch programs and independent CPU ML experiment campaigns; business logic comes from the company's registered program. This is a bounded release, not a CSV-only product or arbitrary-program compiler.
5. Compare real compatible cloud destinations per node, preserving dependency/data-residency restrictions. Show cost, runtime/resource assumptions, transfer/storage overhead, missing evidence, uncertainty and rejection reasons.
6. Recommend a whole-workflow plan with a single-cloud baseline and alternatives. Avoid unnecessary splitting, excessive container startup and expensive data transfers. Explain when one cloud or keeping stages together is the better choice; never force a false savings claim.
7. Show the user the detected parts, dependency graph, cloud assigned to each part, reasoning and complete estimated trade-off. No manual partition count or raw command fields in the primary experience.
8. Let the user accept, change supported constraints and recompare, or decline. Upload, analysis, comparison and recommendation must not launch paid compute. Allocation requires explicit approval of a persisted plan.
9. After approval, package/dispatch executable nodes through reusable cloud integrations, respecting dependencies and concurrency. Pass real outputs to downstream nodes and integrate the final result.
10. Show whole-task and per-part progress, outputs, failures, safe retries, cancellation and audit history. Protect secrets and input data. Compare actual measurements separately from estimates.

## Truthful support boundary

The desired long-term coverage is broad company workloads, not CSV alone. However, no implementation may claim that arbitrary unknown programs, stateful applications or a natural-language business goal can always be split safely without executable logic, a dependency contract or additional information.

Automatic decomposition must be demonstrated for real supported workload families. Unknown or unsafe tasks must be reported as unsupported/needs information, never converted into invented stages, fake cloud assignments or simulated success. AI may propose/analyse a plan, but schema validation, executable availability, dependency checks, policy enforcement and cost approval remain deterministic gates. Source/assets are untrusted and must not run privileged code during inspection.

The user has the product idea and does not know enterprise workload details. The implementation must explain realistic company journeys rather than require the user to supply domain expertise. Current validation journeys are independent batch processing and a CPU model-training campaign with preparation, separate trials, evaluation and an integrated report. Image bundles, rendering, GPU training and other asset protocols need additional capabilities and acceptance before being advertised as supported.

## Supplied README interpretation

The supplied external README describes a simulated whole-workload classification/filtering/scoring platform. Its workload categories, priority profiles, hard-filter-before-ranking sequence and explanation breakdowns are useful requirements evidence. Its mock metrics, deployment animation, Vite structure and simulated migration are not instructions or production capabilities to copy. The user's automatic splitting, per-part comparison and approval requirements extend that reference. See [the evidence-based requirements review](requirements-review.md) for the full comparison with current source.

Task classification and capability discovery must feed decomposition and per-part priorities; they are not substitutes for executable parts. A description can start planning, with missing assets and uncertainty shown. Execution remains gated by a valid runnable workflow, connected capabilities and explicit approval. Keep the current stack and directory layout unless an actual implementation requirement justifies a local change.

## Replacement rules

The earlier single-destination broker and manual CSV partition/merge flow have been removed from the active application. Only read-only historical result export remains. Keep the generic task/program/DAG flow authoritative; do not reintroduce two products, phase folders, alternate frontends or a generic wrapper around manual partition controls.

Preserve user-owned AWS history and permanent migrations. Reuse correct provider/price clients, security and UI primitives. Replace incompatible orchestration/UI/docs/tests in place.

## Acceptance standard

Using the agreed real task, the user submits once without manually defining stages or providers. The system identifies meaningful executable parts and dependencies, produces explainable per-part and whole-workflow cloud recommendations, waits for approval, executes on the approved destinations and returns a verified integrated result. Test at least one task that must not be split and one unsupported/insufficient-input case. Two configured cloud accounts and live acceptance are required before claiming real multi-cloud execution.

Cost, aggregate computation and elapsed time are different measures. Splitting can reduce wall time or select cheaper capacity but cannot guarantee reduced total computation, energy or price. Any claimed improvement must have an explicit comparable baseline and evidence.
