# Deploy and operate CloudMatch on free Render + Neon

## Current deployment boundary

The selected target is one free Render web service and an external Neon PostgreSQL database. render.yaml creates no Render database and selects no paid instance. The authorized free service is deployed at https://cloudmatch.onrender.com with Neon PostgreSQL. Execution remains disabled until end-to-end hosted login, connection isolation, callbacks and small live cloud acceptance are verified.

Free hosting has quotas and no availability promise. Render can sleep after 15 minutes without incoming traffic. The API and coordinator stop together: new dispatch and monitoring pause, while jobs already running in customer clouds continue and may incur charges. Visiting the app wakes the service; the coordinator reconciles durable state without reissuing unknown submissions. Worker callbacks retry cold-start HTML/transient failures with bounded backoff; permanent authorization errors stop immediately. Actual Render sleep/wake acceptance remains required.

Neon offers a free PostgreSQL plan with usage/storage limits, rather than Render's 30-day free database. Exceeding free quotas or changing plans can affect availability/cost. Official references checked: https://render.com/docs/free and https://neon.com/pricing . No deployment configuration guarantees a zero bill.

## Prepare Neon

1. Create a Neon project/database in a region appropriate for your users/data policy and reasonably close to the Render service. Keep the free plan.
2. Copy the database connection string into Render's secret CLOUDMATCH_DATABASE_URL, never into source or chat. Use a dedicated database/role for this application; do not point migrations at an unrelated existing database.
3. On the Linux runtime use sslmode=verify-full and sslrootcert=/etc/ssl/certs/ca-certificates.crt. The bundled database client failed verification with sslrootcert=system on the deployed image; the explicit CA bundle was verified against Neon from the Linux image. Replace a copied sslmode=require rather than append two sslmode values. Settings rejects an unverified Neon connection. Keep Neon hostname/certificate validation enabled.
4. PostgreSQL URLs are normalized to the installed psycopg driver. API/coordinator pools are bounded to two connections each with no overflow; prepared statements are disabled for transaction-pool compatibility. Migration connections are separate. Verify the chosen pooled/direct endpoint and roles during deployment.
5. Do not place SQLite, uploads or credentials on Render's ephemeral filesystem. Back up metadata and protected encryption keys separately before release/migration. Neon free-plan recovery features are not a substitute for an independently tested export/restore policy.

## Prepare Render and Google login

1. Publish reviewed source to a repository you control only when authorized. No repository was published automatically.
2. Create the free Docker web service using render.yaml/root Dockerfile, region Singapore. Leave automatic deploys off and execution disabled. Do not apply an earlier paid blueprint.
3. Set CLOUDMATCH_DATABASE_URL from Neon. Render generates distinct session, worker and connection-encryption secrets; preserve them in a secure operator backup. Do not regenerate the encryption secret on each deploy or existing credentials become unreadable.
4. Create a Google Web OAuth client. Register the exact https://YOUR-SERVICE.onrender.com/api/v1/auth/callback redirect and configure consent/test users as required by Google. Put its client ID/secret into the corresponding Render secret fields.
5. Render supplies public URL/build ID through RENDER_EXTERNAL_URL/RENDER_GIT_COMMIT. The worker callback defaults to that same origin. The selected Render region is Singapore; CLOUDMATCH_WORKER_COUNTRY_CODE=SG. An India-only policy cannot pass with this broker location.
6. Staging requires HTTPS/OIDC/PostgreSQL and separate strong connection/worker secrets. Hosted workspace mode ignores installation cloud identities. The image migrates first, then Supervisor starts API/coordinator; static frontend and API share one origin.
7. Check /api/v1/health for build_id/backend_digest/migration_version and separate coordinator health. Liveness does not prove scheduling/provider access.
8. Sign in with Google. With self-service signup enabled, a verified new identity gets its own personal workspace and administrator role for that workspace only. It gets no access to other users' workspaces or installation-wide administration.
9. Connect accounts through Cloud connections. Backend credentials are masked/file-based on entry, encrypted at rest and never returned. Check access reads definitions; it does not launch a job or certify all permissions/billing/termination behavior.
10. After separately approved live acceptance, enable CLOUDMATCH_EXECUTION_MODE=real. Review every task/build confirmation. Changing this flag alone does not grant approval or establish production readiness.

## Secrets and identity operations

CLOUDMATCH_CONNECTION_KEYS contains comma-separated strong random secrets (32+ characters), newest first. SHA-256 derives fixed-length Fernet keys from that random key material; MultiFernet authenticates/encrypts credential payloads and permits old-key decryption during rotation. It is not a password-based key derivation scheme: use generated random secrets, never memorable passwords. New saves use the first key. Keep old keys until every retained connection has been deliberately re-saved/re-encrypted and recovery backups have an agreed key policy. Losing the keys requires restoring them or reconnecting accounts. Keys are stored outside the database.

Short-lived AWS session credentials can be supplied with a session token. GCP currently uses a scoped service-account credential file; Azure uses a scoped service principal. These are explicit server-side SDK credentials, not browser-login cloud consent. Automatic AWS role federation, GCP consent and Azure delegated onboarding are not implemented. Rotate/revoke at the provider too; disconnecting inside CloudMatch does not revoke issued cloud credentials or delete provider resources.

Connection changes are serialized against active work. Changing connection resources is blocked until active/unknown work and builds finish or reconcile. Credential-only renewal of the same configuration remains possible so expired credentials do not trap running work; queued dispatch still revalidates the original provider definition fingerprint. Disconnect blocks new dispatch/uploads; already-dispatching or running work can continue. Retained credentials allow status, cancellation and reconciliation. Active plans carry exact connection ID/revision and reject changed/disconnected accounts before dispatch. Retained storage cannot silently change buckets/regions.

Authlib validates issuer/audience/signature/expiry/state/nonce and PKCE. Browser sessions are opaque random cookies; hashes live in PostgreSQL. CSRF/origin and project roles are enforced on mutations. A submitter prepares tasks/build reviews; an approver authorizes paid work. Only workspace administrators manage cloud accounts. Operator CLI grant/revoke remains available for controlled collaboration. Self-service signup does not invite anyone into existing workspaces.

## Runtime, results and sleep safety

Native containers use their own authorized external input/output storage. Provider-confirmed success means a successful exit, not verified business output. CloudMatch does not invent a downloadable artifact or capture native console output through its artifact protocol. Inspect the provider execution/logs and declared external output location. Artifact-v1 programs instead deliver version-pinned, checksum/format-verified outputs and bounded private captured logs inside the app.

GCP native jobs use attempt-specific definitions, provider task timeouts and zero retries. Azure native runs use frozen image/command overrides and a base job's finite replica timeout that covers the declared work and does not exceed the approved limit. AWS native ECS jobs require /bin/sh and sleep in the image; the injected PID-1 watchdog terminates work and exits 124 on timeout without the broker. Distroless images require a compatible wrapper and must not be advertised as supported unchanged. The watchdog is not a hard invoice guarantee or protection from deliberately hostile code with control over its own container. All programs run under the customer's configured cloud runtime role; never grant it coordinator credentials.

Repository builds initially support public GitHub repositories with Dockerfiles, pinned to full commit SHAs, through the customer's Google Cloud Build and Artifact Registry. Build approval is separate from task allocation. Five-minute timeout is the UI default (API maximum ten minutes), with no automatic retry after uncertainty. Builds/native executions share the installation capacity guard. Private repository consent and automatic arbitrary-language packaging are outside this release.

Temporary cloud job/task definitions, registry images, native logs and failed/unused artifacts need a deliberate customer retention/cleanup policy. They may remain after runs for investigation. Do not delete referenced images, active tasks or uncertain resources blindly. Definition cleanup is not yet automatic; registry/storage/log charges can persist. Account billing remains with the customer; hosting/database quotas remain with the platform operator.

## Incidents and recovery

- Coordinator stale/asleep: wake/restore the service, inspect health, wait for reconciliation and recompare expired quotes. No browser session can guarantee immediate cancellation while asleep.
- Uncertain execution/build: find the exact attempt/tag in the provider and reconcile its ID/operation through advanced controls. Ownership, connection and source checks reject unrelated jobs; no blind replacement is issued.
- Expired credentials: renew credentials for the unchanged original configuration, then reconcile active work. Never reconnect a different account to adopt unknown resources.
- Cancellation: queued work is fenced, active provider jobs/builds require confirmed termination, and incurred charges remain. Terminal provider state is checked before a stop request.
- Bad/missing artifact: inspect the pinned version/digest, block dependents and preserve diagnosis. A zero exit cannot substitute for missing artifact output.
- Credential leak: revoke/rotate provider credentials and affected sessions, disable new execution and investigate active resources. Old signed URLs may remain valid until expiry.
- Database restore: disable execution, restore into a separate test database first, verify counts/hashes and reconcile cloud jobs that outlived the snapshot before dispatch resumes. Never run pg_restore --clean against the live source.

The original PostgreSQL dump was restored in a network-isolated disposable container and all 11 original tables matched by ordered row hash/count; SQLite backup passed integrity/foreign-key checks. Backups under ignored outputs/backups contain private data and never enter images/Git. This does not establish deployed Neon RPO/RTO, managed recovery, alert delivery, production load or pilot sign-off.

## Release checks

Root Dockerfile api/render targets install pinned runtime dependencies and export the frontend once. No production Node proxy/server or duplicate backend Dockerfile remains. Compare source backend_digest with /health, image ID and migration head. Run the risk-focused PostgreSQL suite, browser journeys, static build/typecheck and dependency/design checks. Live identity, Neon TLS/migrations, Render sleep/wake and all advertised cloud providers still need acceptance on actual accounts. Package audits do not certify the complete OS image or application security.
