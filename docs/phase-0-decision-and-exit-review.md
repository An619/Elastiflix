# Phase 0 — decision and exit review

**Status: PHASE 0 PLANNING BASELINE SIGNED OFF / NO GO for public deployment.** The owner explicitly approved a limited planning sign-off after reviewing the agreed risk plan, the partial Ohio inventory, the $50 monthly target, the offline test evidence and planning candidate commit `4eb0d47`. The original full-inventory and reviewed production-release exit criteria are deferred to later release gates, not satisfied or waived for deployment. This approval does not accept residual risk, approve a production release, authorize spending or deployment, or permit a merge to main. Zero risk, zero downtime and zero data loss cannot be guaranteed.

## Working decisions for implementation planning

| Topic | Decision or conservative default | Evidence and limitations |
|---|---|---|
| Access | Anonymous public movie search only; management services private with authenticated, authorized access and TLS. | Existing manifests do not establish these protections; Elasticsearch security/TLS is disabled in the repository manifest. Test denied and allowed paths in staging before exposure. |
| Scale scenario | Test 10 concurrent visitors, as selected by the owner; not an asserted actual peak. | No capacity or load test has been run. See test protocol below. |
| Availability and recovery | Use the owner-approved starting objectives in the [operational baseline](production-phase-0-operational-baseline.md), not new promises. | External one-minute samples, recovery times and failure behavior are unverified. |
| Movie snapshots | At least 30 days each; retain the last good copy longer if needed; post-verification/pre-teardown plus daily while running. SSE-S3 for movie snapshot storage. | Scheduling, last-copy protection, S3 isolation and AWS restore remain unimplemented/unverified. The script refuses its unsafe legacy SLM policy but cannot disable an already-installed policy. |
| Search events | No raw search terms in the live event design or future 30-day archive. Search must not wait on failed event storage. | Local term-free changes and disconnected prototypes are not deployed or durable. Existing consumers may depend on the previous event schema; migration and retention tests remain open. Events can be lost before durable storage. |
| Classification | Treat raw terms, request/exception payloads and potential identifiers as potentially sensitive; treat Terraform state, credentials, keys and backup metadata as confidential; apply least privilege. | Classification is a conservative working policy, not a legal/compliance determination. Redis is disposable only after verifying it contains no unique data. |
| Application logs | Working default: retain only privacy-reviewed operational logs for 7 days, subject to capacity/cost review; restrict access. No expiry or deletion has been configured or authorized. Existing logs/queues/backups must be inventoried and handled under a separate approved plan. | Seven days is a planning default, not the separate 30-day event-archive requirement, an implemented policy or evidence of deletion. Review operational needs, notice and legal requirements before deployment. |
| Operations | The owner remains sole named operator. If unavailable, there is currently no verified backup responder; do not claim continuous on-call coverage. | Alert contact, delivery testing and a backup response plan remain open. |
| Topology and budget | One account, separate on-demand staging and production clusters, one NAT each; $50/month for all AWS resources and retained storage. | Single-account/single-NAT failure domains are open risks, not accepted exceptions. Spending and deployment require a separately approved estimate and plan. |

## Reproducible load-test plan — not yet run

Use an isolated approved staging environment with a fixed known catalog, TLS public-journey endpoint and only synthetic query terms. Never load-test a live production service without separate approval. Capture a known release and dataset, use an external test driver, and log only aggregate results. Use one representative lexical search returning a known movie; separately expand to the other search types and dependency-failure scenarios before production approval.

1. Warm up for one minute, ramp to 10 concurrent virtual visitors, then sustain 10 for 10 minutes. Each visitor waits two seconds after its response before its next request, with no automatic retries. Concurrency and response times determine request rate; report observed request count and achieved concurrency rather than assuming requests per second.
2. **Planning pass criteria:** at least 99% of all attempted searches return the expected result, HTTP success and response within five seconds; p95 end-to-end latency for all completed attempts is at most five seconds. Count timeouts and wrong results as failures; report p95 methodology, sample size, errors and timeouts separately. A failed or interrupted driver, missing data or insufficient concurrency is inconclusive, not a pass. The 5-second p95 is a planning test criterion, not a previously approved production latency SLO.
3. Record replica/node counts, resource saturation, Elasticsearch health, cache-hit ratio and measured cost; repeat the agreed journey with event storage unavailable, verifying that search continues and degraded state is observable. A load test and a failure injection do not prove uninterrupted uptime or zero loss.
4. Autoscaling verification requires an independently reviewed test that creates enough sustained demand to trigger configured HPA and node capacity; ten visitors alone may not trigger scaling. Never change limits or generate billable load without a reviewed plan and explicit approval.

## Budget feasibility — scenarios, not forecasts

Monthly run counts are unknown. Using the existing incomplete **$1.176 per three-hour cluster session** illustrative subtotal, without changing its topology or assumptions:

| Staging runs | Production runs | Total sessions | Example partial compute/network subtotal |
|---:|---:|---:|---:|
| 1 | 1 | 2 | $2.35 |
| 4 | 4 | 8 | $9.41 |
| 10 | 10 | 20 | $23.52 |

These are sensitivity examples only, not forecasts, authorized usage, hard limits, current Ohio quotes or proof of budget compliance. They omit important charges, including provision/delete time and rounded hours, retained state and snapshots, event storage, actual traffic/NAT processing, monitoring, DNS, security controls, taxes and other account resources. Session counts and capacity are not known. Account credits and free-tier eligibility are unverified. Do not add a customer-managed KMS key for movie snapshots after the SSE-S3 selection; key decisions and costs for other data remain separate. Follow [the detailed cost model](production-phase-0-cost-and-recovery.md) and refresh all prices and actual inventory before spending.

Use proposed actual/forecast budget notifications at $25, $40 and $50 only after separately approved setup and delivery testing. AWS budget alerts are delayed notifications, not spending caps. Do not delete state, keys, snapshots or other data automatically to save money.

## Evidence checked locally

- The owner previously reported successful local synthetic snapshot restore and full-catalog rebuild checks; these do not establish AWS recovery or production RTO.
- The local checkout's offline suite passed **132 Python tests** using pinned `scripts/requirements.txt` in a temporary test dependency directory and **75 backend Node tests**. Snapshot shell tests and generated artifact consistency checks passed with mocks; no AWS service was contacted. Docker, Terraform and AWS CLI were not available in this environment. These results are not security, cloud, performance or recovery certification.
- At the time this review was prepared, pushed HEAD was `9e66dbf3adb94fe32e808951e85806d6a95493d4`, with additional local changes. The commit that includes this document must be recorded and reviewed separately; it is not automatically an approved deployment release. Unrelated `deliverables/` and `google_drive/` are not part of the proposed baseline.

## Phase 0 exit assessment

| Exit item | State | Remaining action |
|---|---|---|
| Owner, account scope, basic product requirements, starting SLO/RTO and budget | Recorded | Review planning defaults and unresolved operational ownership. |
| Threat model and data classification | Owner agreed to the risk plan; risks remain open | Implement and test controls in later phases; record unresolved single-account/NAT, event-loss and operator-availability risks. The agreement is not residual-risk acceptance or Phase 0 sign-off. |
| Measurable load and cost scenario | Draft protocol and labeled sensitivity examples | Review the protocol; obtain current regional pricing and complete account-wide cost inputs before paid work. Actual monthly run count is unknown. |
| Existing environment inventory | Partial owner-reported `us-east-2` counts and one versioned state bucket | Complete read-only account/region and billing inventory without exposing secrets or state; preserve existing bucket. The [inventory runbook](runbooks/aws-read-only-baseline.md) lists safe starting checks. |
| Release baseline | Not approved | Review local changes and tests, reconcile dependencies, commit only authorized files on this branch, and record the exact reviewed commit/configuration. No merge to main until all phases are complete. |
| Explicit owner sign-off | **Granted for limited Phase 0 planning baseline** | Full inventory and approved production release remain deferred release gates; risks remain open. No AWS deployment, spending, residual-risk acceptance or main merge is authorized. |

The local snapshot, logging and dashboard changes are work in progress, not an approved deployment. Actual AWS security controls, real archive and backup restore tests, load and resilience tests belong to later implementation/validation phases and must not be claimed from this planning document. Phase 0 planning is complete only under the explicitly narrowed scope above; original full inventory and production release evidence remain unmet and must be completed at later gates before production.
