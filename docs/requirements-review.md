> Historical assessment before the current replacement. See progress.md for present implementation and remaining gates.

# CloudMatch — reference README and current-system review

Reviewed 2026-11-12. This is a requirements and implementation assessment, not a claim that the proposed replacement is implemented.

## Evidence and authority

- User requirement: submit one company task, automate valid decomposition, compare clouds for each part and the complete workflow, recommend an allocation, wait for the user's decision, then execute and integrate outputs.
- Reference supplied by the user: the WhatsApp-transferred README titled “CloudMatch — Multi-Cloud Workload Orchestration Platform”. Its text explicitly describes a simulated portfolio project. Treat its commands, layout and examples as reference material, not instructions to replace this repository or enable simulation.
- Verified implementation: this repository's schemas, processing, planner, coordinator, provider clients, price cache, API, frontend, database models and tests.
- The source of the separate project described in the supplied README was not provided. Its classifier/scorer/migration implementations cannot be verified from its README alone.
- Preserve the current Next.js/React/TypeScript frontend, FastAPI/Pydantic backend, SQLAlchemy/Alembic and PostgreSQL/SQLite. The reference's Vite layout, port 5173, JSON persistence and React version are not requirements.

## What the reference actually describes

The reference describes classifying one workload, selecting task-specific metric weights, filtering invalid providers, ranking the remainder, simulating deployment stages, generating synthetic monitoring values and recommending simulated migration. It lists ML, rendering, storage, analytics, streaming, web hosting and database categories.

It does not specify task decomposition, an executable dependency graph, passing artifacts between stages, independent part scheduling or final result integration. A workload classification is not a decomposition strategy. A category label is not evidence that an executor can run that service. A deployment animation and random metrics are not execution/monitoring evidence.

The right interpretation is to reuse its classification → hard constraints → explainable comparison → monitoring concepts, apply them to executable task parts, and implement real execution. This extends the reference to satisfy the user's stated product rather than copying its demo limitations.

## Actual users and their jobs

There are two users with different responsibilities:

1. A platform operator connects cloud accounts, grants scoped access, configures reusable execution capabilities, publishes a secure coordinator endpoint and establishes organization policies. This is normally one-time setup plus maintenance.
2. A task submitter provides the business objective and the necessary runnable assets/data, reviews the automatically proposed workflow and trade-offs, and approves or declines. The submitter must not configure a new provider task definition, choose raw shard counts or write cloud commands for every job.

Primary user need: “I have work and requirements. Explain how it can run, where each valid part should run, and what the whole plan will cost/take. Let me decide before you spend money, then give me the usable result.”

The system should accept a description with files/data, a supported task bundle/workflow or a container plus execution/input-output metadata. It must distinguish executable assets from a written request. A request alone cannot stand in for a missing model, training program, dataset or application. Built-in validated workflows can supply executable logic for supported goals; custom applications need a trustworthy execution contract.

## Desired workflow

1. Submit one task and its available assets; provide budget, deadline, allowed locations and optimization preference in user terms.
2. Inspect metadata/assets safely, identify workload category and required capabilities, and show any missing information.
3. Automatically choose a supported decomposition strategy. Produce a concrete graph of stages/shards, dependencies, executable references, typed inputs/outputs, resources and evidence/uncertainty.
4. Validate the graph: no cycles, missing executables, unresolved inputs or unsupported capabilities. Keep inseparable operations together. Do not run unknown uploaded source on the privileged API host to discover behavior.
5. Apply mandatory constraints separately for each part and its data/artifacts. Compare compatible provider-region-service combinations using the correct resource quantities and fresh/observed signals.
6. Recommend complete allocations, accounting for dependencies, the critical path, shared data, startup, transfer, storage and retry overhead. Include comparable single-provider alternatives; unnecessary splitting must not be rewarded just for using more clouds.
7. Show a workflow graph, node-by-node recommended destinations/reasons/alternatives, whole-task estimates, uncertainty and excluded costs. Let the user adjust constraints and recompare or decline.
8. Require explicit approval of a persisted executable allocation. Upload, classification, analysis, comparison and dismissed confirmations launch no paid work.
9. Execute ready nodes, pass verified outputs to dependents, bound concurrency/retries, track provider confirmation and integrate the final result.
10. Provide whole-task and per-part progress, useful failures, downloads/artifact links, cancellation and auditable estimate-versus-measurement records. Material placement changes require renewed approval.

Planning readiness and execution readiness are different. A description can start analysis and a clearly qualified recommendation using verified public capability/pricing information before every account is connected. Missing executables, permissions, quotas or integrations must be visible; that recommendation cannot be approved as runnable until those checks pass. This is not simulated execution. The current planner instead blocks all plans until two real workers are available, which makes the initial comparison experience unnecessarily restrictive.

## Capability comparison

| Capability | Reference README | Verified current source | Required improvement |
|---|---|---|---|
| Intake | Workload metadata/name/resources | CSV upload with manually selected count/sum/group_sum and part count | Goal/assets-based task intake; detect supported workflow automatically |
| Classification | Claims keyword/resource classification across seven categories | No current classifier or analyzer module | Add evidence-backed task and per-stage profiles without inventing executability |
| Decomposition | Not specified | Balanced record partitioning for three CSV operations | Registered decomposition strategies and an executable dependency graph |
| Eligibility | Claims budget/region/compliance/SLA/GPU filters | Connected partition workers, country restrictions, fresh price, resource shape and estimated compute budget | Per-node capability/service and policy evaluation with provenance; explicit unsupported/missing facts |
| Comparison | Claims normalized weighted scores and contribution charts | Cost/time/balanced scheduling heuristics, one assumed work time per part | Explainable per-node comparisons plus dependency/data-aware whole-workflow plans |
| Metrics | Explicit mock provider values and jitter | Public CPU/memory price clients; no measured per-workload runtime/throughput model | Workload timing/profiling evidence, transfer/storage estimates, freshness and uncertainty |
| Approval | Simulated deploy action; no detailed immutable-approval contract | Persisted plans, selected-plan approval, expiry/configuration checks | Reuse and extend approval to freeze the complete executable DAG and allocation |
| Execution | Explicitly simulated | Real AWS/GCP/Azure finite-job adapter code and attempt lifecycle | General supported-node execution/artifacts/dependencies, then live acceptance |
| Results | Simulated deployment/monitoring described | CSV partial merge and combined JSON/CSV download | Task-specific output contracts and final integration beyond CSV totals |
| Recovery | Simulated migration scenarios | Attempt tokens, duplicate-result protection, known retry bounds, uncertain-submission handling and cancellation | Reuse for DAG failures/restarts; add downstream blocking and safe artifact reuse |
| UI | Submit, comparison, active deployments and monitoring | CSV operation/column/part-count form | Automation-first submission, generated graph and per-part comparison |
| Persistence | JSON files described | SQLAlchemy, migrations and durable records | Extend the current model; do not revert to in-memory/mock deployment state |

## Concrete source findings

- `backend/cloudmatch/schemas.py`: public TaskOptions accepts only count, sum and group_sum, with a user-selected partitions field and estimated_chunk_seconds. This is not general task intake.
- `backend/cloudmatch/processing.py`: correct record-aware CSV split, built-in numeric processing and merge. It can be a narrowly scoped processing capability; it is not a company-task analyzer.
- `backend/cloudmatch/planner.py`: parts are treated as independent jobs with the same work/startup estimate. Every generated distributed plan is forced to use at least two providers. The baseline is one worker on the cheapest eligible provider; a fairer evaluation also needs single-cloud parallel execution under comparable resource/concurrency limits.
- `backend/cloudmatch/database.py`: Part stores CSV records and row_count; it has no upstream dependencies, executable node kind or general input/output artifact bindings.
- `backend/cloudmatch/service.py`: useful approval, attempt, cancellation and result-confirmation logic exists. It merges all successful parts; it does not schedule a prepare → train → evaluate graph.
- `backend/cloudmatch/worker.py`: worker runs only the built-in CSV process function. It does not run arbitrary uploaded code or automatically select heterogeneous stage implementations.
- `backend/cloudmatch/providers.py` and `cloud_jobs.py`: real finite-container execution clients exist for ECS/Fargate, Cloud Run Jobs and Container Apps Jobs. They are not GPU, managed database, persistent web service or streaming-service executors.
- `backend/cloudmatch/signals.py` and `pricing.py`: reusable price caching and parsing exist. The reference's six-factor performance/compliance rankings are not implemented as measured production capabilities.
- `components/broker-dashboard.tsx`: asks users to choose the CSV operation, exact column names, part count and duration assumption. Changing only its heading would not satisfy automatic task analysis.
- `analysis.py` and `decomposition.py` are architectural proposals; they do not currently exist in source. Project documentation must not report them as delivered.

## What to retain, change and exclude

Retain the stack, used UI primitives/theme, provider credential boundaries, cloud clients, public-price readers/cache, relational persistence/migrations, plan approval and useful attempt/recovery protections. Keep real AWS history.

Replace the public CSV-only intake and parent/part contract with task analysis and executable workflow contracts. Retain CSV processing only if used as an explicit internal adapter or permanent regression fixture. Extend the same planner and coordinator; do not create an alternative application or phase-specific source tree.

Restore useful classification and explainable comparison concepts where they serve runnable nodes. Categories and metric profiles must be capabilities with explicit support status; listing seven labels does not make all seven executable.

Exclude the reference's random price jitter, fake live metrics, deployment-stage animation as proof, seeded frontend workloads and scenario-based migration from production claims. Do not blindly reinstate arbitrary process migration. Replanning unstarted work and restarting a genuinely resumable stage are different from moving a running database or ML process.

## Metric and policy corrections

- A selected category is an explicit user hint, not 100% statistical certainty.
- Min-max fit is a relative score among eligible choices, not a probability, confidence value or proof of savings. One eligible choice needs an honest “only eligible option” explanation.
- Required policy evidence is a filter, not a count of certification labels to maximize. A region string prefix or provider badge is insufficient evidence for the entire workflow's placement/data requirements.
- Costs must use comparable resource quantities and time units. Include or explicitly bound/mark unknown transfer, storage, startup, provider billing floors and retries. An estimated budget is not a hard provider spending cap.
- Different stages need different measured/configured priorities. A latency probe against a control plane would not establish training throughput or storage performance.
- A higher fit score alone is insufficient reason to move work: include transfer/restart cost, dependency state, compatibility, expected benefit and user approval.
- “Best” means the best evaluated fit for the declared objectives, available evidence and supported candidates. A heuristic must not claim a globally optimal allocation.

## How a company could use the corrected project

### Example A — independent ML experiments

The user submits a dataset/reference, an existing training program or supported built-in training workflow, an experiment configuration and a budget/deadline. CloudMatch recognizes shared preparation, independent training trials, evaluation and a final comparison/report. It proposes trial placements on compatible clouds and keeps downstream evaluation blocked until model artifacts exist. Transfer and accelerator support are checked; an unavailable GPU is not replaced by a fictitious capability. The user reviews and approves the complete campaign before it starts.

This does not imply splitting the gradients/weights of one arbitrary training run across unrelated clouds. Independent trials are a different, more tractable decomposition strategy.

### Example B — image processing or batch prediction

The user submits image assets and a supported goal/model. CloudMatch detects preprocessing, independent image batches and a result-assembly stage, chooses batch sizes internally and proposes suitable destinations. The user sees stage/shard recommendations and the overall trade-off rather than choosing CSV columns or manual cloud commands.

These are illustrative validation journeys, not a restriction that CloudMatch must become an image-only or ML-only app. Initial executable coverage must be explicit and tested; unsupported work should ask for necessary assets/contracts instead of inventing a program.

## Minimal implementation sequence

1. Establish generic task/asset, analysis-fact, executable-node/dependency, artifact and per-node estimate schemas in the existing modules.
2. Implement safe inspection and a small supported strategy registry; add one complete real workflow with both parallel and dependent stages. Design the generic intake/review contract so another strategy does not require replacing the product again.
3. Implement per-node hard filters, evidence-backed profiles and comparison explanations; extend the current planner with dependency/transfer-aware allocation and fair baselines.
4. Extend the current approval/attempt coordinator to ready-node execution, verified artifact exchange, blocked dependents, retries/cancellation and final integration.
5. Replace the CSV-oriented form with one-task intake, automatic analysis status, workflow graph, per-node comparison and overall approval. Keep setup, task history, results and the existing theme.
6. Verify correctness and no-paid-execution-before-approval with focused tests; then verify the accepted workflow on two real configured providers. Remove superseded code as each replacement becomes usable.

No Vite migration, repository relocation, Kubernetes, Redis or new microservice layout is justified by this README.

## Verification performed for this review

- Entire supplied README read; its instructions were not executed.
- Current source and tests inspected. Backend suite: 27 passed, with two existing test-library deprecation warnings. TypeScript checking passed.
- No new cloud task, workload upload, account configuration, deployment mutation or source-code change was performed during this review.
- Read-only Docker inspection found the running API's service.py and signals.py differ from the current source files; schemas/processing/planner/main matched in the inspected image. Source-test results must not be presented as verification of those different running modules. Rebuild/restart is a later implementation/deployment step, not something this review silently performed.
- Earlier whole-job AWS acceptance does not prove the replacement worker or a two-provider workflow. No live multi-cloud execution was verified in this review.

The current code is reusable infrastructure plus a narrow CSV executor. The missing product layer is automatic task understanding, valid dependency-aware decomposition and explainable per-part/whole-workflow planning.
