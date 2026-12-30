# On-demand demo alerts and response

**Design only — not configured, tested or approved for AWS spending.** The owner prefers email but no address or credential is collected here. The owner is the only named operator; no backup responder or continuous coverage has been established. Do not represent an email-only arrangement as a guarantee of response. No AWS, Kubernetes or SMTP commands in this document authorize changes.

## Two separate notification paths

1. **Account-wide cost:** `terraform/finops` defines an AWS Budgets cost budget with actual and forecast notifications. Its proposed defaults are 50%, 80% and 100% of the chosen limit: **$25, $40 and $50** when the limit is $50. It has no environment cost filter, so it includes all applicable account charges, not just Elastiflix. The separate Terraform root uses local state, potentially containing email addresses; protect and back it up without committing it. Review the provider version, AWS service limits, cost, account, amounts, recipients, state handling and exact plan before any approved apply. Inspect existing budgets first to avoid duplicate notifications. Notifications may be delayed, do not stop spending and are not evidence of a hard cap or that delivery works.
2. **Application and dependency alerts:** repository Prometheus rules and Alertmanager email routing exist as configuration; actual deployment, credentials, network access and delivery are unverified. `scripts/alertmanager-smtp.sh` modifies Kubernetes Secrets and must not be run without a reviewed change and explicit approval. Keep SMTP credentials out of chat, Git, logs, process arguments and shell history; select a compatible secure delivery mechanism in a later plan. Mailpit is a test inbox, **not** the owner's real email.

Both paths need separate delivery tests. In-cluster Prometheus and Alertmanager cannot alert while their cluster is down; no independent public synthetic monitor is established. A future external monitor must cover only scheduled demo windows, avoid alerts during intentional shutdown, detect its own absence where possible, respect the 5-second search sample objective, and have its cost and privacy reviewed before setup. Email outages, spam filters and operator unavailability remain risks even after delivery is tested.

## Coverage to design and verify

| Signal | Current state | Future verification/response |
|---|---|---|
| Public search unavailable or incorrect | Approved starting demo-window objective exists; independent synthetic monitor unimplemented. Existing in-cluster 7-day, 99.5% HTTP error-ratio rules are **not** the owner-approved demo-window SLO. | Test an external synthetic known search, failure/timeout/wrong result and monitoring outage; route actionable alerts. |
| Search-event storage, drop or backlog | Current queue has a 24-hour TTL and drop-head cap, no durable archive and incomplete event coverage. Local backend metrics and candidate Prometheus rules now indicate eligible legacy cache-miss events skipped for an unavailable channel or synchronous send errors; no live scrape or alert delivery has been verified, and no end-to-end loss alert exists. | Design and test event publication/archive failure, backlog and drop indicators and alerts; preserve fail-open search and document possible loss. |
| Snapshot completion and freshness | No operational scheduler or AWS backup; offline models are not monitors. | After implementing and approving backups, alert on failed or missing due snapshots and failed restore verification. Never delete retained copies automatically to resolve an alert. |
| Service/dependency and telemetry health | Some repository backend, Redis and latency rules exist but their scrape, routing and email delivery are untested. Their coverage is not complete. | Test individual service outage and missing metrics, stale series, Alertmanager and SMTP failure; verify exact routing and permissions. |
| Actual/forecast cost | A budget configuration is available; existence and delivery in the user's account are unknown. | Inspect current spend and budgets, verify $50 limit and selected thresholds after approval, and test a safe delivery method supported by AWS without incurring unapproved cost. Forecasts/notifications can be delayed. |

## Practical response playbook

- **Before a demo:** Verify owner availability, current billed/forecast cost, retained resources, scheduled window, reviewed release and actual notification delivery. Check a known search and confirm required snapshots and event retention. If verification fails, postpone the public demo rather than silently waive a control. The environment is intentionally offline outside approved windows.
- **During a demo:** On a search failure, record the time and symptoms without logging user terms or secrets. Check the public journey, backend and Elasticsearch health, and alert delivery. Follow a reviewed rollback/recovery plan. If event storage is down, keep search available where possible, record the degraded state and reconcile events when a durable solution exists; loss before durable storage remains possible.
- **Cost alert:** Check the current bill and identify account, region and resources read-only. Notify the owner and stop starting additional billable work until reviewed. Budget alerts and a pending $0 estimate are not a spending cap or proof no resources exist.
- **Owner unavailable:** There is no authorized fallback operator. Do not promise intervention; retain the notification and investigate on return. If backup coverage is desired, designate an authorized person and access method separately and test it; never share credentials.
- **Before teardown:** Inventory and protect movie snapshots, events, state and required logs. A `Delete` reclaim policy can destroy data. Never use bulk PVC/volume deletion or delete retained data for cost alone; follow only a separately approved resource-scoped plan. Verify retained resources and costs after approved work.

## Approval and validation gates

Obtain the complete account inventory and updated regional cost estimate first. Review identity/state and recipient handling, the exact alert and routing configuration, privacy of alert content, the monitoring-outage strategy, and a rollback. With explicit approval, test emails end-to-end using synthetic events and document delivery, false positives, delays and total costs. In-cluster and AWS-budget email tests are separate; neither demonstrates the other. Repeat after configuration changes. No security, recovery, availability or budget-control claim is complete until its actual evidence is reviewed.

### Legacy event metric limitations

The backend exposes term-free per-process counters for legacy publish attempts, unavailable-channel skips, synchronous publish errors and stream backpressure, plus a local channel-ready gauge. They cover only eligible **lexical cache misses**, not all searches; counters reset on restart. Attempts are not broker confirms, backpressure is not a nack, and the gauge does not prove delivery. The queue can silently expire or drop older events. Candidate alerts for skipped events and synchronous errors rely on Prometheus scrapes and Alertmanager; missing samples, restarts and scheduled downtime can hide increments. Do not calculate total event loss or assert 30-day retention from these signals. No alert is verified until staged scrape, evaluation, routing and email delivery are tested.

### Opt-in archive mode signals

Candidate rules also report archive buffer rejections, dispatch retries and a stalled worker. Accepted events are initially volatile, and a confirmed dispatch is not a consumer acknowledgement or a retention guarantee. Counters reset on restart and may miss loss before the next scrape. Investigate storage and broker availability without exposing terms or credentials; preserve the queue, archive and state. A shutdown drain can time out, and a local empty buffer is not authorization to destroy resources. These rules, email routing, replay and 30-day retention are not deployed or verified.

Archive-mode candidate signals include broker connection failures and a stalled reconnect/cleanup. A retrying connection or a locally connected channel does not prove durable publication or replay. The legacy broker path does not automatically reconnect. These rules have not been deployed or delivered.
