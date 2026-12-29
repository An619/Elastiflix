# Phase 0 — owner review and remaining decisions

**Status: in progress.** This is a discussion guide, not threat-model approval, acceptance of residual risks, a production release, or authorization to create/change AWS resources or spend money. Zero risk, zero outage and zero data loss cannot be guaranteed. The owner previously approved the availability and recovery figures as starting objectives, not demonstrated results or acceptance of remaining risk.

## Threat-model discussion

| Risk | Current evidence or gap | Proposed minimum before public demonstration | Open verification |
|---|---|---|---|
| Public exposure of administrative services and data stores | Repository Elasticsearch manifest disables security and TLS; existing AWS ingress is internal and HTTP-only. Live state is not established. | Keep Elasticsearch, Redis, RabbitMQ, dashboards and administrative APIs private; authenticate/authorize administration; implement TLS and least privilege. | Test denied external/unauthorized access and authorized application access in approved staging. |
| Abusive or expensive public searches | Anonymous access is required; peak concurrency and safe capacity are unknown. | HTTPS, input/query size limits, rate controls, capacity ceilings, monitoring and realistic load tests. | Verify correct results, latency, failure behavior, scaling and expenses. AWS budgets alert but do not cap costs. |
| Sensitive terms and search events | The current backend logs raw search terms and publishes them in RabbitMQ messages. Omitting raw terms from future event archives is approved but unimplemented. | Review logging/dashboard purpose and deletion; minimize event data; limit access; secure and test 30-day archive. | Term-free logging, event schema and an aggregate panel are implemented locally with mocked tests, but not deployed. Live validation, log retention and historical-data handling remain open. Verify all paths. Search must stay usable if event storage fails, but events may be lost before a durable write. |
| Loss, deletion or corruption of movie data, events or state | Local synthetic snapshot restore and catalog rebuild were reported passing; AWS backup, state recovery, live data parity and event archive are unverified. | Separate protected backups, access controls and isolated restore tests; verify the 30-day snapshot minimum and keep last good copy. | Demonstrate AWS recovery and retention after approval. Same-account backup does not independently cover account or region failure. |
| Shared account, deployment compromise or outage | One account and one NAT per cluster are selected; existing Elasticsearch is single-node in repository. Staging/production role isolation and node autoscaling are unverified. | Isolate roles/state and test denied cross-environment access; protect release credentials and artifacts; test failure and capacity limits. | Review remaining single-account, single-NAT, node and service dependencies; no high-availability guarantee. |
| Missed incident or unexpected cost | Owner is sole named operator; alert delivery and broader AWS inventory are unverified. | Test alerts, document response and fallback, review all-region billing/retained resources and set cost alerts. | Agree backup coverage or acknowledge operator absence as an open risk; alerts are not hard spending caps. |

These are proposed controls and acceptance tests, not claims of implementation. Review each and document the owner’s decisions; risks remain open until controls and evidence are reviewed. The selected one-NAT/one-account arrangement is a cost/design choice, not blanket acceptance of its residual risks.

## Decisions needed now

1. **Peak traffic test:** The owner selected 10 concurrent visitors as a starting load-test scenario, not an expected peak or capacity guarantee. Query mix, request rate, duration and pass criteria remain open. A p95 response-time target of 5 seconds and no errors were proposed, but **not approved**; the previously approved 5-second synthetic sample threshold is not itself a p95 target.
2. **Monthly AWS usage:** The owner confirmed the number of monthly staging and production runs is unknown. One run of each may be used only as a labeled illustrative scenario, not an estimate of actual usage or an upper bound. Each run lasts at least three hours; provisioning/deletion can take longer. Include retained storage, network, monitoring and all other account resources. The existing ~$1.18 three-hour example is partial, not a quote or a total bill. SSE-S3 is selected only for movie snapshots.
3. **Privacy and operations:** The owner selected removal of raw terms from application logs and live RabbitMQ messages and replacing the Top search terms dashboard panel with an aggregate operational panel. Local changes replace the panel with searches by type, but are not deployed. Decide log retention, access controls and historical-data handling. Identify a practical alert response/fallback when the owner is unavailable.

## Evidence and exit

- The owner-reported `us-east-2` inventory was partial and point-in-time; the existing versioned Terraform state bucket must be preserved. Review remaining regions and cost categories using the [read-only inventory runbook](runbooks/aws-read-only-baseline.md); no secret or state contents should be shared.
- Agree an immutable release baseline, complete requirements and threat-model review, record environment inventory and measurable acceptance criteria, then obtain explicit owner Phase 0 sign-off. Later implementation and AWS staging tests need their own approval; no tests or controls should be represented as completed before they exist.

## Current decision and exit review

See the [decision and exit review](phase-0-decision-and-exit-review.md) for the proposed 10-visitor load protocol, budget scenarios, conservative privacy classification and unresolved evidence/sign-off. Planning defaults are not AWS spending authorization or acceptance of residual risk.
