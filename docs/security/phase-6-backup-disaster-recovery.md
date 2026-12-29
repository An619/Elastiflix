# Phase 6 — Backup, restore, and disaster recovery

> **Current branch safety update:** This older document contains historical objectives and design assumptions. The owner-approved objectives and movie snapshot policy are in the [operational baseline](../production-phase-0-operational-baseline.md) and [retention design](snapshot-retention-cleanup-design.md). The legacy SLM policy can violate minimum retention; `apply-policy` now refuses. This does not alter any policy already installed. No AWS backup has been verified.

## Status: tooling and procedure in place, backups NOT active

This phase contains an operator-run Elasticsearch snapshot client and historical restore procedure. The legacy SLM policy is unsafe for the approved retention target and its application is disabled. Nothing here creates a bucket, IAM role, repository, snapshot, or restore. No AWS backup has been verified.

The tooling was ported from PR #32 (`arena/90ec80bf-elastiflix`), which shares no
history with the current `main`. It was reviewed and re-tested here rather than
merged, and two extra refusal tests were added (plaintext-HTTP endpoint and a
non-conforming snapshot name).

## Probe results (what exists in current `main`)

| Component | State | Evidence |
|---|---|---|
| Elasticsearch snapshot/SLM tooling | **Delivered on this branch** — was absent from `main`, only on PR #32 | `git diff origin/main origin/arena-90ec80bf` lists `scripts/elasticsearch-snapshot.sh` as added; restored here as `scripts/elasticsearch-snapshot.sh` + mocked test |
| Terraform state bucket durability | **Unverified** — actual encryption, versioning and locking depend on the selected backend and AWS configuration | `terraform/backend.tf` and operator-supplied backend configuration |
| MinIO | **Removed** — was demo-only with placeholder credentials and never a backup target | deleted in #58 |
| Velero | **Absent, and no longer claimed** — `README.md` used to mention it; this branch removed that claim (see `docs/audit/repository-architecture.md` finding A5). No manifests, no namespace | `grep -rn velero` returns only audit documents |
| Restore ever tested | **No** | no snapshot has been taken |

The former `terraform/backend-bootstrap.tf` was accidentally part of the EKS
root, not a separate backend-management root. Its historical configuration is
preserved as inactive `docs/examples/state-backend-hardening.tf.txt`; it is not
apply-ready and does not prove backend durability is configured. Existing states
that contain those resources require a reviewed independent-state migration;
see `docs/runbooks/eks-day.md` before planning or applying.

## Recovery objectives — proposals, not commitments

| Data / service | Proposed RPO | Proposed RTO | Approach and caveat |
|---|---:|---:|---|
| `elastiflix-movies` index | 24 h | 4 h | Daily SLM snapshot to an approved S3 repository; restore into an empty index or isolated cluster. Requires one successful scheduled snapshot **and** a timed restore drill. |
| Terraform state | 24 h | 4 h | S3 versioning plus DynamoDB PITR (same region). Not a regional failover design. |
| Redis | none | 1 h | Recreate as a cache. Cache contents are not authoritative (ADR-0004). |
| RabbitMQ `search_events` | best effort | 4 h | Recreate the broker. Historical search events may be lost; they are analytics, not system-of-record data. |
| Git (manifests, rules, dashboards, Terraform, this runbook) | commit | 4 h | Re-apply reviewed configuration after dependencies are restored. |
| Prometheus TSDB, Elasticsearch/Kibana logs | none | n/a | Deliberately out of scope. Do not describe this as a complete backup story. |

These numbers are planning targets for a single-node demo deployment. They are
**not measured**, and nobody has demonstrated them.

## Elasticsearch snapshot design

- **Retention redesign required.** The legacy 02:30 UTC SLM policy used `expire_after: 30d`, `min_count: 7`, and `max_count: 35`; it could delete snapshots before 30 days. The script refuses to apply it. Existing installed policies remain unchanged; safe scheduling and cleanup are not implemented.
- **Destination:** an existing, approved, dedicated S3 bucket — never the
  Terraform state bucket. Requires public-access blocks, TLS-only access,
  server-side encryption, versioning, access logging, and an approved retention
  policy. Do not attach an independent S3 lifecycle expiry to snapshot objects:
  SLM must remove complete snapshots coherently.
- **Identity:** the Elasticsearch nodes need the S3 repository plugin and an AWS
  identity scoped to the bucket prefix — IRSA where possible. No static keys in
  manifests or Git.
- **Credential:** a dedicated Elasticsearch API key with only the repository,
  SLM and snapshot permissions required, stored in an operator-managed file. Do
  not use the `elastic` superuser and do not reuse the application's search key.
- **Cross-region replication is not configured.** Same-region snapshots do not
  survive a regional outage or account loss. Do not claim regional DR until a
  second region, bucket, key and replication role are approved and funded.

## Operator procedure: not yet approved

Do not enable this legacy procedure against AWS. A safe policy, isolated IAM,
SSE-S3 bucket controls, scheduling and cleanup need implementation and tests,
plus an approved cost estimate and change plan. The client now requires an
explicit staging/production environment and writer/read-only mode when
registering, and requires an exact confirmation phrase. Registration can update
an existing repository; the script does not enforce the single-writer rule or
IAM isolation. Use read-only registration for recovery. See the
[retention design](snapshot-retention-cleanup-design.md) for remaining gates.

## Restore and drill procedure

1. Start from an isolated, empty cluster. Confirm the repository is registered
   and verified, TLS trust works, the snapshot is listed, and its state is
   `SUCCESS`.
2. Restore into a **staging index** first:

   ```bash
   RESTORE_TARGET_INDEX='elastiflix-movies-dr-test' \
   CONFIRM_RESTORE='RESTORE elastiflix-movies into elastiflix-movies-dr-test from <snapshot>' \
     scripts/elasticsearch-snapshot.sh restore '<snapshot>'
   ```

   The script refuses a missing or non-`SUCCESS` snapshot, any target index that
   already exists or cannot be checked, and any restore without the exact
   confirmation phrase. It never deletes an index and always sets
   `include_global_state=false`.
3. Verify: cluster health, document count against the source, mappings and
   settings, representative search results, and application reads. Record the
   measured time and the age of the restored snapshot.
4. Production recovery: freeze writes, follow incident/change process, prefer
   restoring to a new index, verify, then a reviewed cutover. The application
   uses a concrete index name, not an alias — `ES_INDEX` changes are deployment
   changes, not restore steps.
5. Record snapshot ID, source/target, document counts, measured RPO/RTO,
   failures and remediation. Repeat at least quarterly and after material
   Elasticsearch, IAM, storage or repository changes.

The client is not a backup monitor. Alerting on missing or failed SLM runs,
bucket capacity, and restore failures must be configured and tested separately.

## Minikube / local

Local clusters have no S3 repository and no IAM role. Options, in order of
preference: (a) skip snapshots locally and treat the loader as the source of
truth (`data-loader/` can re-index from scratch), or (b) register a MinIO-backed
snapshot repository with its own explicitly local credentials. Never reuse an
AWS production credential locally.

## Validation performed

- `bash -n` passes for the snapshot client and its test.
- `scripts/test-elasticsearch-snapshot.sh` passes with a mocked `curl`: it
  asserts explicit repository registration and rejection of the unsafe policy, that the API key never appears in
  curl arguments or the request body, that restore requires the exact
  confirmation phrase, that an existing target index is refused, that a
  non-`SUCCESS` snapshot is refused, that the staging rename is applied, that a
  plaintext HTTP endpoint is rejected before any request, and that a
  non-conforming snapshot name is rejected before any request. **No network,
  cluster or AWS call is made.**
- Terraform state durability was reviewed statically; no plan or apply ran.

## Outstanding owner actions

- Approve RPO/RTO and retention per environment.
- Provision or select the dedicated S3 snapshot bucket; approve region,
  encryption/KMS, access logging, versioning, retention and cost.
- Configure the least-privilege identity and Elasticsearch API key; confirm the
  repository plugin is installed on every node.
- Enable the SLM policy, monitor its success and freshness, and complete a timed
  restore drill.
- Decide whether a second-region copy is required, and fund it.
- Design and review independent state-backend management, including recovery
  and any required imports; do not manage the EKS backend from its own root.
