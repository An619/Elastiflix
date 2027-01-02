# Staging approval package — blocked draft, no AWS execution

**Decision: not ready for an apply or public demo.** This consolidates the staging proposal and identifies what still has to be designed, tested, priced and approved. It is not an executable change request or permission to spend. The exact release commit, account, current plan, operator, costs, state recovery procedure and resource identities must be confirmed in a later review. Production is a separate environment and requires its own approval; do not merge to main until the agreed phases are complete.

## Proposed scope and preservation boundary

- One isolated Ohio (`us-east-2`) staging environment, using only synthetic data. Initially private; no public entry, existing credentials, production data or existing namespace. The separate production environment should normally not overlap the staging session.
- Preserve both existing Ohio Secrets Manager secrets, existing Terraform state and its bucket, backups, snapshots, volumes, keys and all other data outside a specifically approved scope. The owner reported creation of a **new empty staging state bucket**; it is not an independent backup. Do not upload state, initialize a backend, migrate/import state, apply, or change that bucket based on this package.
- Three useful demo hours are an objective, not a three-hour billing assumption. Provisioning, tests, failure recovery and teardown may add hours. One NAT per cluster has an AZ dependency and cross-AZ costs. Search stays anonymous and fail-open if event storage is unavailable; events can be lost before durable acceptance.
- No scheduled movie-index snapshots unless the separate recovery decision changes. Preserve all existing backup and snapshot policies; GitHub catalog rebuild parity and the two-hour recovery objective remain unverified. The requested 30-calendar-day observation is skipped, so actual 30-day event retention remains unverified even after short staging tests.

## Inventory and implementation status

| Proposed component | Candidate / evidence | Gate before approval |
|---|---|---|
| State and recovery | New empty staging bucket reported; [recovery design](staging-state-recovery-candidate.md) and an unwired bucket/role candidate and copy adapter exist, but no operational backup protocol or protected module state is implemented. Same-account/region copy alone is not independent of account loss. | Verify owner, configuration, empty-state baseline and exact key. Review backup identities, version-specific copies, integrity and synthetic restore test. Protect bootstrap state and partial-apply recovery. No zero-loss guarantee. |
| Network, EKS, compute | Root proposes VPC, six subnets, NAT/EIP, EKS 1.36, node group, optional SSM bastion and associated IAM/security groups. An older empty-state speculative plan reported 78 creates; it is not the current plan. | Confirm exact release, identity, isolated state, CIDR and name collisions, IAM, quota, add-on versions, prices, access and current plan. Standard CNI mode may permit traffic before policy enforcement. Node min/max is not autoscaling. |
| Elasticsearch and clients | Generated secure synthetic staging candidate has invalid images, no namespace or credentials, no public ingress and an isolated PVC. Offline schemas, policy model and owner-reported rendering passed; Docker security drills passed on synthetic services. | Implement and review immutable images, scoped identities, bootstrap and cert rotation, SSM/admin access, security groups, actual CNI policies and PVC encryption/recovery. Validate every client and negative TLS/auth path in staging. Never apply the generated candidate as-is. |
| Archive and replay | Candidate S3/KMS/IAM modules and disabled worker scaffolds; owner-reported local real AMQPS and separate real ES replay drills passed with in-memory storage fakes. | Broker/queue and TLS bootstrap, archive producer, identities, S3/KMS/STS networking, lifecycle, marker retention, duplicate/replay, singleton, monitoring, poison/restart and real AWS recovery tests remain open. Event loss before S3 is possible. |
| Ingress | [Domainless review](domainless-https-review.md) evaluates a CloudFront hostname, not a completed HTTPS design. | Resolve viewer TLS policy and encrypted authenticated origin, origin bypass, routing, caching, privacy, abuse and lifecycle. Do not expose Elasticsearch or admin endpoints. No silent plaintext downgrade. |
| Scaling and monitoring | Autoscaler identity and Helm values renderer are candidates; workers and alert rules are disabled/unwired. | Pin and verify controllers, images, RBAC and IAM; test scaling, disruption, health and alert delivery. Autoscaling can increase costs; configure and review bounds. |
| Budget and notification | Existing $1 budget is preserved. Owner reported approximately zero account-wide costs for a recent 30-day interval; a later budget check reported $1.062 forecast, not actual spend. Selected EC2 prices are available, but the cost worksheet is incomplete. | Refresh account-wide billing, prices and forecast; verify a separately reviewed $50 budget/notification design, email recipient and stop operator. Alerts do not cap charges. |

## Grouped read-only preflight

The owner reported that the [grouped AWS read-only preflight](grouped-staging-read-only-preflight.md) completed. Results and the partial five-hour cost illustration are recorded in the [Ohio cost review](ohio-staging-resource-cost-review.md#grouped-read-only-preflight-results). This does not resolve the remaining implementation, state, security or approval gates.

## Cost envelope to complete before review

Use the incomplete [monthly worksheet](../examples/staging-cost-envelope.template.json) and its [instructions](ohio-staging-resource-cost-review.md#offline-monthly-envelope-worksheet). Enter separately sourced monthly amounts for existing account-wide charges, both environments' demo sessions, EKS, node/bastion hours, EBS/snapshots, NAT/public IPv4, load balancing, transfer and requests, S3 versions, KMS/secrets, monitoring, CloudFront/WAF if selected, taxes/support and contingency. Include retained resources and hours beyond the useful demo period. State the assumed session count, node count, rates, source and pricing/allowance verification. Do not replace unknowns with zero or treat the $50 target as a hard cap. Calculate an overrun/retest scenario and agree who stops activity and at what threshold. No completed estimate or spending approval exists yet.

## Grouped risk discussion

The [risk discussion](grouped-staging-risk-discussion.md) brings together state protection, domainless TLS, fail-open event loss, availability, cost and public-abuse tradeoffs. It is not reviewed or accepted; discuss the risks before recording any decision or approving a plan.

## Pre-approval review artifacts

1. An exact commit and staging-only infrastructure and workload inventory, including Kubernetes/Helm/controller-created resources, immutable image digests, IAM trust/policies and traffic paths. Legacy GitOps tracks main and legacy workload/bootstrap paths must not be used without separate review.
2. A protected, independently reviewed state/recovery design and synthetic restore results. The empty bucket and versioning by themselves are not a backup. The example backend files have blank identifiers and are not runnable instructions.
3. Account/region and names verified locally; a fresh isolated-state plan only after the state path is approved. Save and inspect plan files privately because they can contain secrets. Check all changes, unknown values and IAM; [the structural plan screen](ohio-staging-resource-cost-review.md#optional-offline-plan-screening) is not sufficient approval.
4. Complete cost/overrun estimates, stop conditions, notification and named operator; a threat-model discussion and explicit residual-risk decisions; and the ordered [cross-phase staging tests](cross-phase-staging-evidence.md).
5. Resource-by-resource teardown and retained-resource list, with ownership checks and recovery proof. PVCs/EBS, EIPs, load balancers, keys, buckets, logs, state and backups may persist and incur costs. No bulk delete, unreviewed lifecycle deletion, removal of existing data, or broad cleanup by label.

After these artifacts are complete, obtain explicit approval of the exact resource changes, costs, public exposure if any, tests and narrowly scoped cleanup. Any mismatch, unexpected destructive action, missing backup, failed security test or cost overrun stops the exercise. A private staging pass does not authorize public release, production, risk acceptance or a main merge.

### Production image build hardening

Production-specific Docker build-context allowlists now include only package manifests and the required frontend/backend source/build inputs, with additional exclusions for common local environment, credential, state and private-key paths. Production `npm ci` commands also use `--ignore-scripts`. A local isolated npm install with scripts disabled succeeded for the backend's production dependency imports, and a clean-input frontend build succeeded with the configured relative API path. These are host-level tests, not Docker image builds. Static tests cannot prove Docker's context matching or that allowed source files contain no sensitive values; inspect sources and test actual image contents. Dockerfile base tags and OS package upgrades are still mutable. Pin and verify the actual release image digests, provenance/SBOM and deployment compatibility before staging; no image was published or deployed by these changes.

The [grouped local production-image drill](production-image-local-drill.md) is prepared to build both images from clean tracked inputs and check non-root users and selected synthetic secret exclusions. Actual Docker execution and release image digest/provenance review remain open.
