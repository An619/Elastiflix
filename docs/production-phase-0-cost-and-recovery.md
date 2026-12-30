# Phase 0 — Three-hour cost model and data recovery design

**Status:** Draft for review, not a deployment or spending authorization.

**Date:** 2026-11-27.

**Scope:** One separately provisioned cluster in `us-east-2` for at least three hours per run; separate staging and production clusters, in one AWS account, started only when needed. No live AWS environment, price quote, Terraform plan, backup or restore was inspected or performed for this document.

## 1. Cost model: one three-hour cluster session

This is an **illustrative partial estimate, not the full bill**. It uses list-price assumptions with no discounts, credits or taxes, and assumes every listed resource is billed for exactly three hours. The selected topology, prices, available instance types and actual billable lifetimes must be verified in AWS before provisioning. Three hours is a minimum runtime, not a fixed monthly usage or a guaranteed total billable period: provisioning, bootstrapping, teardown and any partial-hour rounding may add time or cost.

### Example topology

- One EKS cluster in standard Kubernetes-version support, two Linux On-Demand `m7i-flex.large` workers, and the repository's optional private `t4g.nano` bastion. No Spot interruption or Free Tier credits assumed.
- One internet-facing ALB as a **proposed** public-entry design; the existing repository ALB ingress is internal and HTTP-only and must not be treated as a secure public deployment.
- **Scenario A — selected by user:** one NAT gateway for the whole VPC. Lower cost but introduces a NAT/AZ failure dependency and possible cross-AZ data charges. This differs from the repository's `environment = "production"` behavior, which configures one NAT per AZ. A reviewed configuration change is needed in a later phase; this selection does not authorize an apply.
- **Scenario B:** three NAT gateways, matching the repository production setting with three AZs. It costs more and avoids relying on one NAT for all three AZs, but does not itself prove high availability or zero downtime.
- For cost illustration, one public IPv4 per NAT gateway and two associated with the public ALB; actual IP allocation may differ. One average ALB LCU is a placeholder, not a traffic measurement or guaranteed minimum.
- Hypothetical gp3 storage: two 20-GB node roots, an 8-GB bastion root, and 2+1+1 GB for Elasticsearch, Redis and RabbitMQ = **52 GB**, allocated for only the three-hour example. Node root sizes, monitoring volumes, and actual volume lifetimes must be verified; do not delete persistent data just to achieve this assumption.

### Pricing assumptions and arithmetic

| Component | Unit rate / assumption | One NAT: 3 hours | Three NATs: 3 hours |
|---|---:|---:|---:|
| EKS standard-support control plane | $0.10 / cluster-hour | $0.3000 | $0.3000 |
| Two `m7i-flex.large` Linux workers | $0.0958 / instance-hour each | $0.5748 | $0.5748 |
| One `t4g.nano` bastion | $0.0042 / instance-hour | $0.0126 | $0.0126 |
| NAT gateway base | $0.045 / gateway-hour | $0.1350 | $0.4050 |
| Public ALB base | $0.0225 / ALB-hour | $0.0675 | $0.0675 |
| ALB usage | Assumed average 1 LCU × $0.008 / LCU-hour | $0.0240 | $0.0240 |
| Public IPv4 | $0.005 / IP-hour; 3 or 5 IPs assumed | $0.0450 | $0.0750 |
| gp3 storage | Illustrative 52 GB × $0.08/GB-month × 3/730 | $0.0171 | $0.0171 |
| **Illustrative subtotal** | **Only the above, exact three-hour assumption** | **$1.1760** | **$1.4760** |

Round for discussion to **about $1.18** or **$1.48 per three-hour cluster session**, **plus all omitted charges below**. This is not a ceiling or a quote, and it is not evidence this capacity is sufficient. Actual EBS billing uses elapsed provisioned time in the billing month; `3/730` is a convenient approximation, not a billing rule.

Sources: AWS [EKS pricing](https://aws.amazon.com/eks/pricing/), [VPC/NAT and public IPv4 pricing](https://aws.amazon.com/vpc/pricing/), [load-balancing pricing](https://aws.amazon.com/elasticloadbalancing/pricing/) and [EBS pricing](https://aws.amazon.com/ebs/pricing/); Ohio instance-rate cross-checks for [`m7i-flex.large`](https://aws-pricing.com/m7i-flex.large.html) and [`t4g.nano`](https://idlefy.com/cloud-costs/aws/t4g.nano/); Ohio ALB-rate cross-check [CloudCostDB](https://cloudcostdb.com/aws/networking/load-balancers/) and Ohio gp3-rate cross-check [Lucidity](https://www.lucidity.cloud/feeds/blog/ebs-gp3-pricing). Third-party listings are indicative, not an AWS quotation; confirm every rate in the AWS Pricing Calculator and account before use. Service billing granularity and minimums vary; NAT and ALB partial hours are billed as full hours.

### Costs missing from the subtotal

- NAT data processed, internet and cross-AZ transfer; ALB actual LCU use and any additional public IPs.
- Monitoring and logging storage, other EBS claims and root volumes, EBS snapshots, S3 backup and Terraform state storage/requests, Elasticsearch backup operations and restore transfers.
- Secrets Manager, KMS keys/requests, CloudWatch ingestion/retention/metrics, Route 53 domain/hosted zone/queries, WAF if chosen, security tooling and VPC interface endpoints. An ACM public certificate may be available without a certificate charge if eligible; related DNS/LB and other charges still apply.
- Retained IPs, EBS volumes, NAT gateways, load balancers, logs, secrets, snapshots, DNS and state **can continue charging after a cluster is deleted**. Verify every resource separately; never delete data or shared state for cost savings without explicit approval and a verified recovery plan.
- Taxes, support, credits/free-tier eligibility, unusual scaling and any failed provisioning. Confirm actual account plan and eligible instance types before applying.

### Estimating monthly usage without assuming a schedule

```text
Monthly estimate = sum(actual billed hours per cluster × applicable hourly rates)
                 + actual usage-based charges
                 + retained resources for the whole time they exist
                 + taxes/support, minus eligible credits or discounts
```

Use the table once for **each** three-hour session, adjusted for actual node/NAT/IP counts and billable lifetimes; add staging and production separately. They can be scheduled sequentially when simultaneous testing is not needed. Do not multiply by an invented monthly session count. Pricing budgets and alerts notify; they are not hard spending caps. Existing budgets, free-tier credits, AWS quotas, and live resources were not checked.

### Minimum-use planning illustration

The owner prefers the minimum practical number of sessions if everything works. For **comparison only**, use one staging session and one production demo session, sequential rather than overlapping, each running at least three hours. This is not a commitment to run either cluster every month, a limit on necessary retests, an authorization to create resources, or a guarantee that deployment and teardown fit inside three billable hours. If a test fails, investigate and plan any additional time rather than bypassing an exit criterion.

Using the older, partial one-NAT illustration above without changing any assumptions, the six-hour subtotal is **2 × $1.176 = $2.352**, approximately **$2.35**, plus all omitted and retained-resource costs. Each additional three-hour session adds approximately $1.18 under those same unverified assumptions. This subtotal excludes the separately retained secrets, backups, state, storage outside the assumed runtime, taxes and other account-wide charges; it is neither a monthly estimate nor evidence the $50 account-wide target will be met. Rates, capacity, billable minimums, actual deployment/cleanup time, discounts, alerts and current Ohio account inventory must be checked before a costed execution plan is presented. Never destroy or alter retained resources merely to reach this illustration.

### Minimum-cost review before applying

1. Re-measure memory/CPU and disk needs for the actual application, EKS system components and monitoring; do not reduce capacity below a proven working configuration merely because visitor count is low.
2. Compare one vs three NAT gateways and their AZ-failure / cross-AZ implications. A one-NAT demonstration must be described as a cost-saving tradeoff, not as full HA.
3. Estimate and approve staging and production separately, including hours before readiness and during deletion. Account for public ingress, domains, security controls and retained state/backup costs.
4. Create alerts and set resource limits where supported, and use the owner's $50/month total AWS budget target across both environments and retained storage. Confirm exact prices and plan via AWS Pricing Calculator; no action in AWS is authorized here.

## 2. Source-data inventory — read-only repository inspection

- `data-loader/movies/movies.json.gz` is Git-tracked. The checkout copy successfully decompressed and parsed as JSON: **6,959 records**, each with an `id`, **6,959 distinct stringified IDs**, compressed size **8,013,052 bytes**, compressed-file SHA-256 **`70f31bc2452f461be3fdbc977d2a7793b3a5a290e769535a2013f5df746ec3ea`**. This identifies the inspected file; verify the actual release commit and artifact before use. It does **not** prove completeness, license suitability, live-index parity or successful recovery.
- `data-loader/config/schema.json` contains loader mapping configuration. The loader also derives `user_score` from `vote_average` where absent and converts IDs to strings. Rebuild validation must account for transformations and the specific mapping/configuration version.
- **Critical:** The published baseline `data-loader/index-data.py` deletes an existing target before creating the replacement and can report success after bulk failures. A feature-branch change refuses existing targets, validates seed IDs and reports incomplete bulk results, with a user-reported synthetic Docker test; it does not validate a full restore, perform cutover or address the separate Logstash loader. **Do not run either version against a live index or treat it as an approved restore tool.**
- `kubernetes/aws/storageclass.yaml` declares `reclaimPolicy: Delete`. Deleting a PVC can delete its dynamically provisioned backing EBS volume; teardown may therefore destroy data. Check actual live StorageClass, PV, PVC, EBS and snapshot settings before any action; repository configuration is not live-state proof.
- Git data is a seed copy, not automatically a backup of post-load index edits, Elasticsearch settings/mappings, aliases, inference configuration, secrets or event data. The live index has not been inspected. Confirm which copy is authoritative and how changes are made.

## 3. Proposed protection and recovery strategy

### A. Define the source of truth

1. Decide whether Git is the authoritative, versioned source of all movie records or whether live index writes exist. Record the exact release commit, dataset checksum, mappings, transforms and intended index settings for each release. Protect repository access and retain an independently controlled, verified copy of essential release artifacts under an approved retention policy.
2. Inventory other data: movie updates, application configuration, Terraform state, secrets, RabbitMQ events, logs and dashboards. Assign owner, confidentiality, retention and recovery objective to each. Do not assume the Git dataset contains runtime writes or that events can be lost.
3. Determine which failure scenarios the zero-loss goal covers. A Git-only static seed can be reproduced from its pinned version if verified and available, but live writes after that version require a durable write/replay strategy. Periodic snapshots have a loss window; backups alone do **not** prove RPO zero.

### B. Preserve existing data before lifecycle changes

1. With explicit approval and read-only credentials, inventory the current cluster(s), index existence, document count, mappings/settings/aliases, PV/PVC reclaim policies, volumes, backups and relevant state. Export no secrets to documentation. A historical teardown does not prove current state.
2. Compare a pinned source release against an isolated index and, if a live index exists, compare IDs, transformed data and configuration using a reviewed read-only procedure. Counts alone do not prove equality. Protect any unique live data before considering teardown.
3. Choose and approve a dedicated backup destination and identity, encryption, retention and access boundaries. Consider account-level failure: a separate bucket in the same account is **not** independent of account compromise/deletion. A separate account is currently unavailable; record the residual risk and evaluate an independently controlled/offline copy. Avoid promising regional/account disaster recovery without funding and tests.
4. Secure Elasticsearch access and configure supported snapshot/repository tooling; verify a successful real backup, monitor it, and regularly test restoring. The existing `docs/security/phase-6-backup-disaster-recovery.md` is a procedure and explicitly says backups are inactive, not a verified snapshot.

### C. Non-destructive restore / rebuild design

1. Restore a verified snapshot or build from a verified pinned Git dataset into an **isolated staging cluster and new index name**. No production credentials or target index deletion. The loader safeguards still require review and a realistic restore test before any use as a recovery tool; do not execute it as part of this plan.
2. Fail closed on any failed bulk item. Verify source checksum, unique IDs and actual document count, mapping/settings, expected transforms, representative document contents and search results. Validate errors, inference dependencies and security configuration.
3. Record start/end times, source/snapshot age, skipped/failed records and reviewer. Test cold recreation of the infrastructure and deployment, as well as data restore. These measurements establish whether the proposed RTO/RPO and demo preparation window are feasible.
4. For a production-style cutover, design and test a controlled index alias or other reviewed routing switch, failure handling and rollback. Confirm whether live writes need to be frozen or replayed. An alias alone does not prevent data loss or guarantee availability.

### D. Per-session lifecycle and safeguards

- **Before provisioning:** approved estimate, environment-specific state/identity, data-retention plan, known-good backup and explicit authorization. Creating a cluster or public ingress incurs costs and requires review.
- **Before demonstration:** verify TLS and restricted administrative access, health, representative search, monitoring, autoscaling prerequisites, rollback and agreed limits. Autoscaling pods without node capacity scaling and datastore headroom is incomplete.
- **Before stopping/deleting anything:** inventory and verify backups and required state; confirm restore evidence, approved teardown plan, target account/environment and change authorization. Preserve required data separately. Public ALBs, NAT gateways, IPs and volumes may outlive a cluster, and deletion of PVCs with `Delete` reclaim policy may destroy data. Perform no destructive operation under this document alone.
- **After authorized teardown:** verify remaining resources and costs through read-only inventory; retain required artifacts, backups, state and audit records under the approved policy. The cluster cannot serve users while absent.

## 4. Evidence and approval still needed

- [x] Source file parsed and checked for ID presence/uniqueness; checksum recorded.
- [x] Documented 3-hour per-cluster, 1-NAT and 3-NAT illustrative scenarios, assumptions and omissions.
- [ ] Confirm current account pricing, support tier, Free Tier eligibility/credits, eligible instance types, actual resource sizing and an approved spending limit. User reports a Free Tier account; actual benefits are unverified.
- [x] User selected one NAT and requires RabbitMQ search events to be preserved for 30 days; user has no updated movie data and does not plan dataset updates.
- [ ] Check whether live index writes exist or differ from the Git dataset; define event delivery, secure retention across cluster teardown, expiration semantics and recovery scope.
- [ ] Inspect actual existing data and backups read-only, then test a non-destructive isolated restore and document achieved RPO/RTO.
- [ ] Approve chosen network topology, HA tradeoffs, owners, retention, on-demand lifecycle and cost estimate. Zero downtime and zero data loss remain goals, not verified guarantees.

## 5. Expanded example: transfer, protection and retained resources

This is a **worked planning scenario**, not a quote, a spending limit, or evidence these resources exist. In contrast to the earlier compute/network subtotal, it adds explicit example amounts for the requested services. Actual traffic, data size, retention, architecture, regional rates and billable lifetimes may differ. The three-hour duration below is **total billable resource lifetime**, not three useful demo hours plus setup and teardown; actual charges can be higher. No free-tier allowance, credits, tax or support fees are subtracted.

### Assumptions for one sample month and one cluster run

- One three-hour run of either staging **or** production, using the example two nodes, bastion and ALB from section 1. Each additional run/environment increases usage; there is no assumed normal monthly run count.
- NAT alternatives: one NAT for lowest cost or three to mirror current `production` Terraform. Assume one average ALB LCU, and two public ALB IPv4 addresses plus one public IPv4 per NAT. Address counts may change.
- **Transfer:** 1 GB processed by NAT; 1 GB billable internet egress, assumed past any account-wide free allowance; and 2 GB total of separately billed cross-AZ traffic across both directions. These are examples, not measurements; the same network flow can trigger multiple charges. ALB LCU usage is already included in the section 1 base and should not be counted again.
- **Protection:** one AWS WAF web ACL with two rules for exactly three hours, 10,000 inspected requests, no paid/premium rule groups or extra capacity. This is a proposed layer, not a configured control or claim of protection against all attacks. **WAF pricing used here is AWS's pricing through 31 January 2027**; prices are scheduled to change from 1 February 2027, so recalculate if deploying later. Prorated hourly fees use 730 hours for illustration.
- **Logs:** 0.1 GB of CloudWatch Logs standard ingestion for the run and 0.1 GB retained compressed for the full month. These quantities are independent assumptions; compression is not estimated. No Logs Insights query, custom metrics or extra alarms included.
- **Secrets and keys:** four independently retained Secrets Manager secrets for the month (illustrative environment isolation, not an inventory), 1,000 API calls during the run; one retained customer-managed KMS key for backups for the month plus a separate cluster key for three hours; 1,000 billable symmetric KMS requests for the month. No key rotations assumed. Secrets and key counts must be finalized from the design, and live existing secrets were not inspected.
- **DNS:** one standard Route 53 public hosted zone for the month and 10,000 billable standard queries. Matching Route 53 A/AAAA aliases to an ALB can be free; other queries may be billed. Domain registration and renewals are excluded because no domain/TLD has been selected.
- **Retained storage:** 4 GB of gp3 volumes (one environment's 2+1+1 GB claims) retained for the full month, plus 5 GB in S3 Standard across separately access-controlled backups and Terraform state, retained for the full month, with 1,000 PUT/LIST-class requests. Sizes are examples, not measured backup size. The 4 GB retained EBS is **not** also charged in the per-run storage line; the other 48 GB of illustrative node/bastion roots are counted only for three hours. S3 versioned copies count in the assumed 5 GB only if they actually fit. A valid Elasticsearch snapshot must be application-consistent; generic EBS snapshots are not assumed to be an equivalent replacement.

### Incremental cost per three-hour run

| Item | Example calculation | USD / run |
|---|---|---:|
| Section 1 subtotal, **one NAT** | $1.1760 less 4 GB × $0.08 × 3/730, since that retained storage appears below | $1.1747 |
| Section 1 subtotal, **three NATs** | $1.4760 less the same $0.0013 | $1.4747 |
| NAT data processing | 1 GB × $0.045 | $0.0450 |
| Internet egress, billable example | 1 GB × $0.09 | $0.0900 |
| Cross-AZ transfer, billed total | 2 GB × $0.01 | $0.0200 |
| CloudWatch log ingestion | 0.1 GB × $0.50 | $0.0500 |
| WAF: one ACL + two rules | ($5 + 2 × $1) × 3/730 | $0.0288 |
| WAF requests | 10,000 / 1,000,000 × $0.60 | $0.0060 |
| Cluster customer-managed KMS key | $1 × 3/730; separate from retained backup key below | $0.0041 |
| Secrets Manager API calls | 1,000 / 10,000 × $0.05 | $0.0050 |
| **Illustrative total: one NAT** | All above for one run | **$1.4236** |
| **Illustrative total: three NATs** | All above for one run | **$1.7236** |

Network egress and cross-AZ rates are illustrative Ohio planning figures and must be checked against the [AWS pricing calculator](https://calculator.aws/) and actual usage type. NAT processing is additional to transfer; see [AWS VPC pricing](https://aws.amazon.com/vpc/pricing/). Logging, WAF and KMS rates are based on the pricing pages linked below; verify the actual region and billing period. WAF ACL/rule fees continue as long as those resources exist, even if the ALB or cluster is gone; retain them for a full month and the example fixed fee is $7/month, **not** $0.0288.

### Example retained costs for a full month

These are separate from the run-based costs and continue even if neither cluster is running, provided the resources remain. They are **example quantities**, not actual current inventory. The 30-day search-event archive and replay approach are not deployed; see the [event retention design](security/search-event-retention-design.md) for additional event-volume and request-cost examples.

| Retained item | Example calculation | USD / month |
|---|---|---:|
| Four Secrets Manager secrets | 4 × $0.40 | $1.600 |
| Route 53 public hosted zone | 1 × $0.50; not prorated in ordinary partial months | $0.500 |
| Billable DNS queries | 10,000 / 1,000,000 × $0.40 | $0.004 |
| S3 Standard backup + state storage | 5 GB × $0.023 | $0.115 |
| S3 PUT/LIST requests | 1,000 / 1,000 × $0.005 | $0.005 |
| CloudWatch stored logs | 0.1 GB × $0.03 | $0.003 |
| Retained gp3 EBS volumes | 4 GB × $0.08 | $0.320 |
| Retained customer-managed backup KMS key | 1 × $1.00 | $1.000 |
| KMS symmetric requests | 1,000 / 10,000 × $0.03 | $0.003 |
| **Illustrative retained monthly subtotal** | No credits or tax applied | **$3.550** |

**Worked example with exactly one three-hour cluster run in a month:** approximately **$4.97 with one NAT** or **$5.27 with three NATs**, combining that run and the $3.55 retained example. This is still **not a complete bill or upper bound**: actual staging/production resources, backups, session frequency, setup/deletion, IPs, AWS security services and unpriced items can make it higher. Retained volumes and secrets for the second environment, for example, are not included unless specified; don't assume the same values cover two clusters.

The adjustable model is:

```text
Example monthly total = ($3.55 retained example, adjusted to actual inventory)
                      + (number of one-NAT 3-hour runs × $1.4236)
                      + (number of three-NAT 3-hour runs × $1.7236)
                      + extra runtime, usage, retained resources and excluded services
```

The run costs include only the example 48 GB temporary storage and example transfers/logs per run; adjust quantities rather than adding another full copy of a line item. Fixed monthly charges apply once per retained resource, not once per run. Replace the formula with measured billing and verified prices before budgeting.

### Sources and important exclusions

- AWS [Secrets Manager pricing](https://aws.amazon.com/secrets-manager/pricing/): $0.40/secret-month and $0.05 per 10,000 API calls in its published example.
- AWS [Route 53 pricing](https://aws.amazon.com/route53/pricing/): standard hosted-zone fee, query rates, alias exceptions and annual domain registration.
- AWS [WAF pricing](https://aws.amazon.com/waf/pricing/): consult the tariff for the **actual usage date**, rule types, requests, capacities and retained lifetime.
- AWS [KMS pricing](https://aws.amazon.com/kms/pricing/): key charges, request charges and rotation conditions. Never schedule a key for deletion merely to save money while encrypted backups or state may still need it.
- [CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/) and an [Ohio/US East rate cross-check](https://www.nuberio.com/blog/cloudwatch-logs-pricing-explained/). Verify log class and service usage; ingestion is separate from storage and querying.
- [S3 pricing](https://aws.amazon.com/s3/pricing/) and [AWS example rates](https://docs.aws.amazon.com/solutions/latest/live-streaming-on-aws-with-amazon-s3/cost-example-1.html); use the selected region's actual rates and include noncurrent versions, requests and recovery transfer. Retention and backup protection should not be weakened just to reduce cost.
- Still unpriced: domain registration/renewal, additional EBS/monitoring volumes or EBS snapshots, extra ALB IPs/LCUs, API/GET calls, logs queries, custom metrics/alarms, WAF premium/Marketplace rules, VPC endpoints, third-party services, regional replication, backup restore drills, taxes, AWS Support and higher usage. Preserve EKS audit logs and security controls; optimize volume and retention according to agreed requirements, not by disabling security.

### Cost optimization without undermining safety

1. Run separate clusters only when needed, schedule staging and demo windows independently where possible, and record setup and teardown time. A deleted cluster cannot serve traffic, and data safeguards come first.
2. Monitor actual EC2, NAT, ALB and transfer usage and right-size only after load and failure testing. Compare one NAT against its AZ failure tradeoff; don't claim it provides the same resilience as three.
3. Set approved retention per log category; minimize unnecessary verbose logging and sensitive data while preserving security/audit records. Measure ingestion separately from storage.
4. Keep only approved, independently recoverable backup copies according to the retention policy. Test restoration; review S3 versioning and object/storage growth. Do not discard the last good copy or delete state or encryption keys for savings.
5. Set AWS Budgets alerts and review Cost Explorer by service and usage type before/after each run. **Alerts do not cap spend.** Inventory orphaned ALBs, NATs, IPs, volumes and snapshots, but delete only with an approved data-safe procedure.
