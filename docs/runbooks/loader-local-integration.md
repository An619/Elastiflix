# Isolated loader integration test on Docker Desktop

**Do not delete Minikube or use an existing Elasticsearch cluster.** This is an optional local test with synthetic records; it does not connect to AWS or use Terraform state. It requires Docker Desktop running Linux containers, Python 3.9+ with `venv`/`pip`, enough free memory (the disposable Elasticsearch container is limited to 2 GiB) and internet access for image/package downloads. It uses the project's pinned Python loader dependencies and Elasticsearch `9.1.0` image. Downloads and local storage use resources; no AWS resources are created.

From the repository root on the Arena branch:

```sh
python data-loader/integration-loader-docker.py
```

If your Python command is `python3`, use that instead. The harness rejects `DOCKER_HOST` overrides and nonlocal Docker contexts. It creates a uniquely named Docker bridge network and Elasticsearch container, requests a test port on `127.0.0.1`, validates the reported binding, checks a unique cluster name and uses a temporary Python environment and synthetic dataset. The dedicated bridge is **not internal**: the container can make outbound network connections. Docker documents that engines older than 28.0.0 may allow hosts on the same local network to reach localhost-published ports; use current Docker Desktop and avoid untrusted networks. Elasticsearch authentication and TLS are disabled **only inside this disposable local test**; they must not be disabled in a public deployment. The test does not read, alter or delete Minikube, Docker volumes, other containers, AWS resources or real Elasticsearch indexes.

The test checks successful creation of a new index, refusal to replace an existing one, duplicate-ID rejection before creation, and failure reporting for a real Elasticsearch mapping error. A failed load can leave a partial index inside the temporary container; this is not an approved recovery/cutover method. Elasticsearch connection/version behavior, app search, actual movie data, snapshots, 30-day event retention, alerting, production configuration and zero-downtime recovery are not established by a pass.

The harness attempts to remove **only the exact container and network IDs it created**, even on failure. If interrupted, Docker returns no ID, or cleanup fails, it prints the unique test resource name; inspect that specific resource before manually removing it. Never use a blanket Docker prune command. The downloaded image may remain in Docker's cache. Running a local test can compete for CPU and memory with your existing Minikube cluster, so avoid a live demo window.

The harness itself was written and syntax/offline safety checked in an environment without Docker; its first real Docker execution remains necessary. Report pass/failure output without credentials or private data. If it fails, do not point it at another Elasticsearch endpoint or change existing Docker resources; share the error and investigate.
