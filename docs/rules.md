# CloudMatch — development rules

## Product invariants

- The main output is a justified task decomposition and allocation plan. Model training quality and business-result presentation are outside the core product. Keep verification needed for orchestration.
- Display elapsed time, concurrency and aggregate CPU/RAM time separately. Never label alternative destinations as parallel tasks.

- Cloud accounts are optional for analysis/public-price recommendations and required for execution. Do not gate recommendations on credentials or call estimated performance measured.


- One task is analysed for valid parts/dependencies. Multi-cloud plans must use distinct providers, but the planner must not force splitting or distribution when a valid single-cloud plan is better.
- Compare first, user chooses, explicit approval next, cloud execution last. No automatic paid allocation.
- Developer code/container/workflow intake is primary; datasets are optional workload inputs. Never promise automatic safe splitting of unknown code.
- Hosted customer execution/builds/storage use that workspace's authorized cloud accounts. Login alone grants no cloud permissions; no global credential fallback between customers.
- Never claim guaranteed reductions in total computation, price or time.
- Reusable execution capabilities handle supported task assets; submitters do not rebuild cloud definitions or choose manual shard counts for each task.
- Remove the earlier active single-destination/schedule/migration product flow as it is replaced. Preserve historical data and migrations.

## Production release standard

- IMPLEMENTATION.md is the production implementation/release plan. Passing local tests is not production acceptance.
- Never ship synthetic deployment success, jittered live metrics or sample-driven paid allocation.
- Require real identity/project authorization, safe input/artifact handling, durable recovery, monitoring, tested backup/restore and live acceptance for advertised providers.
- Keep one implementation and the current stack/layout unless a concrete requirement justifies a local change.

## What to do

- Read `project.md`, `architecture.md`, the current progress record and applicable repository instructions before implementation.
- Implement phases in order. Complete relevant testing and cleanup before moving to the next phase.
- Use standard-library capabilities and installed libraries before writing custom infrastructure.
- Add a maintained library when it meaningfully removes custom code or supplies a required integration.
- Keep one authoritative implementation of every capability.
- Validate API inputs, configuration values, provider responses and monetary units at their boundaries.
- Treat mandatory constraints as filters before scoring.
- Preserve original decision inputs and source timestamps for auditability.
- Keep synthetic fixtures inside tests; label estimates, stale values and unverified integrations clearly. Do not add a frontend dry-run/sample mode.
- Use database constraints and appropriate transitions for idempotency and race protection.
- Make schema changes through Alembic migrations.
- Keep secrets out of code, logs, screenshots and committed files.
- Update setup instructions and progress when behavior changes.

## What not to do

- Do not add abstractions, services, dependencies or configuration options for hypothetical future needs.
- Do not build a custom ORM, validation framework, cloud request signer or scheduler when an existing suitable tool covers the requirement.
- Do not implement the same scoring or policy logic separately in the frontend.
- Do not call sample prices live, endpoint response times application latency, or estimates actual savings.
- Do not claim a provider supports execution because it appears in the comparison table.
- Do not silently simulate a failed real submission.
- Do not relax a policy just to produce a winner.
- Do not weaken a test assertion to hide a product defect.
- Do not mark a phase complete when required behavior or verification remains missing.
- Do not start billable cloud jobs without configured accounts and authorization for that execution.

## No phase debris

Each phase evolves the same application. Prohibited source folders include `phase1`, `phase2`, `old`, `backup`, `new`, and parallel `v2` implementations.

Before finishing a phase:

1. Delete superseded implementations and temporary troubleshooting scripts.
2. Remove unused imports, assets, components and dependencies.
3. Remove obsolete flags and configuration entries.
4. Keep generated artifacts, caches and environments ignored.
5. Check that examples and documentation match current behavior.

Keep useful permanent tests, schema migration history and the documented environment-variable template. They are not phase debris. Synthetic programs/prices belong only in isolated tests. Preserve user-owned files and data during cleanup; never delete an ambiguous artifact merely because it looks unused.

## Testing policy

Use a small risk-focused test suite. Test partition/merge correctness, mandatory constraints, cost/time planning, approval idempotency, bounded concurrency, worker authentication, retries, uncertainty, cancellation and provider response mapping. Use a few browser journeys for the main workflow and an important rejection path.

When a test fails, identify whether the cause is application logic, integration behavior, environment or the test itself. Fix the cause, then rerun the affected checks. Add regression coverage for consequential bugs; avoid tests that merely restate trivial implementation details.

SDK stubs and fixtures validate code paths but do not prove that real cloud execution works. Record live verification separately. Stop phase progression at a genuine prerequisite blocker and explain exactly what is missing.

## Completion record

For each phase, maintain the single `docs/progress.md` record with delivered behavior, checks performed, material fixes, cleanup and outstanding limitations. Keep the phase plan in `IMPLEMENTATION.md`; do not generate duplicate progress documents after each work session.
