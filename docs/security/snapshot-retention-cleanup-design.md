# Movie snapshot retention and recovery: design and offline model

**Planning only. No AWS resources, repository changes, snapshot deletion or recovery have been authorized or performed.** The owner's target is at least 30 days per movie snapshot, retaining the last good copy longer when needed. Verified catalog snapshots are planned after verification and before teardown, plus daily while the cluster runs. This does not change the separate search-event retention requirement.

## Proposed operational design

1. Use a dedicated repository per environment with a single writer, and a read-only recovery registration. Identify snapshots by repository and immutable snapshot identity, not name alone. Confirm catalog authority, expected indices and mapping, and successful complete shards before accepting a snapshot. Record completion time, provenance, identity and catalog verification evidence externally in an access-controlled durable inventory; distinguish snapshot success from a successful isolated restore. Design the evidence store and access policies before deployment.
2. Before teardown, create a snapshot after catalog verification, wait for complete successful status and record the result. Block teardown or request explicit owner risk acceptance if verification fails. Daily scheduling must account for clusters that are not running at 02:30 UTC and report missed or failed runs.
3. Never delete snapshots before 30 full days since completion. For now, do not automate deletion: the existing SLM `max_count` can violate the minimum, manual snapshots are outside that policy, and SLM cannot run when the cluster is stopped. Design a compatible mechanism that includes all snapshots and prevents concurrent cleanup and repository writes where necessary. Do not use direct S3 object expiry or delete shared repository blobs.
4. Independently restore selected snapshots into a separate cluster/new index; verify completed shards, expected documents, mapping and representative searches, and keep production aliases unchanged. Bind signed-off evidence to the exact repository/snapshot identity and catalog version. Restore evidence is point-in-time and does not prove a snapshot remains intact forever. Treat an unknown, expired, failed or inconsistent inventory or evidence as a reason to stop cleanup and alert the owner.
5. Preserve at least the newest known restore-verified good copy even if older than 30 days. A successful snapshot alone is not sufficient proof of recoverability. Define evidence freshness, failed/partial snapshots, multiple concurrent catalogs, clock trust, in-progress snapshots, permissions, last-copy rules, cost alerts and cleanup ordering before implementation. Longer retention incurs costs; if the $50 budget is threatened, alert the owner rather than silently delete the last copy.
6. When an authorized cleanup system is eventually designed, enumerate the complete repository and reconcile external evidence; make a reviewed plan, recheck identity, age and protection immediately before each deletion, and delete only through supported Elasticsearch snapshot APIs. Account for races, failed deletion, retries, repository corruption and concurrent changes. Avoid treating the offline model below as a cleanup implementation. Verify the final design against the deployed Elasticsearch version and perform isolated tests before any AWS use.

## Proposed AWS boundaries (not deployable policy)

- Prefer separate dedicated staging and production buckets, each with a repository prefix `elastiflix/staging` or `elastiflix/production`; never use the Terraform state bucket. The script requires the environment and fixes the prefix, but neither proves the bucket belongs to that environment nor prevents another writer. Bucket/role restrictions and a reviewed repository ownership procedure must enforce isolation; test both allowed and denied paths.
- Create separate EKS service accounts and short-lived writer roles per environment. Scope bucket listing/location and the Elasticsearch-required object and multipart operations to the respective repository, following the current Elastic S3 repository documentation; Elasticsearch needs deletion for normal repository operations. A separate recovery role must be read-only and authorized only for its intended source repository. Deny cross-environment writes and restrict bucket/policy administration independently. Derive exact actions and conditions from the deployed Elastic/AWS versions and test against real S3 after approval.
- Configure SSE-S3 default encryption on the dedicated buckets. Review enforcement of requests that explicitly select conflicting encryption without accidentally rejecting Elasticsearch requests that rely on bucket default encryption. Verify object encryption in an approved staging drill. Default encryption alone is not an access-control, immutability, or transport control. Enable public-access blocks and TLS-only access; test negative cases and logging. No bucket policy is implemented or verified here.
- With IRSA, validate OIDC trust constraints on namespace and service account, projected token accessibility and the Elastic-documented token path on all relevant nodes. Assess required S3/STS networking and cost. Dedicated roles and names are only proposals; no AWS identities or bucket controls exist as a result of this design.

## Scheduling and teardown design

- The intended cadence is one successful post-catalog-verification snapshot before each approved teardown, and daily while running. A future orchestrator needs durable per-environment schedule state, a trustworthy clock, completion/failure checks, missed-run alerts and a retry policy. A cluster that is absent cannot snapshot; startup should check whether a run is due and take one after catalog verification rather than assuming 02:30 UTC occurred. Exact daily interval, retry windows and alert thresholds remain to be reviewed.
- Catalog verification and successful snapshot completion must be checked before teardown. Block automated teardown if either is unknown or fails, unless the owner separately accepts the documented risk. The current script does not implement this gate, scheduling, monitoring or cleanup; a successful REST response alone is not a verified recoverable snapshot.
- Offline tests exercise rejection of the legacy SLM policy, explicit environment/mode/confirmation and read-only registration request bodies, plus synthetic retention cases. A separate [offline schedule model](../runbooks/snapshot-schedule-offline.md) tests proposed 24-hour and teardown decision rules on caller-supplied evidence; it is not an operational scheduler or enforced teardown gate. No snapshot deletion is automated.

## Offline illustration and tests

`data-loader/snapshot_retention_model.py` has no network, AWS, Elasticsearch or deletion functionality. It classifies **caller-supplied synthetic records**: protects snapshots younger than 30 days, every newest restore-verified copy, and all unverified records; rejects malformed inventory and inventories with no verified copy. Snapshots at least 30 days old that are not protected are labeled advisory only. It cannot verify inventory completeness, real restore evidence, identity, shard state or concurrent changes. A successful unit test is not authorization to delete or evidence that a real snapshot is recoverable.

Run locally from the repository root:

```sh
python3 -m unittest discover -s data-loader -p 'test_snapshot_retention_model.py' -v
```

## Remaining gates

- The owner selected SSE-S3 for movie snapshots. Review its enforcement, bucket and identity boundaries; obtain a current cost estimate and explicit approval before provisioning.
- Review and implement retention, repository/IAM integration, alerts and safe scheduling; test real-world failure and concurrency behavior.
- After explicit approval, run an isolated AWS restore and permission-denial drill; measure actual cost and elapsed time, review evidence and clean up under an approved plan. Phase 0 and production readiness remain open.
