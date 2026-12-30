# Phase 0 — owner review and remaining decisions

**Status: limited Phase 0 planning sign-off granted.** This discussion guide is not acceptance of residual risks, a production release, or authorization to create/change AWS resources or spend money. Zero risk, zero outage and zero data loss cannot be guaranteed. The owner previously approved the availability and recovery figures as starting objectives, not demonstrated results or acceptance of remaining risk.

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

### Billing evidence received

The owner supplied an AWS estimated bill screenshot showing **USD 0.00** and **Pending** for December 1–31, 2026. Confirm the intended billing period and review service/region details and credits separately; the screenshot does not prove that other regions or retained resources are empty or that future activity is free.

### Elasticsearch security decision

The owner agreed to the proposed approach for the public demo: keep Elasticsearch private and enable authentication and TLS. This is a design decision only, not proof the controls exist, a threat-model sign-off, deployment permission, or spending approval. Existing repository manifests disable Elasticsearch security and TLS; all clients, certificate handling, authorization and network paths need a reviewed implementation and positive/negative tests before public exposure.

### Alert notification preference

The owner prefers email notifications. No address was collected, and no AWS notification, alarm, budget or subscription was created. Alert ownership, delivery confirmation, response while the owner is unavailable, and associated costs remain to be designed and tested; email notifications do not cap AWS spending or eliminate outages.

### Owner report: budget validated

The owner reported that the budget is validated. The message did not specify whether that means the $50 target, Terraform configuration/plan, an existing AWS Budget, alert thresholds or email delivery. Do not infer deployment, tested notifications, current credit eligibility, a spending cap, or authorization to create/change anything from that report. Confirm the nature of the validation when evidence is available.

### Additional Ohio inventory

The owner reports `us-east-2` counts of 0 classic load balancers, 0 CloudWatch log groups and 2 Secrets Manager secrets. These are point-in-time owner reports; do not request secret values or delete/change either secret. Their use, configuration, recovery and costs remain unverified. The owner reports working only in Ohio; other regions were not scanned.

### Owner agreement: risk plan

The owner agreed to use the discussed Phase 0 risk plan: private authenticated TLS-protected Elasticsearch before public demonstration; fail-open search with planned durable event storage and loss monitoring; separate data/state protection and isolated recovery; monitoring and recovery for single-NAT/single-account failure domains; removal of raw search terms from new logs/events; and email notifications with retained-resource cost review. These are planning decisions, not evidence of implemented or tested controls. Risks remain open; this agreement is not blanket acceptance of residual risk, authorization for deployment/spending, or explicit Phase 0 sign-off. A no-loss/no-outage guarantee is not established.

### Owner clarifications: budget and Ohio secrets

The owner clarified that "budget validated" referred to the **$50/month target**, not a report that an AWS Budget is configured or email delivery is tested. The owner also confirmed that both of the previously reported Secrets Manager secrets in `us-east-2` belong to Elastiflix. Their values and names were not collected; preserve both. Their function, access, cost, lifecycle and recoverability have not been independently verified. No resource change or spending was authorized.

### Owner sign-off

The owner explicitly approved closing Phase 0 as a limited planning baseline: partial Ohio inventory and planning candidate `4eb0d47` are recorded, with full inventory and the production-release baseline deferred as later gates. This does not waive those gates for deployment, accept residual risks, authorize AWS spending or deployment, or approve a merge to main.
