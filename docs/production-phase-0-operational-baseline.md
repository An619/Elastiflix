# Phase 0 — operational targets, baseline and threat model

**Status: owner-approved limited Phase 0 planning baseline; not approved for deployment.** The $50/month budget and ownership are confirmed. The user approved the proposed availability and recovery targets as starting objectives; they are not demonstrated capabilities or guarantees. The user owns security review, operations/on-call, backups, costs, alerts and release approval. Only a partial, owner-reported read-only AWS inventory has been collected; no complete inventory, Terraform plan, recovery drill, security assessment, or deployment was performed. No cloud spending, exposure, teardown or deployment is authorized by this document.

## 1. Budget and operating model

- Budget target: **US $50 per calendar month** for all AWS resources across staging and production, including retained storage. Calendar-month interpretation is proposed for billing alignment; confirm if a different period is intended. Existing account resources, data transfer, setup/teardown, taxes, other environments and retained services all count toward this target to the extent billed by AWS. This is a target, not proof that the architecture will fit.
- Two separate on-demand clusters in one AWS account, normally run at different times, at least three hours per run. Expected number of runs remains unknown. Intentional downtime outside demo windows is acceptable. One NAT per cluster is selected, with a single-AZ dependency.
- Before any paid activity, update a regional estimate with live resource inventory, session counts, actual prices, remaining credits, retention and safety margin, then get explicit approval. The existing cost model is illustrative and incomplete. A sample cost per run cannot establish how many runs fit within $50.
- Proposed alerts: actual and forecast spend at $25, $40 and $50 to the owner's verified contact; verify billing/notification permissions and test delivery after authorization. AWS Budgets alerts are delayed notifications, **not spending caps**. Review Cost Explorer and residual resources after each session; never automatically delete state, backup, keys or data to save cost.

## 2. Approved starting availability and recovery objectives

The user approved these measurable starting objectives; they are not assurances. They do not override the user's goal of zero downtime and zero data loss, nor the priority that search continue during an event-storage outage. Measurements and failure tests in staging must establish feasibility; missing instrumentation or insufficient observations means **not verified**, not a pass.

### Availability

- **Scope:** the public anonymous movie-search journey during explicitly scheduled demo windows, after readiness checks pass. The owner records window start/end; startup before readiness and planned shutdown outside that window are excluded, but failures and maintenance inside it are included. No continuous availability is claimed.
- **Approved starting SLO:** at least 99% successful eligible synthetic searches during each window, sampled once per minute from outside the cluster, plus no continuous search outage longer than five minutes. A successful sample reaches the public entry point, executes a representative search and returns the expected valid result within 5 seconds. Count timeouts, wrong results, and failed or missing expected samples as failures; record synthetic-monitor outages separately and investigate rather than silently treating them as success. For short demos, one failure has a large effect; record the numerator, denominator and longest outage for every window, not just a percentage. This is an approved starting operational objective, not a guarantee.
- **Degradation:** inject an archive/storage outage in isolated staging; searches must remain functional without waiting for archive recovery, while a clear degraded alert is delivered. Event loss before durability remains possible. Single-node datastore, one NAT, single account and region may cause longer outages; no AZ-loss or account-loss availability is promised.
- **Performance and scaling:** the five-second synthetic threshold is the approved starting sample pass/fail threshold, not a measured p95/p99 latency SLO. Test realistic queries and agreed peak load, HPA, node provisioning and datastore limits before selecting capacity. Fewer than 50 visitors/day is an estimate, not a peak-concurrency specification.

### Recovery

RPO is the maximum age of data potentially lost relative to the failure; RTO is elapsed time from declaring the recovery incident to a validated search or data availability. The targets below apply to an isolated staging drill, using resources and backups independently retained from the cluster; they are not achieved today.

| Data/service | Starting objective and scope | Validation and limitations |
|---|---|---|
| Search service and movie index | RTO ≤ 2 hours from incident declaration to a validated representative search after a single-cluster failure. For the unchanged Git seed, RPO 0 relative to the selected immutable dataset revision, **only if** that revision is confirmed authoritative and retrievable. | Verify live index parity and configuration read-only first. Restore into a new isolated index/cluster; compare counts and representative searches before cutover. Any index-only changes remain unprotected until separately inventoried and backed up. An older baseline loader deletes its target index; the feature-branch change refuses existing targets and passed a synthetic Docker test. Neither is approved to run against a live index. Regional/account failures are outside this proposal until a tested independent recovery design exists. |
| Search events already durably archived | Target RPO 0 for objects confirmed durably stored before failure; RTO ≤ 2 hours to make retained events accessible and replay them after storage/cluster recovery. Retain eligible events for 30 days across teardown. | Needs verified archive integrity, lifecycle, encryption, replay, deduplication and a drill with actual AWS and RabbitMQ. This is a target conditional on survival of the independent archive, not a guarantee against account/region loss or accidental deletion. |
| Search events not yet durable | No finite loss bound is currently guaranteed. The nonblocking volatile buffer may lose accepted events on crash, overload or prolonged outage; existing events are generated only for cache-miss searches. | Record rejected/dropped/pending counts and alert; safe shutdown should drain and verify durable copies or require explicit risk acceptance. The 30-day retention clock cannot protect events never written. Agree coverage of all search endpoints before implementation. |
| Terraform state and deployment configuration | Proposed RPO: latest successfully committed state/configuration; RTO ≤ 2 hours to retrieve and verify state and Git release configuration, separate from cluster rebuild time. | Confirm actual state backend, versioning, access and independent backup. Never overwrite, migrate or delete live state as part of the drill. Git does not replace Terraform state or secrets. |
| Secrets and encryption keys | RPO: no loss of required existing versions/keys; RTO ≤ 2 hours for authorized recovery/access after a cluster-only failure. | Inventory secrets and key dependencies without exposing values; test authorized access/rotation and recovery. Key deletion or account compromise can defeat recovery. |
| Redis and observability | The owner chose to treat Redis as a **disposable cache**, with cold start acceptable after search recovery, provided no authoritative data is stored there. Logs/metrics recovery and retention are unapproved and must be classified. | Confirm actual usage, log privacy and operational requirements before teardown. |

Measure incident start, data point age, recovery completion and verification results. Drill: obtain approval and estimate; inventory data/state and last known good backups read-only; create isolated staging resources and restore without touching production; verify counts, selected search results, event IDs and 30-day retention, permissions and alerts; record measured RPO/RTO, failures and cost; review and clean up only with an approved data-safe plan. A failed drill is evidence to revise the design, not permission to weaken retention.

## 3. Environment and release baseline

### Evidence observed in this checkout

- Session branch `arena/f061f6e9-elastiflix`: local reconciliation commit `570e65d3c50292977abf0febf61ec3386bcc8a30` merges the published branch tip `35cf53d0d5584af38d4b3fed8b8ecfdc939b9d33` with reviewed-for-conflicts `main` tip `9cb2501f495495479fde892e63359aaa3c777a36`. A merge-tree simulation found no textual conflicts. The reconciliation and subsequent planning/SLO changes are not yet an approved release and must not be deployed as one. Remote references can change.
- User reported **24/24 passing** offline Node tests on their laptop for the event prototypes and static EKS-version assertion. This is self-reported test evidence, not an AWS integration test.
- Terraform working-tree default and production example specify EKS 1.36; no Terraform validation, plan, live deployment or workload/add-on compatibility check has been performed. Default/example region is `us-east-2`, not a confirmed deployed region.
- Repository Terraform describes a VPC with three public/private subnet pairs, managed EKS nodes and optional bastion. Dev selects one NAT; production selects one per AZ, which conflicts with the owner's one-NAT production choice. The default node group has desired two nodes, min one and max three; autoscaling end-to-end is unverified.
- Repository workload manifests configure frontend/backend replicas and HPAs; Elasticsearch is single-node with security/TLS disabled; Redis and RabbitMQ are single replicas. Current AWS ingress manifest is internal/HTTP. These configurations are **not** proof of live resources and are not an approved public production configuration.
- The tracked movie seed is `data-loader/movies/movies.json.gz`; previously inspected as 6,959 distinct IDs and SHA-256 `70f31bc2452f461be3fdbc977d2a7793b3a5a290e769535a2013f5df746ec3ea`. Live parity and ability to restore are unverified. Event prototype files are isolated and not wired to the running app. Existing RabbitMQ queue uses 24-hour TTL and 10,000-message drop-head; current publication is best effort.

### Required live inventory and release evidence (not yet collected)

Use the [read-only inventory runbook](runbooks/aws-read-only-baseline.md) from an authenticated machine, and avoid recording secret values: record account/region and caller identity, cluster and VPC inventory, load balancers/NATs/IPs/volumes, state backend and versioning/locking, secrets/key identifiers and access boundaries, DNS/certificates, storage/backups/retention, alarms, budgets and monthly charges. Verify staging/production identities, separate state and secret paths, permissions and isolation. Capture findings and date securely; no state contents or credentials in Git. Review the local reconciliation and agree a reviewed commit SHA and Terraform inputs before any plan. Run a reviewed plan only after authorization; no apply is implied. An actual live baseline and an immutable release cannot be truthfully marked complete before these steps.

## 4. Threat model

### Scope, assets and boundaries

Anonymous internet visitors submit searches through a proposed public HTTPS ingress to frontend/backend, Elasticsearch, optional Redis and RabbitMQ. A proposed nonblocking dispatcher archives events outside the cluster and can replay them. GitHub/CI/GitOps and operator identities manage configuration, images and AWS/EKS; monitoring and backups cross into AWS services. Trust boundaries: untrusted internet to ingress; application to internal stores; cluster to AWS archive/secrets/state; staging to production; and CI/operator identity to deployment infrastructure. The external archive, hardened public ingress and recovery paths are proposed, not proven existing components.

Assets: search availability; potentially sensitive search terms and event records; movie index and seed; Terraform state and backups; credentials, encryption keys and cloud account; release artifacts; billing and audit records. Adversaries include anonymous abusers, malicious or compromised users/dependencies, compromised CI/credentials, misconfigured workloads and accidental operator action. Single-account compromise can span both environments. Priorities below are initial qualitative assessments, not accepted residual risk.

| Threat / boundary | Impact and initial priority | Required controls and evidence |
|---|---|---|
| Malicious or expensive public requests, oversized input and bot floods | Search outage or unbounded cost; high | HTTPS, request size and query limits, rate limiting/abuse controls, resource ceilings, budgets and representative load tests. Alerting alone does not cap spend. |
| Internet or lateral access to Elasticsearch, RabbitMQ, Redis, EKS API or dashboards | Data exposure or manipulation; critical | Private networking, least-privilege IAM/RBAC, authenticated admin, TLS, secrets management and network policies; test denied access from internet and wrong identities. Current Elasticsearch manifest has security/TLS disabled. |
| Sensitive search terms in logs/events | Privacy leak or excessive retention; high | Classify and minimize data; restrict access, encrypt in transit and at rest, apply 30-day event lifecycle and approved log policy, document notice/deletion requirements and test access and expiry. |
| Compromised CI action/image or GitOps privilege | Unauthorized deployment or credential theft; high | Full-SHA/digest pinning where possible, reviewed changes, scoped CI identities, artifact scanning/provenance, protected releases and rollback tests. PR #118's Sonar job was skipped; do not regard its action as verified. |
| Shared AWS account or staging credentials affect production | Cross-environment access, deletion or billing exposure; high | Separate clusters, roles, secrets and state permissions; deny cross-environment access and test negative paths. Shared account/root and quotas remain common failure domains. |
| Accidental deletion, destructive loader, ransomware or key loss | Irrecoverable index, events, state or backups; critical | Independent protected and versioned backups, restricted deletion, key protection, non-destructive restore to new index, tested recovery and explicit teardown approval. No live restore evidence exists. |
| Event-storage outage, archive failure or crash before persistence | Lost analytics despite successful searches; high | Fail-open search, bounded queue, alert on failures/drops, durable archive and replay, deduplication and safe teardown. No zero-loss guarantee before durable storage; measure this gap. |
| AZ failure, node exhaustion, single-node dependency or over-scaling | Demo search outage; high | Explicit one-NAT/single-account risk, capacity bounds, workload readiness, resilience design and staging failure/load drills; do not claim HA from multiple replicas alone. |
| Alert delivery failure or operator unavailable | Longer outage, missed loss/spend; medium/high | Verified notification destination, end-to-end alert test, runbooks and documented backup coverage/escalation. |

**Review and acceptance:** User is risk owner and security reviewer. All risks remain open; no residual risk or exception is accepted merely by recording it. Before public deployment, review design and controls, perform applicable positive and negative tests, document remaining risk, owner, decision, expiry and compensating controls. Treat recommendations as proposed controls, not evidence that they exist.

## 5. Phase 0 review gate

The owner explicitly approved a limited Phase 0 planning sign-off with partial Ohio inventory, the $50 target and `4eb0d47` as a planning candidate. Full inventory and a reviewed production release are deferred to later release gates, not satisfied or waived for deployment. Open threat-model risks and implementation/testing remain; no residual risk, AWS spending, deployment or merge to main was approved. Objectives may need revision after cost and feasibility tests; changes require owner agreement.

### Local implementation progress

An offline [demo-window SLO evaluator](demo-window-slo-evaluator.md) can score recorded one-minute synthetic evidence and estimate consecutive failed-slot duration. Its sampled result cannot prove continuous uptime between probes. This is not an external monitor or an implementation of recovery, event retention, alert delivery or a live AWS deployment. Unit and CLI tests exercise sample failures and invalid evidence; AWS resources and the running demo remain unchanged.

### Owner-reported AWS inventory (partial)

The owner ran read-only AWS CLI queries and reported, for `us-east-2`: 0 EKS clusters, 0 NAT gateways in pending/available/deleting states, 0 ELBv2 load balancers, and 0 EBS volumes. The owner also reported 1 S3 bucket from an account-wide `list-buckets` query. These are user-reported point-in-time counts, not independently verified evidence. They do not cover other regions, classic load balancers, EC2 instances, public addresses, snapshots, DNS, secrets, logs, budgets, state configuration, bucket contents, bucket region or retained costs. At that point the bucket's purpose and protection were unknown; later owner-reported findings are recorded below. Do not modify or delete it. This partial inventory is not a complete environment or recovery baseline.

The owner subsequently reported 0 EC2 instances in pending/running/stopping/stopped states, 0 Elastic IP addresses, and 0 self-owned EBS snapshots in `us-east-2`. These are also point-in-time, user-reported counts and do not establish that other regions or billable services are empty.

The owner reports that the single listed S3 bucket is located in `us-east-2` and `get-bucket-versioning` returned `Enabled`. At that point bucket purpose, contents, lifecycle, encryption, permissions, locking and restore capability remained unverified; subsequent owner confirmation is recorded below. Versioning alone is not a tested backup and does not establish that Terraform state or events are protected.

The owner confirmed that the listed bucket is their Terraform state bucket. At that point the state object keys, state version history, locking, access controls, recovery and other bucket contents had not been independently verified; later owner-reported key observations are recorded below; versioning alone does not demonstrate recoverability. Preserve the bucket and do not modify its contents without an approved plan.

The owner reports that a read-only `head-object` request found `eks/dev/terraform.tfstate` with a content length of 1,177 bytes, and the same request for `eks/production/terraform.tfstate` returned 404. This establishes neither the contents nor health of the dev state; the production example key's 404 does not rule out state at another key or in another backend. No state contents were retrieved. Do not modify, replace, delete or initialize against these objects without a reviewed plan.

The owner reports that listing current object keys ending in `.tfstate` in this bucket returned only `eks/dev/terraform.tfstate`. This does not exclude noncurrent versions, other file names, other buckets/backends, or state held elsewhere. The dev state contents and recovery have not been examined. The bucket must remain untouched pending an approved plan.

### Additional owner decisions

- Redis may be treated as a disposable cache, provided no unique or authoritative data is stored in it. Verify actual usage and dependencies before any teardown or deletion; no deletion is authorized.
- The owner is not yet sure of peak concurrent visitors or the number of monthly cluster runs. Use adjustable scenarios, not invented commitments; load-test capacity and refresh the complete cost estimate before paid deployment.
- The owner chose to exclude raw search terms from future 30-day event archives. This decision has not been implemented; the current backend sends raw terms in RabbitMQ messages and logs them. The Top search terms dashboard uses logs, separately from RabbitMQ events. Log handling and dashboard changes require separate privacy review; do not claim logs or all search paths are sanitized.
- The owner wants to discuss the threat model before marking it reviewed. All risks remain open; no security sign-off, exception or deployment approval is implied.
- Repository planning baseline: branch commit `b50d77d7ef16a4e5e23032bc7fcbc25900e5c168` was pushed and owner reported 7/7 SLO evaluator tests passing on their laptop. It includes `main` at `9cb2501f495495479fde892e63359aaa3c777a36`. This is a planning baseline, not a reviewed or approved deployable release.

### Local loader safeguard (not deployed)

The feature-branch `data-loader/index-data.py` refuses an existing target rather than deleting it, validates a nonempty seed and distinct valid IDs before creating an index, and fails when bulk operations report errors or an incomplete result count. Offline fakes and an owner-reported synthetic Docker integration run cover these paths. This intentionally changes repeated invocations: use a new index name instead of replacing an existing one. An interrupted or failed load can leave a partial new index, which must not be cut over automatically or deleted without approval. The separate Logstash ingestion path, older published versions and any deployed workloads are unchanged. The synthetic Docker test is not validated recovery, an alias-cutover mechanism, a backup or zero-downtime proof.

The owner attempted the isolated Docker loader integration test on Docker Desktop. It stopped at the published-port safety check before Elasticsearch readiness or any loader tests; cleanup was attempted and no cleanup failure was reported. This is not a passing integration test. The exact Docker port binding was not included in the original error; a local diagnostic change reports it while continuing to reject non-loopback bindings. No Minikube cluster deletion is required by this test.

A second owner-reported attempt stopped before loader tests with empty published-port bindings (`[]`). Docker documents and its maintainers describe cases where a container attached only to an internal network has no gateway for publishing ports. The harness was changed locally to use a dedicated regular bridge, while keeping loopback-only binding validation and cluster identity checks. The test container can now make outbound connections. That revision was later run on Docker Desktop; the owner-reported result is recorded below.

### Owner-reported Docker integration result

The owner ran `data-loader/integration-loader-docker.py` on their laptop after updating to branch commit `525c4a1`. The output reports PASS for synthetic new-index creation, refusal of an existing index, rejection of duplicate IDs and an actual Elasticsearch bulk mapping failure; it reported removing the disposable test container, with no cleanup error in the supplied output. The test used Elasticsearch 9.1.0 and synthetic data, not AWS or the real movie dataset. Docker Engine version was not included in the supplied output. This does not demonstrate production security, backups, full restore/cutover, recovery objectives or zero downtime.

### Synthetic recovery candidate validation

A new local comparison helper checks a complete synthetic candidate search response for timeouts, shard failures, truncated totals, missing/extra/duplicate IDs, wrong index and document changes; it never changes any index or alias. The disposable Docker harness now loads a separate candidate, checks its synthetic documents and a representative Elasticsearch title query, and confirms a test alias continues pointing at the original synthetic index. It does not perform an alias cutover. The owner reported a passing Docker Desktop run at branch commit `be299cb`: the candidate documents and synthetic search passed and the synthetic alias remained unchanged, followed by the existing loader checks. Cleanup was reported with no error in the supplied output. It is deliberately limited to a complete single-page synthetic search and must not be used as a production gate: source authority, consistent pagination, mappings, representative application searches, live writes, backups, approval, safe atomic cutover, rollback and timed recovery still require a reviewed design and real tests.

### Owner-reported local full-catalog Logstash test

Prepared `data-loader/integration-catalog-docker.py` to use the checked-in dataset and the unmodified project Logstash movie pipeline and template on disposable local Docker containers. Repository inspection found that, after line-ending normalization, the corresponding Kubernetes ConfigMap entries matched those source files at the reviewed branch baseline; this does not prove what is deployed. Offline preparation verified 6,959 unique source IDs and the recorded dataset checksum. Offline harness and error-path tests passed. The owner reported a passing Docker Desktop run at branch commit `a50c9b5`: 6,959 catalog IDs and selected fields matched, project template mappings were verified, and three direct Elasticsearch title searches passed. The output reported removal of only the disposable test resources. The reported dataset SHA-256 was `70f31bc2452f461be3fdbc977d2a7793b3a5a290e769535a2013f5df746ec3ea`, pipeline SHA-256 `db2922e8be40aab5e7161c6ddcac639915c5025d19079c42f3b95e1ddb57a518` and template SHA-256 `ec8f871fd5833708c1b452741da9e9fd356e41c2a4da88ca59d65c42f305f83e`; all match this checkout. This does not establish full-document equality, an AWS snapshot restore, application-level search, security, cutover or recovery objectives.

### Protected backup design and local restore drill

A proposed [protected backup design](security/protected-backup-and-restore-design.md) separates Elasticsearch snapshots, the existing Terraform state and the search-event archive. The owner approved a movie-index snapshot retention target of at least 30 days per snapshot, keeping the last good copy longer when needed, including during shutdown, with a snapshot after catalog verification and before teardown, plus daily while a cluster runs. It is separate from 30-day event retention and remains unimplemented; cleanup and last-good-copy validation during shutdown, cost and AWS spending approval remain open. The owner reported a passing [local synthetic snapshot and restore drill](runbooks/snapshot-local-restore.md): complete synthetic snapshot, restore into a separate cluster/new index, document/mapping/search checks, unchanged control alias and removal of disposable resources. Copy, target startup, restore and checks took 17.7 seconds locally. This is not an AWS RTO; the AWS S3 backup/restore test remains pending.

### Load and run-count planning update

The owner selected **10 concurrent visitors** as a starting load-test scenario, not a measured peak or capacity guarantee. Query mix, request rate, duration and pass/fail criteria remain open; the five-second synthetic sample threshold is not an approved p95 target. The owner confirmed the monthly staging and production run counts are unknown; one of each may be used only as an illustrative cost scenario, not an actual estimate or ceiling. Each run is at least three hours and all other account and retained-resource costs remain in scope. This does not approve spending or a deployment.

### Search-term privacy decision

The owner selected removing raw search terms from application logs and live RabbitMQ messages, and replacing the Top search terms panel with an aggregate operational panel. This extends the prior decision to exclude raw terms from future 30-day event archives. These changes are not deployed; existing messages and logs may still contain terms. The local replacement is searches by type; log retention, access, and historical-data handling need decisions. No deletion of existing data or AWS spending was authorized. See the [search-term privacy review](security/search-term-privacy-review.md).

Local implementation update: term-free backend logging and queue messages, a strict prototype archive/dispatch event allowlist, and aggregate dashboard/pipeline changes have been prepared and tested offline. They are not deployed; prior statements about the existing deployment and 30-day archive remain applicable. Event format changes require consumer review. Historical data and AWS resources were not changed. See the [privacy review](security/search-term-privacy-review.md).

### Owner-provided billing screenshot

An owner-provided AWS estimated bill screenshot shows billing period **December 1–31, 2026**, bill status **Pending**, service provider Amazon Web Services India Private Limited, and estimated grand total **USD 0.00**. This is the amount displayed for that billing period, not an independently verified final bill, a complete resource inventory, proof of Free Tier eligibility, or a forecast. Confirm that this is the billing period intended for review; service/region breakdown and credits were not visible in the supplied screenshot. Pending charges can change, and the $50/month target is not a spending cap. No AWS changes were made.

### Owner decision: Elasticsearch security

The owner agreed that Elasticsearch should remain private with authentication and TLS enabled before a public demo. This is not implemented or verified and does not authorize AWS deployment or spending. The repository's existing Elasticsearch manifest disables security and TLS; client integration, certificate management, access controls and denied/allowed staging tests remain required.

### Owner notification preference

The owner prefers email for alerts. The address was not collected and delivery is unconfigured and untested. Define alert routing and response/fallback coverage, estimate cost and obtain separate approval before creating AWS alarms, budgets or notification subscriptions. Email does not cap spending.

The owner subsequently reported that the budget is validated without specifying which budget checks were performed. The $50/month target is recorded, but an active AWS Budget, actual/forecast thresholds and successful email delivery remain unverified; budget alerts are not hard spending caps.

### Additional Ohio read-only inventory

The owner reports successful AWS CLI count queries in `us-east-2` showing **0 classic load balancers, 0 CloudWatch log groups and 2 Secrets Manager secrets**. These are user-reported point-in-time counts; secret names and values were not requested or inspected. Preserve both secrets. The counts do not establish whether secrets are in use, recovery/rotation status, encryption, access, or their charges. The owner states they deployed and worked only in Ohio; other regions have not been checked and are not proven empty. Review the billing detail and retained-resource costs without deleting or changing resources.

### Owner agreement on Phase 0 risk plan

The owner agreed to use the discussed risk plan with risks remaining open until their controls are implemented and tested. The plan covers private authenticated TLS-protected Elasticsearch, fail-open search and durable-event work, separate protected backups and state, recovery for single-NAT/single-account failure domains, search-term minimization, and email notifications/cost review. The agreement is not residual-risk acceptance, a guarantee, Phase 0 sign-off, or authorization to deploy or spend.

### Offline test refresh

The local branch passed 138 Python tests with the pinned script dependencies, 75 backend Node tests, the mocked snapshot shell tests, and the committed-dashboard consistency check. These tests do not run AWS, Kubernetes, Docker or Terraform. Elasticsearch authentication/TLS integration, real email delivery, production event retention and AWS restore are not established by these results. The inventory helper was restricted to Ohio after the owner requested Ohio-only checks; no other region is queried by that helper.

The owner clarified that the validated budget was the **$50/month target**; an active AWS Budget and tested email notifications remain unverified. The owner confirmed both Secrets Manager secrets reported in Ohio belong to Elastiflix. Their names/values were not examined; preserve both. Their actual function, access, ongoing costs and recoverability remain unverified. This is not approval for AWS changes or spending.

### Limited Phase 0 planning sign-off

The owner explicitly approved the recommended limited planning sign-off. Phase 0 planning is complete under this narrowed scope only. Ohio inventory is partial, the $50 budget is a target rather than a cap, actual email delivery is unverified, and `4eb0d47` is a candidate planning baseline rather than a production release. Full inventory, AWS security, event durability, backups/restores, load and cost feasibility remain later-phase gates. Existing secrets and state are to be preserved; no residual risks were accepted and no deployment, spending or main merge was authorized.
