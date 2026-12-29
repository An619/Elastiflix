# Local synthetic snapshot and restore drill

**Scope:** Two new disposable local Elasticsearch 9.1.0 containers on separate dedicated Docker bridge networks. The test creates a tiny synthetic index, takes a filesystem snapshot, stops the disposable source, copies that snapshot via a temporary host directory, and restores it into a fresh index on the isolated target. It checks shard success, documents, mappings, a title search, and that a synthetic control alias stays unchanged. No alias cutover occurs.

This is **not an AWS S3 backup**, a full-catalog snapshot, encryption/IAM/KMS verification, app-level recovery or proof of the two-hour production recovery objective. It does not contact AWS, use real application data, touch existing Elasticsearch clusters or change Terraform state. The two Docker networks are dedicated but are regular bridges, so containers can make outbound connections. TLS and authentication are disabled **only inside the disposable local containers**; do not run on an untrusted network or copy real/sensitive data into the test.

## Before running

- Docker Desktop with Linux containers and a local Docker context, Docker Engine **28.0.0 or newer**, Python 3.9+, internet if the Elasticsearch image is not cached, and enough memory/storage. Each container has a 2 GiB limit; the source is stopped before the target starts, though Docker Desktop and the host still need additional overhead. The test refuses a nonlocal Docker context or `DOCKER_HOST` override.
- Run outside a live demo; this can compete for local CPU and memory. The test uses a randomly selected loopback port and verifies the actual binding and unique cluster identity for each container.
- The snapshot is held only in a temporary local directory, then copied into the disposable target. Docker copy can change ownership, so the test runs `chown` as root **inside that target container only**, on the copied temporary snapshot path. It doesn't mount a host directory into the container.
- Cleanup removes only the test containers and networks by their exact returned IDs, and normally removes the temporary directory. It does not prune Docker or remove unrelated volumes/images. If interrupted or cleanup fails, inspect the specific resource names printed by the test; never use blanket prune commands.

## Run from the repository root

```sh
python data-loader/integration-snapshot-docker.py
```

A passing result reports a successful source snapshot, restored synthetic documents/mapping/search, unchanged control alias, and a local elapsed time. That elapsed time is **not** the approved recovery-time objective: it excludes AWS infrastructure, backup access, actual data volume, security prerequisites, application startup and validation. The temporary snapshot is deliberately discarded when the drill ends, so it is not a retained backup.

The owner reported a passing local Docker run of the synthetic snapshot and restore drill after being directed to branch commit `9e66dbf`. The reported copy, target startup, restore and checks took 17.7 seconds; the disposable resources were removed. This is not an AWS recovery measurement. Share the final output or errors without credentials or private information. If the test fails, do not redirect it to an existing cluster or manually delete unfamiliar resources.
