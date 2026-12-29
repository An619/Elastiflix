# Full-catalog Logstash rebuild test (local Docker only)

This opt-in test runs the repository's **unmodified** `elk/logstash/pipeline/movies.conf` and `elk/logstash/templates/movies-template.json` with the checked-in movie dataset on new disposable Elasticsearch and Logstash containers. At the inspected branch baseline those files matched the corresponding Kubernetes ConfigMap entries after line-ending normalization; this is repository evidence, not proof of a deployed configuration. The image version is `9.1.0`, matching the repository's manifests. No existing Docker containers, indexes, aliases, volumes, AWS resources or Terraform state are used.

## Requirements and safety

- Docker Desktop in Linux-container mode, local Docker context, **Docker Engine 28.0.0 or newer**, Python 3.9+, and enough disk for potentially large image downloads and temporary data. The test requires internet for images.
- Allow at least **3.5 GiB of container memory limits combined** (2 GiB Elasticsearch and 1.5 GiB Logstash), plus Docker/Desktop/host overhead. The startup and indexing wait can take 15 minutes or more, excluding downloads. Avoid a live demo while it runs.
- Elasticsearch authentication and TLS are disabled **only inside the disposable test**. The harness requests an automatically selected `127.0.0.1` port and rejects unexpected bindings, checks its unique cluster identity, and uses a uniquely named bridge network. That network is **not internal**: test containers have outbound network access. Do not run on an untrusted network. No credentials or AWS configuration are passed to either container.
- It creates and removes only uniquely named test containers/network by their exact Docker IDs. The generated NDJSON uses a temporary directory; no tracked dataset is rewritten. Docker may retain downloaded images. If the process is killed, Docker returns no ID, or cleanup fails, inspect the specifically printed resource names before manual cleanup; never use blanket prune commands.

## Run from the repository root

```sh
python data-loader/integration-catalog-docker.py
```

The harness validates the compressed dataset SHA-256 against the reviewed copy, then generates NDJSON from the actual repository file. It prints the dataset, pipeline and template hashes. It requires a nonempty dataset with unique IDs and usable title/vote fields, bounded to 10,000 records for this single-page test. A changed dataset requires review and a deliberate baseline update—not bypassing the check.

The test waits for Logstash to index all records, verifies the repository template's mapping fields, compares **all IDs and selected fields** (`id`, `title`, `vote_average`, `user_score`) against the dataset, and checks three title queries. It rejects incomplete/timed-out searches and unexpected, missing or changed records. A pass does **not** assert equality of every source field or validate the app's API, inference features, TLS/security, real AWS configuration, full restore, alias cutover, rollback or zero downtime. The test can fail because of image availability, machine resources, Docker networking, template/pipeline errors or data issues; do not weaken safety checks to force a pass.

The owner reported a passing local Docker run at branch commit `a50c9b5`, covering 6,959 IDs, selected fields, mappings and three title searches. Report the final output and any errors without private data or credentials. If cleanup reports failure, inspect only the named resource; do not delete anything else.
