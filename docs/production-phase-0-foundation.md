# Production Phase 0 — Requirements and architecture foundation

**Status:** Owner approved a limited Phase 0 planning baseline. Full inventory and production-release evidence are deferred later-phase gates, not waived; risks remain open. See [sign-off and limitations](phase-0-decision-and-exit-review.md). No AWS spending, deployment or main merge was authorized.

**Review date:** 2026-11-27

**Owner:** User owns service, security review, operations/on-call, backups, AWS costs, alerts and production approval (name/contact not recorded).

**Security review, operational response and backups:** User. Coverage and escalation when the user is unavailable remain to be defined.

**Related tracker:** [Production-readiness tracker](production-readiness-tracker.md). See also [owner-approved starting operational targets, environment baseline and threat model](production-phase-0-operational-baseline.md).

**Detailed estimate and recovery draft:** [Three-hour cost model and data recovery design](production-phase-0-cost-and-recovery.md).

This is a planning document, not permission to deploy, expose endpoints, change cloud resources, migrate state, or incur costs. No live AWS inventory, Terraform plan, security assessment, deployment or load test was performed for this document. Existing configurations and comments are evidence of repository intent, not proof of current cloud state.

## 1. Confirmed product constraints

| Item | Decision / constraint | Implication |
|---|---|---|
| Access | Publicly accessible; visitors may search without login. | Public request path needs HTTPS, input and resource limits, abuse protection, privacy controls and operational monitoring. Anonymous search does not imply anonymous administration. |
| Volume | Fewer than 50 visitors per day expected. | Initial low-volume design; peak concurrency and request rates remain unknown and must be tested. |
| Scaling | Autoscaling required. | Define limits and test pod and underlying compute capacity scaling, including downstream capacity. Scaling to zero was not requested or agreed. |
| Availability and data | User requests zero downtime and zero data loss, and clarified that movie data is also in GitHub. A tracked source dataset exists at `data-loader/movies/movies.json.gz`. | Live index parity, index-only changes and recovery are unverified. The published baseline loader deletes its target index; a feature-branch change refuses existing targets and passed a user-reported synthetic Docker test. Never run either version against a live target without a reviewed plan. These are goals, not guarantees; the single account remains a common failure domain and scheduled shutdown means the service is unavailable between demo windows. |
| Purpose and runtime | Interview demonstration of production-style practices, minimum cost; each cluster runs only when needed, for at least three hours per run. | Service is intentionally unavailable outside demo windows; this is not always-on production. Number of monthly runs and acceptable availability during operation are not specified. Actual billable time may include provisioning and deletion. |
| AWS accounts and staging | One account available; user chooses separate staging and production clusters for stronger isolation. | Provision only when needed and avoid overlap unless testing requires it. Each cluster remains an account-level failure domain and incurs charges while it exists. Capacity and session count remain undecided. |
| Ownership | User owns service, security review, operations/on-call, backups, AWS costs, alerts and production approval. | Define alert response and escalation/coverage when unavailable; contact details are not recorded here. |
| Network cost | One NAT gateway per cluster selected. | Lower cost but a single NAT/AZ dependency; differs from current three-NAT Terraform production configuration. Review and implement only in an approved later phase. |
| Dataset | No updated movie data is available; user does not plan to update the GitHub dataset when movie data changes. | Use the checked-in version as the planned demo seed; whether a live index has changes not in Git remains unverified. |
| Redis | Owner selects disposable cache, provided no unique or authoritative data is stored there. | Verify actual usage before teardown; cold cache is acceptable, but no data deletion is authorized. |
| Search events | RabbitMQ search events should be preserved for 30 days without raw search terms; search must continue during event-storage outages so the demo is not interrupted. | The no-raw-term event archive is not implemented, and logs currently contain search terms separately. Nonblocking search can lose events before durable storage succeeds. The current 24-hour queue TTL and drop-head limit are insufficient; design buffering, degraded-status alerts, secure retention across teardown, recovery tests and explicit acceptance of residual loss risk. |
| Recovery | User agrees to test recovery. | Plan an isolated drill; no recovery claim or paid/destructive action is approved yet. |
| AWS plan and budget | User reports a Free Tier account and confirms a $50 monthly budget target for all AWS resources across staging and production, including retained storage. | Check actual eligibility, credits and restrictions. Free Tier is not a guarantee of zero charges; obtain approval before billable changes. |

## 2. Requirements and acceptance decisions

Confirmed requirements are above. The availability and recovery starting objectives are owner-approved in the [operational baseline](production-phase-0-operational-baseline.md); the following historical discussion items remain unverified, and other proposals still require decisions:

| Topic | Proposal for discussion | Decision / evidence needed |
|---|---|---|
| Availability | User requests zero downtime and also wants clusters running only when needed. | The service is intentionally unavailable between demos. Clarify the target during demo windows; even then zero downtime cannot be guaranteed. Agree achievable reliability and cost. |
| Performance | Measure the actual anonymous search journey, including Elasticsearch. | Agree p95/p99 response-time targets, expected peak concurrent visitors, request rate and representative query/data size; benchmark before setting autoscaling thresholds. |
| Scaling | Scale application replicas using measured demand, and add/remove underlying compute capacity within approved limits. | Select metrics, minimum/maximum replicas and nodes, surge policy, cost guardrails and load-test pass criteria. Ensure Elasticsearch is not overwhelmed by scaled-out clients. |
| Data recovery | User requests zero data loss. Identify authoritative sources and design durable, recoverable storage and tested recovery for all in-scope data. | Classify authoritative data and assess whether an RPO of zero is technically achievable for each failure scenario; approve RTO, retention, destination and restore scope. Periodic snapshots alone leave a loss window, and the current snapshot procedure is not an active backup. |
| Events | User requires preserving RabbitMQ search events for 30 days, including between demo runs. | Define delivery/deduplication requirements, expiry and acceptable failure scope; implement durable publishing, off-cluster storage, backup and tested recovery. |
| Login | Anonymous search; authenticated, authorized administration and operational access. | Define administrators, identity provider, MFA, roles, audit and session requirements. |
| Sensitive data | Treat search terms as potentially sensitive until classified. | Decide collection, redaction, log/event retention, access, deletion and notice requirements. |
| Release | Promote a tested immutable release from isolated staging to production with rollback. | Name approvers and agree release/rollback and emergency-change process. |

## 3. Current baseline — repository, not live AWS

Historical review basis: working tree at branch HEAD `dffe74ea054103fa0afda93f3ca7694206db1154`; local `origin/main` was `9cb2501f495495479fde892e63359aaa3c777a36` when inspected. The working tree has pre-existing tracked and untracked changes. The proposed tracker and this document are also untracked at creation. This is **not** a clean commit-based release baseline; before implementation, reconcile existing changes and record a reviewed commit without overwriting unrelated work. The current reconciliation and its limitations are recorded in the [operational baseline](production-phase-0-operational-baseline.md); live AWS state has not been verified.

| Area | Current repository evidence | Gap / uncertainty |
|---|---|---|
| Network / EKS | `terraform/main.tf`: VPC and three public/private subnet pairs, private EKS endpoint, EKS managed node group and conditional bastion; default region `us-east-2`. Kubernetes default and production example were updated to 1.36. | Configuration is not a live inventory; 1.36, add-ons and workload compatibility require testing. Default node desired 2, min 1 and max 3 are not demonstrated autoscaling. No node autoscaler was found in the reviewed Terraform, Ansible and Kubernetes files. |
| Application | `kubernetes/application/*`: frontend and backend with two configured replicas; HPA manifests target 2–6 replicas; metrics-server is a prerequisite. | HPA configuration does not establish actual metric availability, node scaling, suitable thresholds or dependency capacity. |
| Public entry | `kubernetes/aws/ingress-aws.yaml`: ALB ingress is internal and HTTP-only; `kubernetes/application/ingress.yaml`: local nginx hostnames and SSL redirect disabled. | Neither is an approved public HTTPS architecture. Domain, certificate, external access controls and deployment method remain undecided. |
| Search datastore | `kubernetes/elastic-stack/elasticsearch.yaml`: single-node Elasticsearch with security and HTTP/transport TLS disabled. | Not suitable as the unmodified production datastore. Authentication, encryption, availability, capacity and recovery require design and testing. |
| Redis / RabbitMQ | `kubernetes/infra/infra.yaml`: each configured with one replica and persistent storage. Backend treats integrations as optional. | Single replicas and best-effort degradation need explicit product and reliability decisions. |
| Secrets / state | `kubernetes/aws/eso.yaml`: example AWS Secrets Manager integration and shared-looking secret paths. Backend examples in `terraform/environments` name separate state keys; the local dev example does not set `use_lockfile`, while production does. | Separate keys do not prove isolation, bucket durability, lock behavior, identity boundaries or independent secret values. Verify actual backend and IAM before changing anything. Terraform versions must support the chosen locking option. |
| Monitoring | `docs/security/phase-5-sre-observability.md` describes a sandbox email delivery path and no human paging coverage. | Define a real on-call receiver, ownership and a tested escalation policy. Historical reports may not reflect current deployed configuration. |
| Backups | `docs/security/phase-6-backup-disaster-recovery.md` describes snapshot tooling but states backups are not active and a restore has not been proven. | An approved destination, identity, schedule, real backup and tested restore are required. |
| Delivery | `kubernetes/argocd-app.yaml`, `argocd-infra.yaml` and `argocd-elk.yaml` reference `main`. | Design environment-specific promotion boundaries and rollback; avoid staging and production unintentionally following the same changes. |

## 4. Candidate target architecture — not approved or implemented

```text
Public visitor (anonymous search)
        |
        | HTTPS; approved domain + certificate
        v
Public entry / abuse controls* --> frontend --> backend search API
                                                 |
                         +-----------------------+----------------+
                         |                       |                |
                 secured Elasticsearch       Redis cache      RabbitMQ events
                 TLS + identity + HA*        optional*        semantics TBD
                         |
                 encrypted backups* --> separate approved destination*

Restricted operator access --> authenticated admin / deployment interfaces*
CI checks --> immutable release --> staging* --> approved promotion --> production*
Monitoring + audit + real on-call receiver* span the whole service
```

`*` denotes a target capability, alternative or decision to be made, **not** an existing verified resource. Public ingress must never expose the EKS API, Elasticsearch, Redis, RabbitMQ, metrics or administration interfaces by default. Network policy is defense in depth, not a replacement for authentication and encryption.

### Environment isolation options

- **Selected — separate clusters in the same account:** stronger cluster isolation and independent lifecycle. Run only when needed and assess separate VPCs, state and credentials. They can run sequentially when simultaneous staging/production testing is unnecessary; account-level failure and billing risks remain. This is a design decision, not approval to provision.
- **Not selected — shared cluster:** lower potential fixed cost, but shared control plane and workload failure domains. The user explicitly chose separate clusters instead.
- Both options require separate deployment boundaries, state keys with enforced IAM permissions, secret names and identities, access reviews and staging test data. In one account, account compromise, account quotas and billing are shared failure domains. Separate AWS accounts can be reconsidered later.

## 5. Initial threat model and risk register

| ID | Risk / impact | Initial treatment to design and verify | Status |
|---|---|---|---|
| R1 | Internet abuse, expensive queries or oversized requests overload the API/search cluster. | Validate and bound inputs; rate limit / abuse controls at appropriate layers; constrain query cost; alarms and load tests. | Open |
| R2 | Exposed datastore or privileged interface leads to unauthorized access. | Private dependencies; TLS, least-privilege identity and network restrictions; authenticated admin access and negative tests. | Open |
| R3 | Search terms expose sensitive information through logs/events. | Data classification, minimization/redaction, retention and access controls; document user notice where required. | Open |
| R4 | Loss/corruption of the index or state cannot be fully recovered; the Git-tracked dataset may not match the live index or contain later changes. The published baseline loader deletes an existing target index; a feature-branch change refuses existing targets and passed a user-reported synthetic Elasticsearch test. | Verify data and backup state read-only; compare the dataset and live index without modifying either. Design independently protected copies and isolated, non-destructive recovery tests; assess zero-loss coverage per failure scenario. Periodic backups alone leave a loss window. | Open — critical |
| R5 | Single Elasticsearch/node/AZ or shared-account failure interrupts service. | Select HA topology and failure boundaries consistent with budget and measured SLO; rehearse failure and recovery. | Open |
| R6 | Staging changes, credentials or release automation affect production in one account. | Environment-specific identities, state/secret boundaries and release approvals; enforce separate clusters and record residual account-level risk. | Open |
| R7 | Unexpected fixed or usage-based AWS charges. | Estimate all line items; assign cost owner; use AWS Budgets/alerts and approved quotas where possible. Budget alerts are not spending caps. | Open |
| R8 | Compromised dependency/image or unauthorized deployment. | Scanning, reviewed immutable artifacts/provenance, scoped CI identity and approval gates; verify rollback. | Open |
| R9 | Autoscaling exceeds downstream capacity or cannot obtain nodes. | End-to-end scaling design with caps and alarms; test pod, node and dependency behavior together. | Open |
| R10 | No one receives or acts on service/backup alerts. | Named on-call owner, actual receiver, escalation policy and alert-delivery drills. | Open |

Risk owners, residual risk ratings and acceptance must be added during review. None are accepted by this plan.

## 6. Cost options and estimation worksheet

The user set a $50 monthly budget target for all AWS resources across both environments, including retained storage; there is no complete estimate yet. For orientation only, AWS lists a standard-support EKS cluster charge of **$0.10 per cluster-hour** on its [EKS pricing page](https://aws.amazon.com/eks/pricing/). A three-hour run for one cluster is therefore approximately **$0.30 for its control plane alone**, assuming three billable hours; provisioning and deletion may increase billable time. Monthly control-plane cost is approximately $0.10 × total cluster-hours across all runs, with no monthly run count assumed. As an always-on comparison only, 730 hours is about $73 for one cluster. Extended support and other options have different rates. Confirm current regional prices and support tier before a decision. These figures exclude compute, network, storage, tax, discounts and all other services; they are **not** the total bill or a spending commitment.

| Cost driver | Option A: two clusters | Option B: shared cluster | Inputs still needed |
|---|---|---|---|
| EKS control planes | Two if both run continuously | One | Hours, Kubernetes support tier; approved region |
| Worker nodes and autoscaling | Independent baseline and peak | Shared baseline/peak | Instance types, node count, hours, scaling ceilings |
| Public entry | Depends on environment exposure and LB choice | Depends on routing/isolation | Number of LBs, hours, requests/LCUs, DNS, TLS and any WAF |
| Networking | VPC/NAT/endpoints by environment | Potentially shared, with weaker isolation | NAT count/hours/data, public IPv4, cross-AZ/internet data, endpoint charges |
| Search and other storage | Per-environment sizing | Per-environment sizing still needed | EBS, snapshots, managed services if selected, retention and I/O |
| Operations/security | Both environments need appropriate controls | Same | Logs, metrics, alarms, Secrets Manager, KMS, backup storage and scan/audit costs |
| Variable / account-level | Both | Both | Traffic, transfer, tax, free-tier eligibility/credits and existing resources |

Prepare a line-item estimate with the [AWS Pricing Calculator](https://calculator.aws/), region-specific rates and actual estimated cluster hours after sizing choices are made. Include per-session, monthly minimum, expected and capped-peak scenarios, separate staging hours, and a 730-hour comparison only as an always-on upper reference. Model budgets and alert thresholds, but do not represent a budget alert as a hard spending limit. The existing `terraform/finops` budget is a separate root and requires operator-supplied amount and recipients; it is not evidence an alert is currently active.

### On-demand lifecycle considerations

EKS charges for a cluster while its control plane exists; scaling worker nodes down is not the same as eliminating the control-plane fee. Review an approved destroy/recreate lifecycle if the cluster fee must stop. Cluster creation takes time; the public service is unavailable while absent. Persistent volumes, backups, NAT gateways, load balancers, IP addresses, state and other resources may survive or continue to cost money. Never destroy a cluster, volume or state without verifying durable backups and a tested, approved recovery plan. Separate staging and production can be scheduled independently; no actual teardown or creation is authorized here.

## 7. Phase 0 exit review

- [x] Record the user's public access, anonymous search, daily visitor estimate, autoscaling and one-account constraints.
- [x] Document candidate architecture, major trust boundaries, cost drivers and initial risks.
- [x] Record the user's ownership of AWS costs, alerts, production approval, security review, operations response and backups; coverage when unavailable remains to be defined.
- [x] Record the separate-cluster choice, on-demand interview-demo purpose and zero-downtime goal; clarify how availability applies during intentional shutdowns.
- [ ] Confirm peak demand, latency and data classification/retention; test feasibility of the owner-approved starting availability and recovery objectives.
- [ ] Confirm whether any live movie-index changes differ from the Git dataset; define authoritative data and event-delivery guarantees. The user requires search events to be preserved for 30 days.
- [ ] Review separate-cluster isolation and confirm an itemized on-demand estimate fits the $50/month target.
- [ ] Inventory actual AWS resources and record a clean, reviewed release baseline, without altering existing state.
- [ ] Approve threat model, residual-risk ownership, implementation priorities and Phase 0 exit.

Until these unchecked decisions are made, Phase 0 is **in progress**, not complete.
