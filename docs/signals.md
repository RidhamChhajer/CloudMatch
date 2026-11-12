# Evidence and planning limits

SignalService reads real public CPU/memory prices and persists the original observation/source. Missing prices stay unavailable; there is no deployed sample-price mode or invented bandwidth/load signal. Refresh failures preserve the last valid observation and expose its error/age. Stale observations cannot enable recommendations. Automatic refresh starts only when approved programs are configured; operators can explicitly refresh public prices.

Sources:

- AWS: regional AmazonECS public list prices for Linux/x86 Fargate on-demand CPU and memory.
- Azure: Container Apps regional Standard active consumption CPU/memory retail meters, with explicit unit conversion.
- Google Cloud: Cloud Billing catalog using the configured service and exact regional Cloud Run Jobs CPU/memory SKU IDs. Missing, ambiguous, tiered, future-effective, wrong-region and non-USD meters are rejected. Configure CLOUDMATCH_GCP_API_KEY and CLOUDMATCH_GCP_PRICE_METERS; never substitute an unrelated Cloud Run service/SKU.

The planner validates the generated graph and filters country/GPU/price constraints. Advisory offers are distinguished from configured artifact-v1 executors matching the program image digest and resource shape. A definition read is not evidence of live execution acceptance.

Each stage uses the operator-declared duration, startup allowance, published CPU/memory price and service billing floor. Cost/time/locality list-scheduling alternatives use the same overall concurrency (two) as their eligible single-cloud parallel baselines. Unverified single-cloud offers are advisory comparisons, not executable baselines. Identical placements are shown once. Keeping work on one cloud is valid; there is no forced distribution or guaranteed savings.

Every stage reads and writes shared S3, including stages on the same destination; coordinator verification also reads every output. Plans expose bounded read/write/verification volumes and unknown round-trip cost/duration. Inter-destination edges additionally identify provider changes; they are not the complete transfer bill. Estimates exclude data movement, storage retention/requests, registry, public IPv4/NAT, logs, hosting, tax, account discounts/free allowances and queue waits behind other workflows. No provider-specific speed advantage has been measured. A required total budget or deadline stays unverifiable and blocks allocation when evidence is missing. These are material release limitations, not zero-valued costs.

Approval freezes the graph/input versions and exact placement/price/executor fingerprints, including destination capacity. Expired quotes and changed programs, inputs, prices or definitions need review. No automatic cloud-execution retries are authorized. Unknown submission responses require provider-backed reconciliation, not a replacement job.

The default USD 0.50 declared compute-exposure policy uses configured timeouts and a startup/termination allowance. It is a conservative planning guard, not a hard invoice cap: failures to terminate, excluded services and external account usage remain billable. Installation-wide and per-project attempt limits prevent simultaneous coordinators from exceeding configured active slots; uncertain jobs continue occupying slots until reconciled.
