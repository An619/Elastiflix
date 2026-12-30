# Search-event retention: 30-day design and offline prototype

**Status: design and isolated prototype only. Not wired into the application, deployed, or proven against RabbitMQ or AWS.** The existing deployment continues its documented best-effort behavior and does **not** satisfy the user's 30-day preservation requirement. No new cloud resources, secrets or permissions have been created.

## Goal and scope

Preserve the agreed search-event records for at least 30 days, including across deliberate cluster teardown, while minimizing costs. The exact set of searches that should create events, personal-data policy, and acceptable behavior during dependency failure still need review. Today the backend publishes only on a lexical search cache miss; cache hits and other search types are not published. The queue is durable and messages are marked persistent, but it has a 24-hour TTL, a 10,000-message limit with `drop-head`, no publisher confirms, and the app can serve search with RabbitMQ disabled. This cannot prove no event loss.

**Owner decision:** do not interrupt the demo when event storage or RabbitMQ is unavailable. Search must fail open for event-recording failures, with visible degraded status and alerting. Use durable buffering, retries and reconciliation where practical, but clearly report when preservation cannot be guaranteed.

**Fundamental tradeoff:** without a successful independent durable write, an event can be lost if the process/node/volume fails, a buffer fills, or teardown occurs before pending events are safely archived. Nonblocking operation cannot guarantee zero data loss under arbitrary failures. The 30-day goal applies to successfully retained events; the owner requested no demo interruption and must review this residual risk before any production-readiness claim. Never silently describe buffered-but-uncommitted events as preserved.

## Candidate architecture

```text
Search request --> application (stable event ID and bounded event) --> response
                    | asynchronous / nonblocking; degraded status if delayed
                    v
           durable buffer / independent encrypted event store --> 30-day policy
                    |
           replay and confirmed RabbitMQ publish --> idempotent consumers
                    |
           reconciliation / backlog and loss-risk alerts
```

Candidate backing store: encrypted S3 event objects with a lifecycle rule for the event prefix and separately protected credentials. To honor uninterrupted search, event recording and retries must not block the response indefinitely. Until an independent durable write succeeds, the event remains at risk; acknowledge this gap and surface degraded status. A RabbitMQ queue on an EBS volume alone is not enough across teardown. Delivery to RabbitMQ needs a real replayable outbox with independently recorded processing checkpoints, publisher confirms, retry, recovery and idempotency. One object per event is easy to reason about but has request overhead; batching is an option only if the batch is durably committed and failures are independently recoverable. The precise storage, replay and access design is not yet implemented or chosen for deployment.

A downstream archive consumer (RabbitMQ → S3, then acknowledge) can preserve messages **after successful archival**, but is not enough to guarantee zero loss before archival: publishing may fail, the broker or volume may be destroyed, and messages may expire before the consumer processes them. Do not mistake the prototype below for a complete outbox.

### Retention and privacy

- Preserve each accepted event for **at least 30 days**; decide whether the requirement also mandates deletion exactly at 30 days. S3 Lifecycle expiration is asynchronous and a 30-day setting is not a guarantee of deletion at exactly 30×24 hours.
- Versioning, delete markers, noncurrent object versions, replication, backup copies and Object Lock affect actual retention and deletion. Ensure the approved policy covers each copy and version; do not use immutability settings that conflict with a legal deletion requirement. Verify lifecycle behavior with real AWS tests before claiming compliance.
- Search terms can be personal or sensitive. Agree whether the raw term is required at all, then document minimization, encryption in transit/at rest, least-privilege access, audit, retention and a privacy notice. Do not log event payloads, credentials or secret values during tests.
- Separate staging and production buckets/prefixes, identities and data, with policy enforcement and explicit ownership. Same AWS account remains a common failure domain; any independently controlled backup needs separate approval. Do not claim protection against account loss until demonstrated.

### Migration safety

Changing an existing RabbitMQ queue's TTL/max-length arguments in place can fail because the broker rejects inequivalent redeclarations. A migration must inventory and preserve the old queue, define a new versioned queue and reviewed producer/consumer cutover, drain and reconcile messages, and verify rollback. Do not purge/delete the old queue, PVC, encryption keys or state without a verified backup and explicit authorization. Reconcile whether legacy 24-hour-expired or dropped events are already unrecoverable; this plan cannot recreate them.

## Offline prototype and tests

**Local privacy update:** the branch uses a term-free versioned event and the disconnected dispatch/archive prototypes reject unknown fields and noncanonical JSON bytes. This is an incompatible change for any existing producer or consumer expecting `term`. Review an owner-approved migration and rollback; no existing queue, messages or archive were changed. The S3 archive adapter still requires SSE-KMS in its prototype; the owner selected SSE-S3 only for movie snapshots, not for this separate event archive.

`backend/src/eventArchiveContract.js` is an isolated orchestration prototype, **not** a runnable worker. It accepts a byte payload with a stable UUID, asks an injected storage adapter to create an immutable object keyed by event ID, and acknowledges the injected delivery only after storage confirms creation or confirms the same checksum is already stored. A conflicting duplicate, malformed payload, storage failure or ambiguous response is not acknowledged. The same exact bytes and ID must be reused for retries; generated IDs alone do not deduplicate client retries unless the producer's idempotency policy is defined.

`backend/src/s3EventArchiveStore.js` is an opt-in S3 adapter prototype. It accepts an injected AWS SDK v3 client and command constructors (no new dependency or service is installed here), uses conditional creation and a SHA-256 checksum, requires a KMS key and expected bucket owner, and checks the existing object's checksum metadata on a conditional duplicate. Restrict bucket write access to trusted producers: an actor able to replace an object and its metadata can forge that metadata. The adapter assumes the bucket supports conditional writes and required checksum/encryption options; SDK and bucket behavior still require real integration testing.

`backend/src/eventDispatchPrototype.js` adds a bounded in-memory, nonblocking enqueue and a manually invoked archive-then-confirmed-publish attempt. Archive or publish failures leave the item queued for retry; full buffers reject new events and report a degraded status. It does not schedule retries, expose metrics to the application, or survive a process crash. Events not yet archived can be lost on crash or teardown. A failed/ambiguous publish can create duplicates; downstream processing must be idempotent.

`backend/src/eventDispatchWorkerPrototype.js` adds an **offline-only**, injected-buffer scheduler: enqueue stays synchronous, one dispatch attempt runs at a time, failures use capped exponential backoff, and a hung attempt is reported as stalled without launching overlapping attempts. Stop cancels timers and rejects new events but does not claim to drain, cancel in-flight I/O or preserve pending events. Status exposes only allowlisted counts/flags, not payloads or adapter errors; unknown fields are not silently treated as healthy. Tests include full buffers, retries, confirmed archive followed by failed publish, an enqueue/empty race, a hanging attempt and an explicitly reinjected duplicate synthetic payload. This is not wired to the backend or a real worker, does not persist a checkpoint, and does not provide automatic replay, broker reconnection, metrics/alerts or safe teardown. A hung attempt can remain stuck indefinitely until its adapter settles or the process is restarted; stalled status must eventually be monitored by an independently available mechanism. A stop with in-flight or pending work must never be interpreted as proof of no loss.

`backend/src/eventReplayPrototype.js` exercises bounded re-enqueue from an injected asynchronous source. It never marks an enqueued event as delivered. It has no real durable source, per-event checkpoints or automatic restart reconciliation. Do not use a simple last-key checkpoint for S3 listing: a newly inserted key can sort before the checkpoint and be missed.

The offline test files use in-memory fakes to exercise archive-before-ack, failed storage, retries, bounded buffer overflow, replay limits, conditional writes, encryption settings and malformed inputs. Run them without AWS or RabbitMQ:

```sh
node --test backend/test/eventArchiveContract.test.js backend/test/s3EventArchiveStore.test.js backend/test/eventDispatchPrototype.test.js backend/test/eventDispatchWorkerPrototype.test.js backend/test/eventReplayPrototype.test.js
```

None of these prototypes is imported by `Backend.js` or connected to a running worker. Tests do not call or provision S3, create a queue, preserve existing events, implement real durable replay, or expire objects. Fakes do not prove atomic conditional S3 writes, IAM, encryption, retention, network policy, latency, failure recovery or real broker behavior. Install and wire a compatible AWS SDK only after the outbox and reliability contract are approved; conditional writes, integrity checks, retries, error responses, versioning and permissions must be verified with integration tests.

## Required validation before claiming preservation

- [ ] Define which successful searches generate events, event schema, event IDs, response behavior and duplicate semantics.
- [x] Owner chose uninterrupted search when event recording is unavailable; document and review the resulting potential for event loss.
- [ ] Design nonblocking bounded buffering, retry/reconciliation, degraded-status alerts and a safe teardown gate for unsaved events. Define and obtain acceptance for failure, buffer overflow and loss risks.
- [ ] Implement and test durable ingress/outbox, secure S3 adapter, RabbitMQ publisher confirms, retry and idempotent replay; no data silently discarded on full queues or error paths.
- [ ] Configure and test minimum 30-day storage, versions and deletion policy; verify encryption, scoped IAM and no unintended cross-environment access.
- [ ] Test crash/restart between every write and acknowledgement, ambiguous cloud responses, outages, full capacity, duplicates, malformed messages and replay/reconciliation.
- [ ] With explicit approval, run isolated AWS/RabbitMQ integration tests and a documented backup/restore test including cluster teardown and re-creation; measure RPO/RTO and cost. Never destroy live data to test this.
- [ ] Review privacy, data lifecycle and minimum cost, and approve a safe migration from the existing queue.

## Cost model for the candidate

The existing [Phase 0 cost estimate](../production-phase-0-cost-and-recovery.md) assumes 5 GB of retained S3 data and 1,000 PUT/LIST requests per month across state and backups. These amounts are illustrative and **must be increased** for event records rather than counted as free. For illustration only: 150 events per demo, one S3 PUT per event at the example rate of $0.005 per 1,000 PUTs, adds **$0.00075 per demo** in PUT charges. Actual events can be larger or more numerous; add storage, GET/LIST/replay and lifecycle requests, noncurrent versions, encryption/KMS, logging, data transfer and any consumer compute. At 1 KB per event, 150 events are approximately 0.00015 GB before metadata/versioning and cost far less than one cent for a full month at the example $0.023/GB-month rate. These examples do not include retained outbox checkpoints, audit, backup copies, retries or staging; calculate those after the implementation and measure real usage.

Do not infer event count from visitors: one visitor can make many searches, and malicious traffic can raise both event count and cost. AWS Budgets alerts are not hard spending caps. Reference [S3 pricing](https://aws.amazon.com/s3/pricing/) and [KMS pricing](https://aws.amazon.com/kms/pricing/) for current rates and the actual region.

### Offline confirm and full-scan reconciliation candidates

`confirmedEventPublisher.js` and `eventArchiveReconciler.js` are **unwired prototypes**. The reconciler has only in-memory fake-adapter tests; the publisher also passed the owner-reported disposable local RabbitMQ drill described below. They do not change the running application, broker or storage. The publisher requires an exclusively owned confirm channel and the separately provisioned `search_events_v2` queue. A mandatory return is held until its confirm; backpressure is not a nack. Channel failure or a missing confirm must be monitored and the channel closed by its owner. Broker ordering, durable queue settings, reconnect and consumption remain to be tested against a real broker.

The reconciler uses bounded steps over a fresh full archive scan, not a lexicographic high-water mark. Completed scans must be repeated to detect later inserts anywhere in the listing. It requires a complete, correctly paginated source and a durable conditional marker adapter; unwired injected-SDK candidates for both exist, but their real S3 behavior is unverified. Marker namespaces must identify a specific replay destination/generation: otherwise markers from an earlier replay would incorrectly suppress a new rebuild. Source errors require a new full scan; corrupt records and conflicts block progress and require operator intervention. A confirm followed by an ambiguous marker write or crash can duplicate messages, and concurrent reconcilers can do so as well: consumers must durably deduplicate event IDs. Markers must outlive their relevant archive/replay window and be protected from premature deletion. Scanning cadence, storage consistency and retention must be demonstrated before claiming recovery objectives. Neither prototype closes the loss window before durable archival; 30-day retention is not operational.

`eventPipelinePrototype.js` composes the bounded worker, canonical archive contract and confirm publisher behind injected adapters. Synthetic integration tests exercise archive-before-publish, store failure/backoff, mandatory return, bounded overflow, and replay after a simulated restart. This is not wired into HTTP or a real broker/storage service. Normal dispatch does not write replay markers, so later scans can redeliver already-published events; durable consumer deduplication is a prerequisite. Stop does not drain or cancel in-flight work, and memory-only events can be lost at shutdown. The tests do not validate actual AWS conditional writes, RabbitMQ delivery/confirm semantics, queue durability, consumer side effects or restart recovery of real services.

### Non-cluster integration preparation

`backend/src/s3EventArchiveSource.js` is an injected-SDK, full-prefix scan candidate for the reconciler. It paginates with the expected account owner, bounds each downloaded body, detects repeated continuation tokens, and fails the scan on listing, stream or key errors rather than silently treating it as complete. A scan is not a snapshot; repeat full scans to catch concurrent insertions behind the listing. Fake-SDK tests do not establish real S3 pagination, permissions, lifecycle, throttling, abort/timeouts or retention. SDK installation, independently durable replay marker deployment, protected identities and actual S3 testing remain outstanding. The adapter is not wired to the application or an AWS account.

A disposable **local-only** RabbitMQ drill is available in `data-loader/integration-rabbitmq-docker.py`. It requires Docker Engine 28+ on a local Docker context, Python 3, Node and `npm ci` in `backend/`; it pulls `rabbitmq:4.1`, creates a uniquely named bridge/container with a synthetic random user and loopback-only published port, and removes only created resources after checking their labels. If cleanup fails, inspect the printed names manually; never delete anything else. The container and bridge are temporary, but the pulled image may remain. From the repository root:

```sh
python data-loader/integration-rabbitmq-docker.py
```

The drill creates a queue only in that synthetic broker. The owner reported a successful earlier run testing a mandatory return and confirmed persistent routed message, followed by cleanup. The updated drill additionally queues a second message, gracefully restarts the same disposable broker container, then checks the existing queue and consumes that message without redeclaring the queue. The owner reported pulling through commit `940197a` and successfully running the updated Docker drill: the mandatory return was rejected, the first confirmed event was consumed, a second confirmed persistent event survived a graceful restart of the same disposable broker container, and the synthetic resources were removed. This is owner-reported local evidence; the output did not independently identify the broker image digest. Neither version tests production configuration, TLS, abrupt crash, node or volume loss, cluster teardown/recreation, replay, consumer deduplication, 30-day retention or AWS. Do not point the Node drill at any existing broker.

`backend/src/s3ReplayMarkerStore.js` adds a generation-scoped conditional marker adapter candidate, with fake-SDK tests for collisions, malformed or truncated bodies, access errors and fail-closed reconciliation. Only explicit `NoSuchKey` is treated as absence; S3 permission configurations that return an ambiguous 403/404 will therefore block replay until resolved. The marker records broker confirmation only, not consumer effects; crashes or competing workers can still duplicate events. Actual S3 conditional writes, encryption, IAM, generation selection, lifecycle, timeouts, and marker protection have not been tested or deployed. Consumer deduplication and marker retention remain separate requirements.

### Local drain candidate

The disconnected worker and pipeline now expose `beginDrain()`: it rejects new enqueues while keeping existing bounded retries active. `bufferDrained` is true only while draining, with no local operation in flight, and with a consistent, known-empty, closed-for-enqueue buffer. Tests cover retry, rejected new events, hanging dependencies, unknown status and waiting for a broker confirm. This is **not** a teardown authorization, a promise of no previous losses or proof of consumer processing, broker durability or archive retention. Stop ingress first; independently monitor rejection/failure counters, enforce a reviewed deadline and handle an undrained buffer without deleting data. `stop()` still stops scheduling immediately and can leave volatile events behind. This prototype is not integrated with the application's signal handling or Kubernetes termination.

### Archive consumer candidate and local broker drill extension

`backend/src/eventArchiveConsumer.js` implements a single-flight, manual-ack archive consumer against injected adapters and the separately provisioned versioned queue. It acknowledges only after a conditional archive create or matching duplicate; malformed or conflicting deliveries, storage errors and ambiguous broker errors halt the consumer. The owner must close the dedicated channel to requeue unacknowledged messages and investigate failures; stopping does not cancel in-flight work. Unit tests use in-memory adapters and cover failures, duplicate delivery, ambiguous acknowledgements and shutdown races. The consumer is **not** wired into the running application, a scheduler or AWS; a separate downstream consumer must still atomically deduplicate its own side effects.

The local RabbitMQ drill now additionally attempts a synthetic archive failure, closes the dedicated channel, verifies redelivery, then archives two copies under the same ID in an **in-memory** synthetic store. The owner reported a successful local Docker run of this updated drill after pulling the changes through `8a8e033`: two confirmed synthetic events survived a graceful restart, simulated archive failure left an event unacknowledged and channel closure requeued it, duplicate IDs resulted in one in-memory test archive record, and the disposable resources were removed. The store was a synthetic in-memory fake. This cannot establish durable S3 semantics, actual consumer deployment, multi-process deduplication, 30-day retention, abrupt-crash safety or application fail-open behavior. The run output does not independently identify the broker image digest.
