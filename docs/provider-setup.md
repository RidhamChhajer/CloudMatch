# Set up clouds and your real program

Creating an account is only the first step. Google sign-in identifies people; a cloud execution identity lets CloudMatch read/run specific jobs; an approved program supplies the actual company code/model. They are separate connections. Do not send credentials in chat or put them in a task.

Start with one provider for account/readiness checks, then a second for live multi-cloud acceptance. AWS, Google Cloud and Azure adapters are implemented; none of the new artifact-workflow executors is advertised as live-accepted yet. Earlier AWS sales-report/cancellation history is preserved but used a different worker.

## Hosted account connection flow

1. Sign in and select your personal/shared workspace. Each new verified login can receive its own personal workspace; it does not join another user's workspace automatically.
2. Open Cloud connections. Only workspace administrators can save or disconnect accounts. Choose AWS, Google Cloud or Azure, a name and region, then enter the reusable base execution profile.
3. Provide restricted SDK credentials through the masked fields or Google service-account file input. Never send credentials in chat or put them in a repository/task command. The server encrypts them and never returns them to the browser. Expired credentials can be renewed for an unchanged configuration without replacing active resources.
4. Save, then Check access. This reads the base definition; it does not execute a workload or establish all native-create/build/cancel permissions. Missing/expired credentials and permission errors are separate states.
5. Native container images reuse this CPU/RAM/network/runtime-identity profile. AWS and Google definitions are created per approved attempt; Azure runs a frozen execution override. Do not create a separate base definition per task.
6. Start with one small CPU profile, such as 1 vCPU/2 GiB, and zero provider retries. A different resource shape needs a compatible configured region/profile. One profile per provider/region is supported currently.
7. Registry pull permissions and program runtime permissions belong to the customer cloud account. Never grant the program the coordinator's account-management credentials.
8. Disconnect blocks new dispatch, not existing charges. Finish/cancel/reconcile active work, then deliberately remove unused cloud definitions/images/logs/storage under your retention policy. No provider resources are deleted by merely disconnecting.

### AWS setup

1. Select a region and restricted IAM identity; avoid root credentials. Temporary access key/secret/session-token credentials are supported. Long-lived credentials require an explicit rotation policy.
2. Create/select an ECS cluster, allowed subnets/security groups and one single-container Linux/x86 Fargate base definition. Match CPU/RAM, disable automatic container restarts, and use appropriate execution/runtime roles. Registry pull permissions belong in the execution role; application data access belongs in the runtime role.
3. Provide outbound access for registry pulls and cloud/broker/storage calls. Public IPv4, NAT and logs can add charges; review those resources first rather than creating a NAT gateway blindly.
4. Scope coordinator access to describe definitions/tasks, register tagged task definitions, run approved definitions, stop tasks in the selected cluster, and pass only the necessary roles. Native execution creates a per-attempt definition; permissions must allow this explicitly.
5. Enter cluster, base task-definition ID/ARN, container name, subnet IDs and security-group IDs in Cloud connections. Choose public outbound IP only if appropriate for your reviewed networking.
6. Native images need /bin/sh and sleep for the broker-independent timeout watchdog. Distroless images are not compatible unchanged. Registered artifact programs use python -m cloudmatch.worker instead.
7. Optionally select a dedicated private encrypted/versioned S3 bucket for CloudMatch-managed uploads/results. Enable public-access blocking, narrow prefix permissions, exact-origin CORS and deliberate version retention. Native jobs can instead use their own external storage directly.

### Google Cloud setup

1. Select your billed/student-credit project. Enable Cloud Run and the registry APIs required by your image. Configure budget notifications; alerts are not spending caps.
2. Create a single-task/single-container base Cloud Run Job with the chosen CPU/RAM/runtime service account, maxRetries=0 and a finite timeout. Grant the runtime service account only the program's required data access.
3. Create a separate scoped coordinator service account with job definition/execution reads, job creation, execution with overrides and cancellation. Grant only the necessary service-account-use permission for the chosen runtime identity. Create its credential JSON for the initial explicit-credential flow and upload it through the trusted HTTPS connection form.
4. Enter project ID, base job name and region. Check access before any execution. Browser Google login is not this cloud credential.
5. For repository builds, additionally enable Cloud Build, create/select a Docker Artifact Registry repository, and provide a dedicated build service-account resource in the same project. Grant the coordinator build create/read/cancel and permission to use that dedicated build identity; grant the builder only source/registry/logging permissions it needs. No editor/owner role by default.
6. Fill the optional build repository path (REGION-docker.pkg.dev/PROJECT/REPOSITORY) and service account (projects/PROJECT/serviceAccounts/BUILDER@PROJECT.iam.gserviceaccount.com). Build review/approval is separate from task allocation.
7. Public GCP price comparison still needs correctly configured regional Cloud Run Jobs CPU/memory catalog SKU IDs and catalog access in the operator's public-price configuration. Missing meters stay unavailable; no fabricated estimate enables allocation.

### Azure setup

1. Select your subscription/resource group, review student-credit status and set budget notifications.
2. Create/select a Container Apps environment and manual single-container Job. Set replicaRetryLimit=0, parallelism=1, replicaCompletionCount=1, matching CPU/RAM and a finite replicaTimeout.
3. The base replica timeout must cover the requested estimated work and be no longer than the approved runtime limit. Configure runtime identity and registry access in that job; keep management credentials out of the program container.
4. Create a scoped Entra application/service principal with access to read the chosen job/executions, start with overrides and stop its executions. Provide tenant ID, application client ID and client secret through the connection form. Do not use a subscription-wide owner account.
5. Enter subscription, resource group, base job and region, then Check access. A successful read does not prove start/stop/registry/data access; complete bounded live acceptance separately.

Official provider references: https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definitions.html , https://docs.cloud.google.com/run/docs/create-jobs , https://learn.microsoft.com/en-us/azure/container-apps/jobs .

## Submit an existing developer workload

1. New task defaults to Container image. Enter an immutable registry image@sha256 digest, the executable and arguments one per line, CPU/RAM, estimated work and timeout. Data is optional; your program may access external storage through its configured runtime identity. Do not place secrets in arguments or general parameters.
2. Analyze task. A native container remains one executable unless a valid supported workflow/strategy describes independent work. CloudMatch does not infer arbitrary parallelism or secretly generate code.
3. Compare plans across fresh-priced catalog destinations without connecting cloud accounts. Execution requires compatible connected profiles. Review declared timing, public CPU/memory price evidence, missing costs, readiness and fair single-cloud alternatives. Savings are estimated compute differences against the lowest-compute eligible single-cloud baseline, not actual invoice savings. Zero/negative/unavailable savings are legitimate outcomes.
4. Select/review a persisted plan and explicitly approve. Preparing/analyzing/comparing starts zero workload compute. Required unverifiable total budgets/deadlines block allocation. Strict residency constraints also block native jobs because their program-managed external data locations cannot be verified; registered pinned-artifact workflows provide the bounded location-aware route. The USD 0.50 default declared compute-exposure policy is not an invoice cap.
5. Track provider-confirmed progress and exact execution IDs. A native container exit is distinct from verified artifact output; inspect its native cloud logs and external output destination. Artifact programs additionally support verified integrated downloads and captured private logs in CloudMatch.
6. Cancel if necessary. Sleeping hosting delays coordination; provider-side runtime limits remain necessary. Incurred charges are not reversed. Uncertain submissions require exact provider-ID reconciliation in advanced stage details, never a replacement run.

## Build from a repository

1. Select Git repository in New task. Initial support is public GitHub repositories with a Dockerfile; private repository consent is not implemented. Supply the full 40-character commit SHA, Dockerfile path and your configured Google Cloud build account.
2. Prepare build review. This stores the request; no build runs and no repository scripts execute on the API.
3. Review and approve the separate Cloud Build charge disclosure. The build runs in your Google project with a finite timeout and publishes to your configured Artifact Registry. Build/registry/log/network charges can apply even if you never allocate the resulting application.
4. Refresh builds to inspect state. Unknown submission outcomes retain capacity and can be reconciled by their exact operation/tag/source/commit. Cancellation is asynchronous.
5. After Cloud Build confirms success and returns the exact expected image digest, choose Use built image. Enter/confirm its run settings, analyze/compare, and separately approve workload execution. A successful build never authorizes a task run.
6. Cross-cloud image pulls require the appropriate registry access in each cloud profile. Private registries are not made public automatically.

## Registered programs and workflows

The Registered program and dataset route remains useful for known batch processing and independent CPU ML experiment campaigns. Register a real multi-role artifact-v1 image once in config/programs.yaml, using the Program schema in decomposition.py. Batch roles are prepare/process/integrate; experiment roles are prepare/train/evaluate/integrate. The worker reads CLOUDMATCH_JOB_MANIFEST and writes all declared outputs; inputs/outputs are verified through versioned S3. The worker base contains no business model and no fake example program is enabled.

Advanced API clients can submit an explicit validated workflow of native nodes with dependencies. Native workflows currently manage external inputs/outputs themselves; they cannot attach arbitrary artifact IDs or claim verified artifact handoff. Cycles/missing dependencies are rejected. Automatic preparation/partition/evaluation/integration remains available through registered strategies. GPU execution, persistent services/databases, arbitrary source-code semantic splitting and tightly synchronized multi-cloud model training are not accepted capabilities.

## Costs and acceptance

Customer accounts pay for execution, builds, storage, registry, networking and logs. Platform hosting/database usage has separate free allowances/limits. No account connection, public-price estimate, local test or SDK fixture establishes live acceptance or guaranteed savings. Keep execution disabled until the deployed login, workspace isolation, storage/callbacks, each advertised executor and a bounded test budget are verified.


## IBM Cloud Code Engine

Public USD price comparison requires no IBM account or API key. Supported catalog regions are us-south (Dallas), eu-de (Frankfurt) and jp-tok (Tokyo). CPU and memory prices come from IBM Global Catalog, excluding account-specific free allowances and discounts. Runtime remains a declared estimate. A conservative 60-second planning floor is used; it is not a verified IBM invoice minimum.

For execution only:

1. Use an IBM account enabled for Code Engine billing. A login alone does not grant execution; review billing and free allowances before enabling a plan. CloudMatch never enables billing automatically.
2. Create a Code Engine project in a supported region. Create a base job without running it: task mode, one array index, zero retries, finite timeout, approved CPU/RAM and runtime identity.
3. Create a service ID with access scoped to that project, sufficient to read the base job and create/read/delete its job runs. Generate its API key and keep it private. Do not use an account-owner API key.
4. In Cloud connections, select IBM Cloud, enter the region, project UUID, base job name and service ID API key. Save, then Check access. This reads the definition; it starts no job.
5. Recompare your task after connecting. IBM uses decimal GB: a 2G profile supplies less than 2 GiB. Select a base profile with at least the requested RAM; CloudMatch quotes its full allocated memory.
6. Review the plan and explicitly allocate. Runs copy the reviewed configuration with an attempt-unique identity, one instance, zero retries and a bounded runtime. Cancellation deletes the exact run; charges already incurred remain. Native results/logs stay in your program's configured destinations and IBM console.

SDK/HTTP contract tests are not live IBM acceptance. An authorized small run and cancellation check remain required before advertising verified IBM execution.


## Automatically allocate independent container work items

Use this when your existing program accepts one independent item identifier per invocation: for example an object path or processing batch ID. It is not arbitrary program splitting. Your executable must already understand the item and avoid conflicting shared writes.

1. In New task, provide the immutable container and normal run arguments. Put {item} on its own argument line after the executable; for example python, process.py, --item, {item}, one per line.
2. Supply real independent work-item identifiers, one per line (up to 32). Confirm they need no other item's results and cannot overwrite shared outputs. No manual shard count or cloud assignment is needed.
3. Set CPU/RAM, estimated work and runtime limit per item. Analyze generates one executable part per item. Without the item contract the container stays intact.
4. Compare without cloud connections. Inspect placement, estimated schedule, requested compute footprint, unknown costs and single-cloud alternatives. Identical items may all belong on one cloud; distribution alone is not a saving.
5. Connect compatible selected accounts, recompare and explicitly approve. Existing coordinator concurrency limits apply. Execution and live cross-cloud acceptance remain separate from a successful comparison.


## Service resource feasibility

Public advisory quotes now validate the named finite-job service, even without a connection. AWS Fargate, Azure Container Apps Consumption and GCP Cloud Run Jobs use exact submitted CPU/RAM limits; invalid pairs are excluded instead of priced as imaginary configurations. IBM preserves decimal-GB tier rounding and quotes its allocated memory. Plan evidence distinguishes requested from allocated resources; profile changes require a new comparison before approval. Service feasibility alone does not verify registry architecture, quota or regional capacity.

Profile references checked 2026-11-13:
- https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html
- https://learn.microsoft.com/en-us/azure/container-apps/containers
- https://docs.cloud.google.com/run/docs/configuring/jobs/memory-limits
- https://cloud.ibm.com/docs/codeengine?topic=codeengine-mem-cpu-combo


## Requirements, preferences and workload manifests

Use structured fields for budgets, deadlines, countries and optimization. The objective remains descriptive; HIPAA, encryption, retention and other prose-only requirements are not inferred as enforced policy. The effective-requirements panel repeats accepted fields and the broker country. Approval requires review_acknowledged=true after reviewing the plan; an API caller must acknowledge it explicitly. Login/broker/runtime identities remain separate.

Planning preferences are cost, time or balanced. Balanced requires time_value_usd_per_hour: the score combines known modeled cost with that explicit monetary value of elapsed time. No provider speed claim is made without matched observations. maximum_compute_usd is a modeled compute-only cap; maximum_total_usd is a total-budget requirement and stays unverified while other charges are unknown.

The new Workload manifest (JSON) option imports the existing TaskSubmission contract, up to 256 KiB, without running scripts. /openapi.json documents inputs and typed outputs/authentication. Use native-v1 for submitted developer workflow nodes; each needs an executable and valid resources/timing. Maximum 32 independent items, 100 workflow nodes and 512 external-data part bindings. Break larger work into an explicitly supported contract; increasing limits alone does not prove scalability.

To compare equivalent work, supply intact_alternative as a finite ContainerJob with the actual whole-batch entry point, resource limits and whole-job estimate; set equivalent_work_confirmed=true. The primary container must declare independent items, or supply a native workflow. Each split item's estimate remains per item. Do not reuse a whole-job estimate as every item's estimate. CloudMatch compares supplied executable variants and dispatches the selected graph after approval; it does not invent a batch entry point or prove semantic equivalence.

external_data is an optional list: id, provider, region, optional country_code, optional node_ids (empty applies to every part), read_gib_per_part, write_gib_per_part, optional storage_request_usd_per_run and tariffs keyed by provider:region. Tariffs require outbound_usd_per_gib, return_usd_per_gib, a noncredential HTTPS source_url and timezone-aware observed_at. Locations/tariffs remain operator assertions, not verified cloud facts. Evidence older than 30 days is not used. The model counts reads/writes for each selected part; no unverified caching or same-region free traffic is assumed. Missing rates stay unknown. Data-aware ranking is used only with comparable declared coverage; other charges can remain unpriced, so total-budget acceptance is not manufactured.

The source-local comparison reports compute savings and the movement-price break-even per GiB where a source-local alternative exists. It is an allowance calculation, not a provider tariff or evidence a transfer should occur. Requested and allocated footprints are modeled resource-time, not measured CPU utilization.

## Optional completed-run observations

GET /api/v1/tasks/{id}/observations lists up to 32 eligible completed native attempt identities in your workspace. A later manifest may opt into them through profile_attempt_ids. The planner verifies ownership, provider-confirmed success, exact executable/runtime/data context and allocated resources; records older than 30 days or without matching context are ignored. Median/minimum/maximum refer to coordinator-observed provider elapsed, including polling/queue overhead, not pure application runtime or a future speed guarantee. Plans expose sample IDs and timing basis. Missing evidence falls back to declared estimates plus startup. Planning does not start benchmark jobs.

GET /api/v1/signals/status reports public pricing coverage; POST /api/v1/signals/refresh refreshes public evidence without executing tasks. GCP needs operator catalog key/meter configuration, not customer execution credentials. Preserve source timestamps and never treat a refreshed-HTTP-200 message alone as proof every destination succeeded.
