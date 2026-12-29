# Offline snapshot schedule and teardown model

This is a synthetic decision model, **not an operational scheduler or teardown gate**. It does not query Elasticsearch, verify a catalog, create snapshots, persist evidence, send alerts, prevent teardown, or access AWS. Its caller supplies every observation; supplied evidence is not independently authenticated or checked for completeness. `eligible_for_further_checks` is not permission to tear down a cluster.

## Model assumptions

- Each evaluation describes one explicit `staging` or `production` environment. A running, reachable cluster with no successful complete snapshot is due for a snapshot. The model uses a **proposed** 24 elapsed hours since the latest observed successful complete snapshot as its daily boundary; the precise production schedule and retry window remain to be reviewed. Failure, partial shards or a missing observation conservatively result in `due`.
- An absent cluster cannot take snapshots, so the result is `cluster_absent`, not a claim that its schedule was met. At startup, a future orchestrator must reload trustworthy per-environment evidence and evaluate the schedule after catalog verification. An unreachable Elasticsearch while the cluster runs yields `unknown` and blocks teardown; it must never be interpreted as success.
- A teardown is eligible only for **further checks** when the caller reports a successful complete snapshot, started after both a teardown request and verification of the same catalog/environment, and completed less than 24 hours ago. This ordering is intentionally conservative. Missing, mismatched or stale observations block. Malformed data, future times, unknown states or conflicting environments raise an error: a real integration must catch all errors and block, not bypass the gate.
- A successful snapshot is not proof that it can be restored. A real workflow must also confirm trusted evidence, repository identity, catalog immutability or change detection, actual snapshot contents and shard completion, a protected recoverable copy, no concurrent mutation, and every other approved teardown prerequisite. A stale or fabricated caller claim is not valid evidence. The model has no override and cannot express owner risk acceptance.

## Run offline tests

From the repository root:

```sh
python3 -m unittest discover -s data-loader -p 'test_snapshot_schedule_model.py' -v
```

The tests use only in-memory synthetic examples. They exercise first and missed runs, the 24-hour boundary, failed/partial snapshots, missing and mismatched evidence, unavailable Elasticsearch, an absent cluster, and malformed input. They do not prove a live schedule, actual catalog verification, AWS access, or enforced teardown behavior.

## Before any integration

Design durable tamper-resistant per-environment evidence and authenticated collection, trusted clocks and drift handling, catalog changes between checks, snapshot/repository identities, in-progress operations, retries and alerts, process crashes and concurrent changes, and fail-closed control of the actual teardown path. Determine how a separately authorized risk acceptance would be recorded. Obtain a reviewed implementation, integration tests, cost estimate and explicit AWS approval before deploying or changing resources.
