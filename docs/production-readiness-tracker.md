# Elastiflix production-readiness tracker

**Status: planning — not approved for production.**

**Last reviewed:** 2026-11-27

**Owner:** User owns service, security review, operations/on-call, backups, AWS costs, alerts and production approval; coverage when unavailable remains to be defined.

**Scope:** AWS deployment, application, dependencies, operations and release process.

This tracker is a plan, not a claim that controls are deployed or verified. Existing `docs/security/phase-*.md` files describe earlier project work; the phase numbers below are a separate production-readiness plan. A checked item requires a link to evidence and reviewer sign-off, not just a merged configuration change.

## Tracking rules

- Status values: **Not started**, **In progress**, **Blocked**, **Ready for review**, **Verified**, **Accepted exception**. An accepted exception needs an owner, business approval, expiry and compensating controls; it is not a passed test.
- Record evidence in the phase table or a linked PR/runbook: commit and configuration, environment, date, test result and reviewer. Do not record secrets, private keys, customer data or sensitive state.
- Verify in an isolated production-like environment before proposing production changes. Infrastructure applies, externally exposed endpoints, credential changes and paid resources require explicit approval, a reviewed plan, cost estimate and rollback. Do not use production data for tests without approval.
- Keep this document current when scope, findings or status change. Historical reports may describe an older configuration; confirm against the exact release commit and the actual environment.

## Phase overview

| Phase | Outcome | Status | Dependencies | Evidence / owner |
|---|---|---|---|---|
| 0 | Agree production requirements and baseline | **Complete — limited planning sign-off** | Product and operator decisions | [Owner sign-off and deferred gates](phase-0-decision-and-exit-review.md); not production approval |
| 1 | Secure access, identity, secrets and traffic | In progress — local TLS drills and unwired synthetic lab candidate; coordinated runtime, staging and other controls pending | Phase 0 planning decisions | [Phase 1 security plan](security/phase-1-security-implementation-plan.md); owner |
| 2 | Protect data and prove recovery | In progress — event retention/worker prototypes and backup designs, isolated tests | Phases 0–1; approved backup destination | [Event retention design](security/search-event-retention-design.md); [backup design](security/protected-backup-and-restore-design.md); [architecture review](security/backup-architecture-review.md); no AWS restore test |
| 3 | Remove critical single points of failure | In progress — architecture and recovery objectives identified; failure testing pending | Phase 0 objectives; Phase 2 recovery design | Unassigned |
| 4 | Harden application and dependency failures | In progress — local validation, admission and dependency-failure changes; staging pending | Phase 0; coordinate with Phases 1 and 3 | Unassigned |
| 5 | Make infrastructure and delivery reproducible | In progress — local planning and review; release verification pending | Phase 0; coordinate with Phases 1–4 | Unassigned |
| 6 | Establish observability and incident response | In progress — local alerts and runbooks; delivery and staging pending | Phase 0; integrate with Phases 2–5 | Unassigned |
| 7 | Prove readiness and approve release | Not started | Phases 0–6 or approved exceptions | Unassigned |

Phases can overlap where safe. Phase 7 is the release gate; a phase is not verified merely because its code was merged. The [cross-phase staging evidence plan](runbooks/cross-phase-staging-evidence.md) collects AWS-dependent checks into one ordered exercise after a specific reviewed plan and explicit owner approval.

## Phase 0 — Requirements, ownership and baseline

- [x] Identify service owner, security reviewer, operations/on-call owner and release approver: user. Backup coverage and escalation when unavailable still need a plan.
- [ ] Decide whether the service is internet-facing or private, who may use it, whether user authentication is required, and what data it handles.
- [ ] Agree supported regions, expected and peak traffic, latency and availability targets, backup retention, RPO and RTO. Record the cost budget and compliance requirements. Do not treat demo values as commitments.
- [ ] Inventory the exact application and infrastructure release, environments, AWS account boundaries, existing resources and data flows. Establish a separate staging environment and access model.
- [ ] Review the local branch reconciliation and remaining working-tree changes before release. Local merge commit `570e65d3c50292977abf0febf61ec3386bcc8a30` incorporates published branch commit `35cf53d` and `main` `9cb2501`, but is not approved as a release. Record the exact release commit and inputs for each phase.
- [ ] Confirm Redis has no unique data before treating it as disposable, as selected by the owner. Search events should be retained for 30 days, with fail-open search and acknowledged pre-durability loss risk; exact scope, privacy and delivery semantics remain open.
- [ ] Write threat model, risk register, release criteria and approval process; record decisions in a reviewed ADR or this tracker.

**Limited planning sign-off:** The owner approved completion of Phase 0 planning with partial Ohio-only inventory and commit `4eb0d47` as a planning candidate, not an approved deployment release. The original full-inventory and reviewed production-release criteria remain **unchecked and deferred**, not met or waived for deployment. The unchecked items above continue as required later-phase work. No residual risks were accepted, and no AWS spending, deployment or main merge was authorized. See [owner sign-off and deferred gates](phase-0-decision-and-exit-review.md).

## Phase 1 — Security, identity and network access

- [ ] Replace demo Elasticsearch security configuration with authenticated, least-privilege access and TLS for HTTP and transport; configure trusted certificates and rotation for all clients. Verify Elasticsearch, Kibana, ingestion and snapshot tooling together.
- [ ] Design and implement ingress for the approved access model, HTTPS and certificate management. Keep it private unless public exposure is explicitly approved. Protect administrative UIs and APIs.
- [ ] Add application authentication and authorization **if required by the agreed product model**; document public endpoints and administrative access.
- [ ] Review IAM/IRSA and Kubernetes RBAC, service-account trust, secret ownership, rotation, network policies and service-to-service encryption. Verify security controls in a live staging cluster, including negative tests.
- [ ] Review search input validation, request sizes, security headers and rate limiting or equivalent abuse controls appropriate to the exposure model.
- [ ] Review sensitive logging, search terms, retention and access; configure deletion and privacy controls appropriate to the data.

**Exit evidence:** reviewed threat model, access matrix and TLS/credential design; positive and negative access tests; certificate and secret rotation test; approved external security review or documented exception.

## Phase 2 — Backup and disaster recovery

- [ ] Choose approved backup destinations, encryption keys, identity, isolation and retention; estimate ongoing costs. Define regional/account failure coverage against agreed RPO/RTO.
- [ ] Configure Elasticsearch snapshots only after secure access and destination prerequisites exist. Enable scheduling and backup-failure alerts; verify a real successful snapshot.
- [ ] Inventory Terraform state and other authoritative data; protect and back them up appropriately. Validate actual S3 backend encryption, versioning, access and locking configuration.
- [ ] Explicitly decide recovery for Redis, RabbitMQ events, observability data, secrets and Git configuration; document any deliberate data loss.
- [ ] Run an isolated restore, validate data and application search results, measure achieved RPO/RTO, and document a repeatable drill and rollback/cutover procedure.

**Exit evidence:** backup configuration, successful scheduled backup and alert test, restore log and measured recovery results accepted by the service owner. The [protected backup design](security/protected-backup-and-restore-design.md) and local synthetic drill are not AWS recovery evidence. The existing `docs/security/phase-6-backup-disaster-recovery.md` describes tooling and a proposed procedure, not an active backup.

## Phase 3 — Availability and capacity

- [ ] Replace or redesign single-replica Elasticsearch, Redis and RabbitMQ according to their availability and data guarantees; compare operated and managed alternatives including cost and recovery.
- [ ] Set node and workload capacity for approved peak traffic; review autoscaling, quotas, PodDisruptionBudgets, AZ distribution and storage constraints.
- [ ] Plan controlled upgrades, maintenance and dependency failover. Test node loss, AZ loss where feasible, storage failure, dependency recovery and capacity exhaustion in staging.
- [ ] Record the remaining regional and dependency failure domains and any approved risk acceptance.

**Exit evidence:** approved architecture and capacity model, repeatable failure-test results against the agreed SLO, and runbook for maintenance and failover.

## Phase 4 — Application reliability and safety

- [ ] Separate liveness from readiness; readiness must reflect the actual ability to serve the approved critical user journey without creating restart storms.
- [ ] Define timeout, retry, backoff, circuit-breaking and degradation behavior for Elasticsearch, Redis and RabbitMQ. Verify startup, disconnect and recovery behavior.
- [ ] If search events must be durable, design and test appropriate publisher confirms, retries, deduplication and queue recovery; otherwise document best-effort semantics and loss limits.
- [ ] Add unit, integration and end-to-end tests for search, errors, dependency outages, graceful shutdown, security controls and operationally important flows.
- [ ] Load and soak test realistic traffic and payloads; profile resources and fix identified bottlenecks.

**Exit evidence:** automated test reports plus staging failure, load and recovery results meeting the Phase 0 thresholds.

## Phase 5 — Infrastructure and release engineering

- [ ] Validate production Terraform inputs and EKS 1.36 compatibility at deployment time. The default and production example were updated to 1.36; no Terraform validation, AWS plan or cluster upgrade is implied by this configuration change.
- [ ] Separate staging and production state, identities, secrets and deployment permissions; verify plans, drift detection and a reviewed state-backend migration if needed. Never import, delete or migrate existing state without an approved plan.
- [ ] Review provider/module and image versioning, digest pinning, vulnerability handling, SBOM/provenance and release approvals, including third-party images.
- [ ] Test a complete reproducible deployment and rollback from the designated release commit. Verify GitOps access, sync boundaries and recovery after failed changes.
- [ ] Review frontend canary traffic routing and canary-specific signals; implement and demonstrate them if the release policy requires precise weighting and automated rollback.

**Exit evidence:** successful clean staging deployment, reviewed Terraform plans, CI/security results, artifact provenance, and timed rollback/redeployment exercise.

## Phase 6 — Observability and operations

- [ ] Define and implement SLIs/SLOs for actual user journeys, dependencies, backups and capacity; include an external/synthetic check where appropriate.
- [ ] Connect alerts to an approved receiver that reaches a named on-call person; define severity, escalation, handoff and incident ownership. Test the complete path, including a missed acknowledgement.
- [ ] Configure dashboards, log retention, audit access and alerts for security, costs, infrastructure and failed backups. Review controls for sensitive search data.
- [ ] Prepare incident, deployment, restore, capacity and dependency-failure runbooks; rehearse them with operators.

**Exit evidence:** alert delivery and escalation test, reviewed dashboards and runbooks, incident rehearsal and monitoring coverage against the agreed SLOs. Demo SMTP sinks do not constitute paging coverage.

## Phase 7 — Production acceptance

- [ ] Confirm all previous phase exit evidence or explicitly approved, time-bound exceptions; assign owners to residual risks.
- [ ] Run end-to-end security, load/soak, failover, backup/restore and rollback exercises against the release candidate; record environment, version and observed results.
- [ ] Confirm access approvals, operational ownership, on-call coverage, costs, capacity, runbooks and release/rollback windows.
- [ ] Review and approve production Terraform plan and deployment/change request. Perform changes only with explicit authorization.
- [ ] Complete post-deployment smoke checks, monitoring and alert verification; record owner sign-off and remaining follow-up items.

**Exit evidence:** signed readiness review and change approval referencing the exact release, test reports, recovery results, risk exceptions and production verification. Only then describe that specific release and environment as production-ready.

## Decisions and open questions

### Confirmed

- **Access model:** Elastiflix should be publicly accessible. This is an intended target, not authorization to expose an existing environment. Public exposure requires security review and explicit deployment approval.
- **Search access:** Visitors should be able to search without logging in. Administrative and operational access still requires an appropriate authentication and authorization design. Public anonymous access requires abuse protection and input limits.
- **Expected traffic:** Fewer than 50 visitors per day, based on the initial estimate. Peak concurrency, request rates and latency targets are not yet known; daily visitors alone do not establish capacity.
- **Scaling:** The service should autoscale. Review and test both application pod scaling and the underlying node-capacity scaling, including scaling limits, metrics, dependency capacity and costs. Existing HPA manifests are a starting point, not proof of working end-to-end scaling. Scale-to-zero is not specified.
- **Availability and data:** User requests zero downtime and zero data loss, and clarified that movie data is also in the GitHub repository. The tracked `data-loader/movies/movies.json.gz` provides a source dataset; whether it matches any live index, including later updates and index configuration, is unverified. The published baseline loader deletes an existing target index before rebuilding; a feature-branch change refuses existing targets and reports bulk failures; the owner reported a passing synthetic Docker test. Neither version is approved for live data or recovery. Treat availability/data-loss goals as unverified, not guarantees; a single AWS account remains a common failure domain. Scheduled shutdown means the service is unavailable between demo windows.
- **Purpose and runtime:** This is a low-cost interview demonstration of production-style practices, not a continuously available production service. Run clusters only when needed, for at least three hours per run; the number and duration of runs per month are unspecified. Scheduled downtime between demonstrations is intentional. Zero downtime remains a goal whose scope during a demo must be clarified and cannot be guaranteed.
- **AWS accounts and staging:** One AWS account is available; the user now chooses separate staging and production clusters for stronger isolation. Use separate environment state, identities, secrets and permissions; clusters need not run simultaneously unless required for a test. Shared account-level risks remain. No cluster or paid resources are approved by this choice alone.
- **Ownership:** The user owns the service, security review, operations/on-call, backups, AWS costs, alerts and production approval. Escalation and coverage when unavailable remain to be defined.
- **NAT:** User selected one NAT gateway per running cluster for minimum cost. This differs from the current Terraform production setting (three NATs). It is an explicit AZ/network failure dependency; design and approve the change before implementation and do not claim NAT high availability.
- **Redis:** The owner selected disposable cache behavior, provided no unique data is stored; actual usage and dependencies must be verified before teardown.
- **Movie data:** User has no updated movie data and does not plan to update the GitHub dataset when movie data changes. Treat the checked-in dataset as the planned demo seed, not proof that it matches any live index or that no runtime writes exist. Review authoritative-source and recovery scope before teardown.
- **RabbitMQ events:** Search events should be preserved for 30 days, including across planned cluster teardown and recreation. The owner requires searches to continue if event storage is unavailable. Use nonblocking buffering, retries, monitoring and safe teardown checks, but event loss remains possible until a durable write succeeds; zero loss cannot be guaranteed under arbitrary failures. The existing queue's 24-hour TTL and drop-head limit are insufficient. Define exact guarantees, secure retention and deletion; test durable off-cluster storage, backup and recovery.
- **Movie-index snapshots:** Owner approved a planning target of at least 30 days per snapshot, keeping the last good copy longer when needed, including during shutdown, and a snapshot after catalog verification and before teardown, plus daily while the cluster runs. This is separate from event retention and not yet implemented; cleanup and last-good-copy validation remain to be designed and tested; spending is not approved.
- **Recovery:** User agrees to test recovery. Actual recovery, zero-data-loss coverage and recovery times remain unverified; use an isolated environment and obtain approval before any resources or destructive operations.
- **AWS plan and budget:** User reports a free-tier AWS account, but eligibility, credits, restrictions and remaining balances are unverified. The user confirmed a $50 per month target covering all AWS resources across both environments, including retained storage. Do not assume zero cost or create paid resources without an estimate and explicit approval.

### Open

1. Verify the owner-approved starting availability and recovery objectives in staging, and decide peak concurrency and latency requirements given scheduled shutdowns.
2. Beyond the movie dataset and 30-day RabbitMQ search events, what data must be preserved? Define event delivery guarantee, expiration semantics and recovery expectations.
3. How much staging capacity is needed, and what approval procedure applies to paid changes? Monthly session counts are unknown; use a per-run estimate with at least three hours plus an adjustable monthly formula.
4. What is the escalation and backup coverage when the owner is unavailable?

## Change log

| Date | Change | Evidence |
|---|---|---|
| 2026-11-27 | Created initial production-readiness plan; all phases unverified. | This document |
| 2026-11-27 | Recorded public-access goal and that the AWS budget is undecided. | User decisions; no deployment approved |
| 2026-11-27 | Recorded anonymous search and single-account constraint. | User decisions; staging availability and spending unconfirmed |
| 2026-11-27 | Recorded fewer than 50 daily visitors and autoscaling requirement. | User estimate; peak traffic and scaling limits unconfirmed |
| 2026-11-27 | Began Phase 0; documented baseline, candidate architecture, risks, cost worksheet and outstanding decisions. | [Phase 0 foundation](production-phase-0-foundation.md); exit approval pending |
| 2026-11-27 | Recorded zero-downtime goal, shared-cluster preference and user ownership of AWS costs, alerts and production approval. | User decisions; no deployment or budget approved |
| 2026-11-27 | Recorded zero-data-loss goal. | Data scope and achievable recovery design remain unverified |
| 2026-11-27 | User clarified movie data is also in GitHub; verified a tracked compressed dataset and loader in this checkout. | `data-loader/movies/movies.json.gz`, `data-loader/index-data.py`; live parity and restore unverified |
| 2026-11-27 | Replaced shared-cluster preference with separate clusters and an on-demand, minimum-cost interview demo. | User decisions; start/teardown procedure and costs unapproved |
| 2026-11-27 | Recorded minimum three-hour run when a cluster is needed. | Monthly run count not specified |
| 2026-11-27 | Prepared indicative three-hour cost scenarios and non-destructive recovery design; inspected tracked movie dataset. | [Cost and recovery draft](production-phase-0-cost-and-recovery.md); live data, recovery and costs unverified |
| 2026-11-27 | Expanded cost scenario for data transfer, logs, WAF, secrets, DNS, keys, backups and retained resources; documented optimizations and exclusions. | [Expanded cost example](production-phase-0-cost-and-recovery.md#5-expanded-example-transfer-protection-and-retained-resources); illustrative assumptions, not a bill |
| 2026-11-27 | Recorded one NAT selection, unchanged movie dataset, requirement to preserve RabbitMQ events, agreement to test recovery and reported Free Tier account. | User decisions; actual guarantees, eligibility and recovery remain unverified |
| 2026-11-27 | Recorded 30-day retention requirement for search events. | Retention and recovery not yet implemented or tested |
| 2026-11-27 | Designed candidate event retention and added isolated archive-before-ack prototype with six offline unit tests. | [Event retention design](security/search-event-retention-design.md); no integration, lifecycle, durable ingress, replay or real AWS test |
| 2026-11-27 | Owner prioritized uninterrupted demo search if event storage fails and agreed to continue on this session's current feature branch. | Nonblocking search introduces potential event loss; no deployment or merge authorized |
| 2026-11-27 | Added isolated S3 adapter prototype and five additional offline tests alongside the archive contract. | 11 offline tests passed; not wired, not deployed, AWS behavior unverified |
| 2026-11-27 | Added nonblocking bounded-buffer and injected-source replay prototypes with 12 additional offline tests. | 23 offline tests passed; in-memory only, no scheduler, durable checkpoints, deployment or real AWS/RabbitMQ validation |
| 2026-11-27 | Set EKS default and production example to 1.36; checked HCL parsing and static regression tests. | No Terraform plan, live upgrade or compatibility verification performed |

- The owner approved the availability and recovery targets as starting objectives; see [operational targets](production-phase-0-operational-baseline.md). They are untested, and this does not approve residual risks, AWS changes, spending or Phase 0 exit.

- Owner selected disposable Redis caching subject to verification and excluding raw search terms from future 30-day event archives. Existing logs and RabbitMQ messages still contain terms; log privacy needs separate review. Peak concurrency and monthly session count remain undecided; threat-model review discussion is requested. [Operational baseline](production-phase-0-operational-baseline.md).

- Load planning update: owner selected a 10-concurrent-visitor test scenario; request rate, duration and pass criteria remain open. Monthly staging and production run counts are unknown; one of each can be used only as an illustrative cost scenario, not an actual estimate, spending approval or ceiling.

- The owner selected removing raw search terms from application logs and live RabbitMQ messages, and replacing the Top search terms panel with an aggregate panel. This and the term-free 30-day archive are unimplemented; log retention and historical-data handling remain open. [Privacy review](security/search-term-privacy-review.md).

- Local-only privacy implementation now removes explicit search terms from backend logs and the versioned live-event shape, adds a strict prototype archive schema, and changes the dashboard to aggregate search types. Mocked tests do not prove deployed privacy or 30-day retention; legacy event consumers, historical data and live collection paths require review.

- Email operations planning: see [demo alerts and response](runbooks/demo-alerts-and-response.md). Proposed account-wide actual/forecast thresholds are $25/$40/$50 for a $50 limit; delivery and external monitoring are unverified. Legacy bulk PVC deletion instructions in the reviewed EKS-day/FinOps runbooks were replaced with data-safe planning gates. No AWS or Kubernetes action was performed.

**Event archive/replay local progress:** disconnected publisher-confirm and full-scan reconciliation candidates now have fake-adapter unit tests. An opt-in backend archive bridge now uses the publisher, but is not deployed; the publisher passed an owner-reported disposable local RabbitMQ drill, while durable marker storage and the real S3 integration remain unverified. Full-scan scheduling, replay-generation marker lifecycle, idempotent consumers, durable archive retention, monitoring and recovery drills remain open; event loss before durable archival remains possible. No phase is signed off by these tests.

**Local event composition:** the archive-before-confirm pipeline and replay have been exercised together using fake adapters, including a simulated restart. This does not connect the application or establish production retention, shutdown safety, broker delivery, or end-to-end deduplication; those gates remain open.

**Non-cluster event preparation:** an unwired, paginated S3 archive source candidate has fake-SDK tests; the owner reported a successful disposable local RabbitMQ confirm/return drill and cleanup; the agent environment did not run Docker. Neither establishes S3 or broker production behavior. A generation-scoped replay marker storage candidate now has fake-SDK tests, but its deployment and real S3 behavior, durable consumer deduplication, full application integration, shutdown handling, retention and real recovery validation remain open.

**Backend dependency audit:** `npm audit` reported four moderate findings in the development-only c8 → test-exclude → glob/minimatch chain; `npm audit --omit=dev` reported zero findings. npm proposed a major c8 upgrade. It was not applied automatically: c8 12 requires Node 20.19+ / 22.12+ while the backend currently declares Node >=20.0. Review compatibility and CI coverage before changing the supported version. Audit results are time-dependent.

**Local shutdown preparation:** the disconnected event worker can now quiesce new enqueues while retrying pending work and report a narrowly defined local buffer-drained state. This is not yet application shutdown integration, a safe infrastructure teardown gate, or evidence of event durability. A trial c8 11 upgrade passed Node 22 coverage tests but still reported four moderate development-chain findings, so the upgrade was reverted; no forced audit fix was applied. Runtime-only audit previously reported zero findings.

**Local broker recovery preparation:** the disposable RabbitMQ drill now includes a graceful restart of its own verified test container and checking a previously confirmed message after restart. The owner reported pulling through `940197a` and passing the updated local Docker drill, including graceful restart, consumption of the confirmed persistent synthetic event and removal of created resources. It does not test an abrupt crash, teardown/recreation, AWS or 30-day retention.

**Archive consumer preparation:** an unwired manual-ack consumer candidate and fake-adapter failure/redelivery tests now exist. The owner reported a successful disposable Docker drill after pulling `8a8e033`, including channel-close requeue following a simulated archive failure and duplicate IDs resulting in one synthetic in-memory archive record; created resources were removed. Durable archive configuration, integration, downstream side-effect deduplication, replay and retention verification remain open.

**Local legacy-event observability:** the backend now exposes aggregate metrics for eligible cache-miss publication attempts, unavailable broker skips, synchronous send errors and backpressure; candidate rules alert on skipped/error increments. Mocked tests verify fail-open responses and no search terms in metrics. These counters reset per process, omit cache hits/other search modes, are not publisher confirmations and cannot detect broker expiry/drop-head or establish 30-day retention. Prometheus scrape, rule evaluation and notification delivery remain unverified.

**Opt-in application archive integration:** the backend now has a disabled-by-default archive-first path with bounded in-memory buffering, conditional S3 writes, versioned confirmed publishing, fail-open search, sanitized metrics and a five-second local shutdown drain. Mocked application tests cover archive-before-publish, unavailable dependencies, a full buffer and missing configuration. The earlier version covered lexical cache misses only; a later mock-tested update extends archive-mode events to successful nonempty lexical, rerank, semantic and hybrid responses, including cache hits (excluding autocomplete). It has mock-tested archive-mode broker reconnect but no integrated automatic replay, cannot prevent pre-archive loss, and does not establish 30-day retention. S3/KMS, queue policy, consumer idempotency, lifecycle, shutdown, staging alerts and end-to-end behavior remain unverified. Enabling it requires the previously promised reviewed costed AWS plan and explicit approval.

**Reconnect and replay progress:** archive mode now retries broker disconnections with bounded backoff and surfaces stalled connection/cleanup, with mocked backend and supervisor tests. A bounded replay scheduler has fake-adapter tests but is deliberately not wired: multiple active replicas can replay duplicates, downstream durable idempotency and replay-generation lifecycle are unresolved, and scans have not been costed or verified in AWS. Legacy broker mode still has one connection attempt. No real broker reconnect or phase exit is verified by these tests.

**Event deduplication preparation:** a create-only Elasticsearch event-index adapter and scoped disposable ES drill have been added. Fake-adapter and local HTTPS tests exercise identical, concurrent, conflicting and ambiguous deliveries. The owner reported pulling through `c6d1ce6` and passing the disposable Elasticsearch 9.1 Docker drill: two unique synthetic records, ID conflict rejection, concurrent deduplication and tested out-of-scope identity denials; no cleanup failure was reported. It is not integrated into a deployed consumer; a pre-created stable concrete index, strict identity and auto-creation rules, lifecycle alignment and replay generation/singleton controls remain necessary. This is not evidence of durable AWS archival or 30-day retention.

**Local replay composition:** a callable replay service now combines scheduler, reconciler, marker contract and confirmed broker supervisor; an in-memory end-to-end test checks that a duplicate-safe index consumer retains one document. It is not deployed or connected to AWS, does not enforce singleton execution, and does not establish real storage, broker, consumer, retention or recovery behavior. Coordinated integration and staging verification remain open.

**Combined non-AWS replay drill prepared:** the disposable local ES/RabbitMQ harness now exercises the replay service and duplicate-safe event index together, with an in-memory archive and marker store. Mocked harness tests pass, but the combined Docker drill has not yet been run. It is not evidence of S3 durability, real 30-day retention, singleton enforcement, Kubernetes or production integration.

**Current movie recovery direction:** the owner agreed to defer scheduled movie snapshots for now and evaluate a GitHub-based rebuild instead. This is conditional on verifying live catalog parity and all mappings/configuration/dependencies, and proving recovery within two hours. None of that is yet established. Preserve any existing backups and do not change live snapshot policies or resources; the earlier snapshot-retention design remains the existing-backup preservation baseline until a replacement is proven and reviewed. The separate 30-day event archive requirement is unchanged. See [backup review](security/backup-architecture-review.md).

**Full-document local rebuild evidence:** the owner reported that the disposable Logstash/Elasticsearch catalog drill passed at commit `9217c20`: 6,959 IDs and full expected source documents, project mappings and three title searches; disposable resource cleanup was reported. A 12-input partial fingerprint matched that commit. Duration, live-index parity, external artifact immutability, inference, app-level search, AWS recovery and the two-hour objective were not established. Existing backups remain protected; this is not approval for teardown or production release. See [backup review](security/backup-architecture-review.md).

**Owner-supplied date:** the owner stated that today is 1 January 2027. This statement has not been independently verified here; historical dated records above have not been rewritten. It does not change the status of any test, approval, resource or retention requirement.

**Synthetic broker TLS evidence:** the owner reported the disposable RabbitMQ TLS drill passed: private-CA AMQPS confirmed a synthetic event; wrong CA, hostname and credentials were rejected; created disposable resources were removed. The drill was requested from commit `8687f50`, but the supplied output did not show the checkout commit or tool versions. This does not test mTLS, the full backend archive/S3 runtime, Kubernetes, AWS or 30-day retention. See [event retention design](security/search-event-retention-design.md).

**Owner-reported read-only Ohio inventory refresh:** selected counts were zero EKS clusters, EC2 instances (pending/running/stopping/stopped), NAT gateways (pending/available/deleting), ELBv2/classic load balancers, EBS volumes, Elastic IPs, owned EBS snapshots and CloudWatch log groups; Secrets Manager showed two secrets. The earlier confirmation attempt stopped without inventory. The successful excerpt did not include account ID or date. Preserve both secrets. This is partial and does not verify account-wide cost, other regions, buckets, all resources, data ownership, backup or recovery. See [grouped AWS proposal](runbooks/grouped-aws-execution-proposal.md).

**Extended AMQPS drill evidence:** the owner reported the extended disposable broker drill passed after the request to pull `dfea50d`: producer TLS accepted a synthetic event and rejected wrong CA, hostname and credentials; replay and consumer used AMQPS and produced one deduplicated fake-index record from live and replayed events; created resources were removed. Checkout commit and tool versions were not shown in the supplied output. S3 and Elasticsearch were in-memory fakes; this is not AWS, real index, Kubernetes or 30-day retention evidence. See [event retention design](security/search-event-retention-design.md).

**Offline staging plan screening:** `scripts/review-staging-plan.py` provides a conservative, unit-tested check for explicitly reviewed create-only addresses in a complete saved Terraform JSON plan. It does not inspect the actual account, state backend, resource attributes or costs and does not approve an apply. No real plan was generated or screened. See [Ohio staging review](runbooks/ohio-staging-resource-cost-review.md#optional-offline-plan-screening).

**Owner-reported billing review:** December 2026 account-wide estimated UnblendedCost was effectively zero; a monthly $1 COST budget was listed, not the approved $50 threshold. Alert settings/delivery and current-month cost remain unverified. The existing budget is preserved. See [Ohio staging review](runbooks/ohio-staging-resource-cost-review.md#owner-reported-billing-check).

**Owner-reported Ohio backend-free preflight:** at checkout `dfea50d`, Terraform 1.16.3 initialized without a backend and validated with AWS provider 5.100.0; EKS 1.36 reported standard support, and both planned EC2 types were offered across the three Ohio AZ names. Account identity was not present in the shared output, and capacity, quota, pricing and actual state isolation remain unverified. See [Ohio staging review](runbooks/ohio-staging-resource-cost-review.md#owner-reported-backend-free-validation).

**Owner-reported empty-state speculative plan:** after local account confirmation, the disposable copied staging root returned 78 creates, zero changes and zero destroys. This is not a real-state collision check, itemized cost estimate, resource-policy review, or approval to apply; no AWS resources were created. See [Ohio staging review](runbooks/ohio-staging-resource-cost-review.md#owner-reported-speculative-plan).

**Owner-reported ESO scope validation:** Terraform backend-free init and validate passed after the request to pull `c97e432`. Checkout hash and versions were not shown. This does not verify staging prefix selection or real IAM policy behavior; replan and access/denial tests remain required. See [Ohio staging review](runbooks/ohio-staging-resource-cost-review.md#eso-staging-scope-candidate).

**Owner-reported scoped empty-state plan:** zero secrets matched the proposed staging name prefix (including planned deletions), and the new speculative staging-prefix plan showed 78 creates. Effective IAM permissions, exact policy, actual state/backend, collisions and cost remain open; no AWS resources were created. See [Ohio staging review](runbooks/ohio-staging-resource-cost-review.md#eso-staging-scope-candidate).

**Staging-state bootstrap candidate:** an independent, unapplied S3 backend bootstrap root now exists with Ohio/account guards, versioning, encryption and public-access safeguards. Offline static tests only; secure custody/recovery of its own local state, IAM, live plan, costs and all existing-state protection remain required. The owner reported no collisions for the checked cluster/IAM prefixes or returned Ohio VPC CIDRs, and scoped ESO plan text was visible; these checks are partial. See [Ohio staging review](runbooks/ohio-staging-resource-cost-review.md#separate-staging-state-bootstrap-candidate).

**Owner-reported staging-state candidate validation:** backend-disabled Terraform init and validate succeeded after the request to pull `6804e19`; checkout hash and tool versions were not shown. No bootstrap state, AWS plan or bucket creation was reported. See [Ohio staging review](runbooks/ohio-staging-resource-cost-review.md#separate-staging-state-bootstrap-candidate).

**Owner-reported bootstrap speculative plan:** the isolated local-state bootstrap candidate produced a summary of six creates, zero updates and zero destroys. It was not applied; ownership, IAM, cost, exact plan and protection/recovery of bootstrap state remain open. See [Ohio staging review](runbooks/ohio-staging-resource-cost-review.md#separate-staging-state-bootstrap-candidate).

**Owner-reported budget notification details:** the existing $1 budget returned two ACTUAL notifications (thresholds 80 and 90, type not shown) and one email subscriber per notification; no forecast notification was returned. Delivery and a $50 budget remain unverified; no existing budget was modified. See [Ohio staging review](runbooks/ohio-staging-resource-cost-review.md#separate-staging-state-bootstrap-candidate).

**Bootstrap local-state backup unavailable:** the owner reported no encrypted backup location for the Terraform bootstrap's local state. Do not apply that bootstrap candidate. An unexecuted manual S3 alternative avoids this bootstrap state but still needs an independently protected, tested state backup, exact command/cost review and authorization; see [proposal](runbooks/staging-state-no-local-backup-option.md).

**Empty state-bucket operator candidate:** the owner approved the no-local-bootstrap-state direction in principle. `scripts/create-staging-state-bucket.py` provides a confirmation-gated, fake-AWS-tested candidate to create one new empty Ohio bucket only, with account/owner guards and no automatic cleanup. It has not been run against AWS or tested on Windows; it does not establish IAM isolation or backup, upload state, or approve a cluster. See [proposal and failure handling](runbooks/staging-state-no-local-backup-option.md#empty-bucket-execution-candidate).

**Owner-reported empty Ohio state bucket:** the owner ran the guarded bucket creation and the script reported settings verified. The bucket is empty per script scope; no state or application data was uploaded. IAM isolation, independently protected backup, recovery, cost and a separate backend review remain open. Do not initialize a backend into it yet. The creation record must be preserved. See [state-bucket proposal](runbooks/staging-state-no-local-backup-option.md#owner-reported-empty-bucket-creation).

**Owner-reported empty-bucket recheck and recovery design:** Ohio, versioning, public-access blocks and non-public bucket-policy status were reported verified; one-item version listing found no versions or delete markers. No independent IAM or backup proof. A [same-account, separate-role and bucket recovery candidate](runbooks/staging-state-recovery-candidate.md) documents explicit residual risks and is not implemented or authorized for AWS changes.

**Read-only Lambda rightsizing candidate:** the existing unwired Ohio cost-inventory Lambda now optionally reads account- and Project-tag-scoped Compute Optimizer EC2/EBS recommendations, including first-option EC2 and EBS configuration details, without making any sizing, enrollment or deletion changes. Classic ELB counts were added. The optimizer and schedule default off; real IAM, tag coverage, Terraform validation, pricing, Lambda/SNS execution and rightsizing remain unverified. Resource IDs appear in email only when the optional recommendation mode is enabled. See [cost-inventory module](../terraform/modules/cost-inventory/README.md).

**Lambda readiness preparation:** `scripts/lambda-cost-readiness.py` provides a user-confirmed, read-only Ohio enrollment, Project-tag count and SNS count check plus the existing account-wide budget's reported amounts. Fake-CLI tests pass. No real check is reported yet; the script cannot prove email delivery, Lambda IAM, exact pricing or actual Lambda behavior. See [cost-inventory module](../terraform/modules/cost-inventory/README.md#grouped-read-only-readiness-check).

**Owner-reported Lambda readiness:** at `eed6580`, 13 Lambda/optimizer tests and 3 readiness tests passed; standalone backend-free Terraform validation passed with AWS provider 5.100.0. The owner reported Optimizer Inactive, zero selected EC2/EBS and zero Ohio SNS topics/confirmed email subscriptions; the existing $1 budget reported $0 actual and $1.062 forecast. These are partial point-in-time checks. See [Lambda cost execution review](runbooks/ohio-lambda-cost-execution-review.md); no Lambda, topic or enrollment has been created.

**Encrypted Lambda notification preparation:** an optional SNS-scoped, same-account Ohio KMS identity-policy candidate and mock SNS success/failure tests were added. This does not configure an SNS topic/key policy or grant CloudWatch alarm access; effective IAM, encryption and both delivery paths remain untested. The owner later reported backend-disabled Terraform validation of this module in the grouped batch; effective permissions remain untested. See [cost-inventory README](../terraform/modules/cost-inventory/README.md#optional-encrypted-sns-publisher-access).

**API response hardening, local candidate:** backend responses now suppress the Express technology header and add `nosniff`, frame denial and a no-referrer policy; `/api` responses also use `Cache-Control: no-store`, including parser errors and CORS preflights. These are application-level controls, not proof of deployed ingress configuration. Public frontend responses, TLS, HSTS, an appropriate CSP, proxy/CDN behavior and end-to-end validation remain open; these headers do not replace abuse controls or authentication.

**Staging autoscaling preparation:** an unwired [HPA/PDB candidate](../kubernetes/security-staging-autoscaling-candidate/README.md) targets only the synthetic staging frontend and backend, with offline structural checks. It is not included in staging or GitOps and has not been applied. Metrics-server, node autoscaling, capacity, workload availability, PDB behavior and cost validation remain open; applying an HPA can increase replicas and spending. The backend API no-store rule also handles case-insensitive routes in local tests.

**Domainless HTTPS direction:** owner agreed to evaluate a CloudFront-assigned hostname; this is not deployment or risk approval. The [review](runbooks/domainless-https-review.md) records an important viewer TLS-policy limitation in AWS's current API documentation and the separate, unresolved trusted-certificate requirement for HTTPS to an origin. Origin security, costs, API caching, abuse controls and actual behavior remain gates.

**Node-autoscaler identity preparation:** an optional [IRSA module](../terraform/modules/cluster-autoscaler-identity/README.md) now specifies a single service-account trust and two tag conditions for scaling/termination permissions. This is not a controller installation, working autoscaler or effective IAM evidence; it can authorize node termination and must not be applied without a specific reviewed plan. Version-matched controller deployment, ASG tag values, IAM denials, metrics, AZ/PVC behavior, cost limits and live scaling tests remain open.

**Autoscaler controller configuration preparation:** an offline renderer now outputs Helm values for the AWS controller with exact cluster/role inputs, a required caller-verified image digest, and scale-down disabled by default. The chart declares a different default app version, so the explicit image override and compatibility must be reviewed. The renderer does not install metrics-server, apply a chart, verify image provenance or prove actual scaling. See [controller configuration review](../terraform/modules/cluster-autoscaler-identity/HELM.md).

**Frontend security-header preparation:** the nginx configuration now adds fixed `nosniff`, frame denial and no-referrer headers to frontend and nginx-generated error responses, including proxied API responses, while preserving backend `Cache-Control`. This has only a static test until the grouped suite runs; real nginx, CDN/ingress headers, TLS, HSTS and CSP remain unverified. It is not a public ingress implementation.

**Owner-reported grouped Windows local checks:** following the request to pull `86b379c`, the owner reported the batch summary: backend tests, frontend tests and build, Python suite, both generated-file checks, and standalone backend-disabled init/validate of the cost-inventory and cluster-autoscaler identity modules all passed. Python ran 280 tests in 678.278 seconds with 7 skipped; the skip reasons and checkout commit were not shown. Both temporary Terraform modules used AWS provider 5.100.0; Terraform CLI version was not reported. The prior separate Windows backend recheck reported 201 tests passed. These are owner-reported local results, not AWS, Kubernetes, real Docker integration, effective IAM, TLS origin, retention, recovery, alert delivery, cost or production-readiness evidence. No AWS state or resources were changed by the reported batch. See [batch scope](runbooks/local-readiness-batch.md).

**Local observability fix:** HTTP metrics now normalize case and the optional trailing slash consistently with Express, exclude equivalent `/metrics` scrapes, and count JSON parser failures before request parsing. The bounded labels still avoid raw paths and query values. This is local application-test evidence only; deployed metrics, CORS preflight accounting, ingress and alert delivery remain unverified.

**Archive client endpoint hardening:** the opt-in producer now ignores inherited AWS SDK endpoint URL overrides, consistent with replay. A local SDK test intercepts requests without network access and verifies an Ohio S3 hostname despite synthetic override variables; a mocked integration test verifies the producer client receives that setting. This does not prove DNS, TLS, proxy behavior, effective IAM, credentials isolation or S3 operation in AWS. Archive mode remains disabled/unverified for deployment.

**Accelerated retention evidence direction:** the owner requested skipping the 30-day waiting period and completing the remaining work as soon as possible. Do not delay other engineering solely to observe a 30-day clock; a short synthetic lifecycle/recovery test and reviewed configuration can provide limited early evidence, but cannot prove 30 days of operation or exact deletion timing. No archival retention configuration, existing backup, snapshot or state is authorized for deletion by this direction. Event durability, restore and privacy gates remain open, and any release before full-duration evidence requires explicit review of that residual gap.

**Archive/replay transport bounds:** both opt-in S3 clients now share Ohio region, endpoint-override protection and SDK connection/request/socket timeout configuration, with two attempts and timeout errors enabled. Local tests exercise a deliberately stalled loopback HTTP server and mocked producer configuration. A timeout can be ambiguous, retries can outlive a single timeout, and credential resolution or response stream consumption may still stall; monitor and test real IAM, network, recovery and shutdown behavior. This is not an AWS or durability proof.

**Optional autoscaler root integration:** the EKS Terraform root now references the cluster-autoscaler identity module behind a default-false switch, with explicit expected account and issuer/provider derived from that cluster. It installs no controller and must not be enabled without reviewed state, account, ASG tag and plan checks. The grouped local runner now prepares an isolated source-only copy to validate the EKS root with its backend disabled. The owner later reported backend-disabled validation of this root in the grouped batch; it has not had a fresh AWS plan. Earlier owner-reported 78-create plans were for older commits and cannot approve these changes.

**AWS-only entrypoint safety:** the legacy local-cluster `bootstrap.sh` has been replaced with a fail-closed notice; it creates or deletes nothing. The main README no longer tells operators to run that bootstrap or a bare Terraform apply, and flags existing GitOps as unreviewed. Older local-cluster walkthroughs carry prominent historical/do-not-execute warnings; historical references remain in other documents and tests, so this is not a claim that every legacy reference has been removed. Actual AWS staging still requires a new reviewed, isolated deployment procedure.

**Legacy EKS bootstrap safety:** `scripts/bootstrap-eks.sh` is disabled without an override because its Helm and GitOps actions can install legacy, unreviewed workloads and create billable resources. The old EKS day runbook is historical, not a deployment procedure. This guard does not disable other deployment paths or replace a reviewed staging bootstrap.

**Root Terraform input safeguards:** the root now declares Terraform >= 1.9 for cross-variable validation and rejects invalid IPv4 and all `/0` EKS public endpoint CIDRs, including noncanonical host addresses. A provider-free disposable input-guard test is included in CI and the local batch. The owner later reported the provider-free input checks and backend-disabled full root validation passing; a fresh reviewed isolated AWS plan remains open. Narrower or combined CIDRs still require human access review.

**Owner-reported expanded Terraform/local checks:** following a successful pull to `974d2a4`, the owner reported the grouped Windows batch passed: backend tests, frontend tests/build, generated-file checks, and Python 289 tests in 714.020 seconds with 7 skips. The provider-free root input guards passed, as did backend-disabled init and validate of the EKS, FinOps and staging-state-bootstrap roots and six standalone candidate modules (cost-inventory, cluster-autoscaler-identity, event-archive, event-archive-identity, movie-snapshot-repository and snapshot-irsa). The EKS root includes bastion; AWS provider 5.100.0 was installed in each temporary copy. Terraform CLI version, exact final checkout commit and Python skip reasons were not independently shown. This is owner-reported local validation, not an AWS plan, state recovery, deployed IAM or controller proof. No infrastructure change or spending was authorized by these checks.

**Owner-reported Terraform formatting:** after pulling formatting-only commit `33fab6d`, the owner ran `terraform fmt -check -recursive terraform/` successfully with Terraform 1.16.3 on Windows. This verifies formatting, not a fresh AWS plan, deployment or effective IAM.

**Event index preflight hardening:** the opt-in consumer now refuses to connect to the broker unless the returned concrete index metadata has no aliases and exactly the expected strict five-field mapping. Mocked tests cover rejected mappings and startup behavior. This is a point-in-time check, not an index lifecycle lock or proof of effective privileges, durable events or actual Elasticsearch compatibility; real integration and coordinated deployment remain open.

**Archive duplicate verification:** the optional S3 producer now asks for the S3-stored full-object SHA-256 checksum and verifies it, the object length and metadata before accepting a conditional duplicate. Local fake-S3 tests exercise corrupted content with unchanged metadata, missing checksums and composite checksums; old objects without the expected checksum fail closed. Real S3/KMS permissions and response behavior, lifecycle races, IAM, and replay/recovery remain unverified; this is not 30-day retention evidence.

**Event preflight test preparation:** disposable Elasticsearch/replay drills exercise the actual index preflight with a synthetic scoped metadata privilege; an official-client loopback TLS mock passes locally. The owner later reported the combined real Elasticsearch/RabbitMQ replay drill passed (details below); this cannot establish AWS IAM, retention or recovery.

**Archive checksum transport test:** a loopback synthetic HTTP server now exercises the actual AWS SDK request/response path for conditional PUT followed by checksum-mode HEAD and a confirmed duplicate. It verifies request headers and parsed checksum locally; this is not real S3, IAM/KMS, network TLS or retention evidence.

**Anonymous search rate safeguard:** an opt-in per-process aggregate token bucket now covers search/autocomplete before JSON parsing and emits a bounded 429 metric, with local unit and HTTP tests. It does not depend on client IP or event-storage availability. It is disabled by default; fairness, edge abuse controls, replica-wide behavior, threshold selection, actual traffic and staging validation remain open. An attacker can exhaust the shared allowance, so it is not a complete abuse defense.

**Synthetic event-worker restart control:** generated staging worker scaffolds now use suspended `batch/v1` Jobs with zero failure retries, one parallel slot, invalid images and disabled flags. This is intended to reduce hot loops; it is not a singleton, poison quarantine, deployment approval or proof of Kubernetes Job behavior. Explicit alerting, reviewed operator replacement, AMQPS, S3, identity and real lifecycle tests remain open. Never apply over existing Deployments without a reviewed migration.

**Synthetic event-worker alert candidates:** unwired Prometheus rules and a response runbook cover failed Pods and successful completion for the two named staging Jobs. They require a selecting Prometheus, kube-state-metrics and a tested notification route. Missing or suspended Jobs, Pending/stuck Pods, absent metrics, an absent monitoring stack and alert delivery are not detected by these rules; no Kubernetes validation or deployment has occurred.

**Synthetic staging core schema check:** 32 generated staging/autoscaling core resources, including the two suspended Jobs, passed bundled strict Kubernetes 1.36 schema validation locally. The reusable check is in the local batch and CI. Schema conformance is not API-server admission, Kustomize rendering, CRD validation, network enforcement, actual Job behavior or deployment evidence.

**Synthetic staging policy model:** offline tests now check intended pod-to-pod paths, denied paths and DNS egress against the current generated policy subset, including empty-peer semantics. They fail closed for unsupported constructs. They do not validate CNI enforcement, Service NAT, node/host traffic or real networking.

**Owner-reported grouped local service run:** after the grouped pull request, the owner reported all 32 synthetic staging core schema checks and the staging Kustomize render passed. The disposable real Elasticsearch/RabbitMQ replay drill passed with the real consumer index preflight, verified HTTPS to Elasticsearch, duplicate-safe synthetic indexing, and poison-message halt and requeue. Replay used an in-memory archive/marker store and plaintext loopback RabbitMQ. The following separate AMQPS Docker drill failed with a generic sanitized message after its disposable broker was created and reported cleanup; no exact cause or completed AMQPS sub-checks were visible. Checkout commit and tool versions were not independently shown. No AWS, Kubernetes runtime, real S3/KMS, retention or recovery conclusion follows.

The AMQPS harness now reports only fixed, allowlisted progress messages and a bounded phase on failure; its fake S3 duplicate response also reflects the current checksum contract. This makes the next diagnostic safer but is not a demonstrated fix for the unknown failure. No credentials, message content or raw exception output should be shared.

**Owner-reported AMQPS rerun:** after the request to pull `35eebe1`, the owner reported both fixed PASS lines: confirmed synthetic publish over private-CA AMQPS with wrong CA, hostname and credentials rejected; and replay plus consumer over AMQPS yielding one fake-index record from live plus replayed events. The script reported removal of created disposable resources. The supplied output did not show the checkout commit or tool versions. The earlier generic failure's cause remains unknown; a later pass does not establish its cause. This run used a single-node broker and in-memory fake S3 and Elasticsearch, not real S3/KMS, client certificates, Kubernetes, AWS or retention proof.

**Offline cost-envelope worksheet:** an incomplete template and a calculator now require explicit operator-supplied estimates for account-wide existing charges, proposed services and contingency. It rejects missing categories and invalid numbers, and rounds the total upward. It does not obtain AWS prices, verify billing, ensure the values are complete, enforce the target or authorize changes. The staging estimate and approval package remain open.

**Owner-reported account-wide cost output:** Cost Explorer returned effectively zero UnblendedCost for the preceding 30 days, partly estimated. This is a point-in-time result; the account identity was not independently verified. It is not a forecast, an inventory or authorization for spending; refresh billing before spending.

**Consolidated staging approval package:** [the blocked draft](runbooks/staging-approval-package.md) brings together state/recovery, resource inventory, security, archive, ingress, costs and cleanup. Backend examples now contain empty bucket/key fields instead of selecting an existing state bucket, and explicitly request S3 lockfiles; Terraform may prompt for missing values and the examples are not an initialization procedure. No recovery implementation, completed price estimate, current isolated-state plan, deployment or approval is implied.

**Local synthetic state recovery drill:** a new local-only Terraform drill creates a built-in synthetic resource in temporary local state, verifies a copied state's SHA-256, corruption rejection, lineage/serial and Terraform interpretation after restore. Mocked orchestration tests pass, and the owner reported the real local Terraform synthetic drill passed after being asked to pull `a5bda7e`; exact checkout and Terraform version were not shown. This is neither independent backup nor S3, IAM, locking, real-state or cloud recovery evidence.

**Unwired state-recovery bucket/identity candidate:** a separate standalone Terraform module proposes a new versioned SSE-S3 bucket and differently trusted backup/recovery roles scoped to a prospective staging state key and recovery prefix. Static tests cover declared guardrails. After the request to pull `2cac00d`, the owner reported backend-disabled standalone Terraform init and validation succeeded; exact checkout and Terraform/provider versions were not shown. All AWS IAM/backup/restore tests remain open. It does not enforce unique copies or independently protect against account/region compromise, and lacks protected state for its own provisioning. Do not apply or use real state based on the candidate.

**Unwired versioned state copy adapter:** mock and synthetic loopback-SDK tests now cover explicit source/destination versions, bounded bytes, conditional SSE-S3 write, expected-owner headers, verified readback and ambiguous-write failure handling. It is not wired to any worker, CLI, credentials or AWS resource and cannot enforce caller locking, endpoint/retry configuration or protected records. No AWS S3/IAM/recovery test or actual state backup occurred.

**Grouped read-only staging preflight:** a single-account-confirmation runner now groups existing Ohio inventory and budget/notification checks with selected live Price List API EC2 rows, without writing to AWS or disclosing secret/state contents. Mock tests validate account rechecks and reject ambiguous/tiered price results. The owner reported the grouped read-only run completed: selected Ohio resources were zero except two preserved secrets; the $1 budget had $0 actual and $1.062 forecast; and selected EC2 prices produced a $0.9786 five-hour subtotal. Ohio SNS counts were zero, not evidence about direct budget-email subscribers. Actual account, checkout and versions were not independently shown. The illustration excludes many mandatory costs and is not a complete forecast or approval.

**Production build inputs:** Dockerfile-specific context allowlists and sensitive-path exclusions reduce unrelated local file exposure, and both production npm installs now suppress lifecycle scripts. Host-side tests confirmed backend production dependency imports and a frontend build from isolated inputs; static guard tests are in CI. Actual Docker context behavior, resulting image contents, container startup, immutable image digests and live deployment remain unverified. Allowed source files must still be reviewed for secrets.

**Grouped image build drill:** a disposable Docker harness now builds both production images from clean tracked source copies and checks the non-root users, selected synthetic secret-file exclusions, backend imports and frontend index. Mock orchestration tests pass, and the owner reported both actual local image builds and synthetic checks passed after being asked to pull `a9d4f3b`, with confirmed disposable containers and image tags removed; exact checkout, Docker version and image digests were not shown. The sandbox lacks Docker; base-image downloads/build caches may remain. This is not provenance, a complete secret scan, application startup, staging or AWS evidence.

**Backend shutdown bound:** the public process now begins shutdown once, gives the combined HTTP/archive/dependency cleanup a 15-second deadline and exits nonzero on deadline or cleanup failure. A late legacy broker connection is closed rather than attached after shutdown; archive initialization also checks the shutdown flag after its asynchronous import. Local mocked tests cover the deadline, duplicate signals and late broker connection. A blocked JavaScript event loop or a shorter orchestrator grace period can defeat the deadline; forced termination can interrupt search and lose unarchived events. Real container/Kubernetes termination, graceful-drain timing and S3/broker failure recovery remain unverified.

**Idle backend SIGTERM drill:** the disposable real-ES `--backend` Docker drill now checks that the successful backend exits cleanly after SIGTERM with its synthetic broker unavailable. Offline orchestration and deadline tests pass; the owner also reported the updated real Docker backend/TLS test and idle SIGTERM check passed after being asked to pull `24f3d90`. No cleanup failure was reported; exact checkout and tool versions were not shown. It does not test active archive/S3 drain, a hung event loop, Kubernetes termination or zero loss.

**Frontend-extended synthetic stack drill:** the owner reported a subsequent local Docker pass after an earlier lookup failure with an unknown HTTP status. The rerun served frontend HTML and proxied anonymous search to the synthetic TLS-backed backend, while Logstash, Kibana and scoped identity checks passed concurrently. This is HTTP routing, not a browser test; Elasticsearch is single-node and data is synthetic. No cleanup failure was reported, but explicit cleanup completion, checkout hash and tool versions were not shown. The earlier failure remains unexplained. This does not establish Kubernetes, AWS, public HTTPS, retention or production readiness. See [local security drill](runbooks/phase-1-local-security-drill.md).
