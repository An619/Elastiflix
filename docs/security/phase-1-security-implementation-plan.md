# Phase 1 — security implementation and validation plan

**Status: in progress; no production deployment or spending authorized.** The owner approved Phase 0 as a *limited planning baseline*, not as production approval or risk acceptance. The owner selected private Elasticsearch, authentication and TLS before a public demo. The budget is $50/month across the account; planning costs are not cost guarantees. Preserve the existing state bucket, both Elastiflix secrets and all existing data.

## Repository baseline (static inspection, not live state)

- `kubernetes/elastic-stack/elasticsearch.yaml` is a single-node Elasticsearch 9.1.0 StatefulSet with authentication, HTTP TLS and transport TLS explicitly disabled and plaintext probes. Its Service is internal ClusterIP by default; a Service and NetworkPolicy YAML are not evidence of network isolation. CNI enforcement and effective policies remain unverified.
- The backend's four Elasticsearch connectors currently use `ES_HOST` and `ES_API_KEY`; the app ConfigMap supplies HTTP. Inspection of the installed Search UI connector shows it uses Node `fetch` and its documented connection options expose headers, not a per-client CA; simply setting an Elasticsearch JS client `tls` option would not secure this path. The opt-in backend TLS path uses separate fixed file mounts; the existing general file-secret helper remains limited to Redis and RabbitMQ. A real scoped service identity and integration tests remain required; do not put an API key in a ConfigMap or Git or globally disable TLS verification.
- Kibana and Logstash use HTTP, with Logstash pipeline output configuration needing coordinated changes. Metricbeat configuration also refers to Elasticsearch over HTTP. All live clients, bootstrap jobs, probes, Filebeat/Metricbeat, dashboard loader, snapshot tooling, Logstash plugins and any local user/dependency must be inventoried before a cutover; some may be inactive and must not be assumed deployed. The existing snapshot script requires HTTPS and an Elasticsearch API key, but real S3 access and restore are untested.
- Search remains anonymous to visitors; admin identities, Kibana access, ingress, TLS and authorization need a separate, explicit design. TLS on Elasticsearch alone does not secure ingress, AWS IAM, Kubernetes Secrets, logs or RabbitMQ/Redis.

## Recommended low-cost design (not deployment configuration)

1. Generate a dedicated local-test CA and short-lived test certificates only inside an isolated, disposable Docker test environment. For a future deployment, select and document CA custody, secret storage, DNS SANs, trust distribution, issuance, expiry, rotation and recovery before enabling TLS. Private certificates can avoid paid certificate services, but operational effort and any secrets/storage or monitoring charges remain; verify actual regional costs. Never reuse test keys or commit private keys. Use authenticated TLS for HTTP and transport; no `verification_mode: none` or equivalent, and verify wrong CA/hostname failure.
2. Create distinct least-privilege identities for backend search, Logstash ingestion, Kibana, operational probes and snapshots. Scope privileges to actual indices, APIs and required inference capabilities after testing. Bootstrap privileged identity is temporary, operator-only and not shared with the application. Avoid fixed default secrets; scope and rotate credentials. Exact roles must be validated against Elasticsearch 9.1 and each real client; do not infer correct permissions from a manifest.
3. Keep Elasticsearch, Kibana management and other administration private; restrict service access with security groups, Kubernetes NetworkPolicy with confirmed CNI enforcement, authentication/authorization, TLS and operator access controls. A YAML label is not a security boundary against an attacker with workload mutation permission. Visitor search ingress needs its own HTTPS, request limits, abuse control and cost analysis. No public access or traffic change is authorized here.
4. Roll out only as a reviewed coordinated change after proving TLS/auth integration for every client, health probes, startup, data loader, backup and rollback. No direct changes to a live stateful index, existing PVC, state bucket or secret. A partial switch can break the demo: preserve availability, use isolated staging, and verify data and recovery before a cutover. Security and operations tests precede any production exposure.

## Static preflight (limited)

`scripts/check-elasticsearch-security.py` reads only selected local YAML and returns `NOT READY` if explicit server security/TLS flags or the backend/Kibana/Logstash HTTPS endpoint fields or the backend ConfigMap TLS-mode selection are absent or insecure. It does not evaluate effective environment overrides or mount contents. Missing, malformed or ambiguous manifests fail closed. It does **not** check CA validity, hostname verification, certificate rotation, identity scope, endpoint reachability, effective network policy, ingress, other clients, or any live configuration. Passing the script is not permission to deploy; it is not integrated into CI or an operational gate. It intentionally flags the existing demo manifest, without changing it.

The checker and its synthetic tests require pinned `scripts/requirements.txt`. On Windows (Git Bash or PowerShell), after installing Python dependencies in an isolated virtual environment, run from the repository root:

```sh
python -m unittest discover -s data-loader -p 'test_elasticsearch_security_preflight.py' -v
python scripts/check-elasticsearch-security.py
```

The test suite should pass; the **current repository baseline is expected to report NOT READY and exit 1** until a coordinated secure implementation changes those manifests. Do not alter existing workloads merely to make a static check green.

The [access and risk matrix](phase-1-access-and-risk-matrix.md) captures current exposure, intended identities and outstanding negative tests.

## Required Phase 1 exit evidence

- Access matrix with anonymous search and authorized admin behavior; isolated tests proving wrong/absent credentials are denied, least-privilege accounts cannot exceed scope and trusted authorized flows work.
- Positive and negative TLS tests for all clients and probes, wrong CA, expired certificate and hostname mismatch; a tested rotation and rollback procedure. Network tests must verify actual CNI/security-group enforcement, not just YAML.
- Review and test ingress, request size/rate controls, identity/RBAC, privacy and secret lifecycle; reconcile diagnostic loss and event schema compatibility. Verify test data only and avoid exposing actual terms or credentials.
- Review scoped infrastructure changes and estimated costs including compute, NAT, retained secrets, certificates, monitoring and traffic. Any AWS test needs explicit owner approval, a plan and cleanup protecting data. Complete an independent security review or documented owner-approved exception before Phase 1 exit. Offline tests alone cannot close the phase.

## Local backend TLS integration (not deployment-ready)

All four backend connector modes select shared options through `backend/src/elasticsearchConnectorOptions.js`. `ES_SECURITY_MODE=tls` requires an explicit HTTPS `ES_HOST`, `ES_API_KEY_FILE=/run/secrets/elastiflix/elasticsearch-api-key` and `ES_CA_FILE=/run/secrets/elastiflix/elasticsearch-http-ca.crt`. Only those fixed mount paths are read. A missing, unreadable or invalid mount fails startup with no plaintext fallback. The API key is not supplied to the Search UI connector options or logged. The custom HTTPS transport checks the certificate chain and hostname, bounds responses, rejects HTTP errors without logging response bodies, and uses an absolute request deadline. The rerank mode has a 30-second deadline; the other modes use 10 seconds. Existing legacy rerank connection options are preserved but the installed native-fetch connector does not appear to enforce them.

**Compatibility warning:** absent `ES_SECURITY_MODE` currently selects the existing insecure legacy configuration to avoid breaking the demo; an unknown mode fails startup. This default is not a secure deployment setting. No Kubernetes manifests were changed, so the existing cluster remains insecure and must not be exposed publicly. Do not treat the opt-in as a complete ES security implementation.

The CA and key are read once when each connector is initialized. Secret updates do not automatically refresh a running process: a coordinated rolling restart, with overlapping valid identities and trusted CAs as appropriate, is required. A safe CA/key rotation and rollback is a design requirement, not yet tested. Do not revoke the old identity or CA until replacement workloads are verified; plan recovery before any change. Never commit secret values.

The Node tests generate temporary, one-day synthetic certificates using local OpenSSL and a fake HTTPS service. Trusted CA, hostname and API key succeed through the options factory and the real installed Search UI connector; wrong CA, hostname or key fail. Timeout, oversized response and malformed JSON are also tested. A separate mock-based wiring test covers all four modes; it does not prove their Elasticsearch query compatibility. The TLS test skips if OpenSSL is absent; a skipped test is **not** a pass. This is not a real Elasticsearch integration test and does not validate role privileges, mounted Kubernetes Secrets, TLS transport between ES nodes, other clients, or rotation. No AWS resource is contacted.

Before deployment: review all connector modes against real Elasticsearch, verify CA/secret mounts, scope identities, coordinate Kibana/Logstash/ingestion/probes/backup, and run the positive and negative runtime tests and rotation/rollback drills above. External security review or an owner-approved exception remains a gate. No cloud or production changes are authorized by these local changes.

## Laptop Docker handoff

The owner reported a successful [local Docker security drill](../runbooks/phase-1-local-security-drill.md): anonymous and invalid credentials were denied, wrong CA and hostname rejected, the actual Search UI connector and custom TLS transport searched the synthetic Elasticsearch 9.1 node, and the scoped reader and synthetic API-key rotation checks passed. The helper tests also passed; cleanup reported no failure. This is owner-reported evidence from a disposable single-node instance, not a live staging or production test. Its documented limitations mean it cannot close Phase 1.

## Backend dependency audit follow-up

The owner's `npm ci` reported five moderate findings. A subsequent local audit identified these in development dependencies: `nodemon`, `c8`, `test-exclude`, `glob` and `minimatch`. The production dependency-only audit (`npm audit --omit=dev`) reported zero findings at the time of the check; this does not cover image OS packages or future advisories. The production Dockerfile installs with `--omit=dev`, whereas the development Dockerfile includes development packages.

The lockfile was updated within the existing `nodemon` version range to 3.1.15, reducing the full audit to four moderate development-tool findings. Clean install, backend tests and coverage tests passed locally on Node 22. The updated development-only minimatch declares support for Node 20 or >=22, not Node 21; that dev-dependency compatibility distinction needs review against the backend package's broader >=20 engine declaration. Remaining findings involve the `c8` / `test-exclude` glob-matching chain; do not process untrusted file patterns through those developer tools. Do not blindly run `npm audit fix --force`: its proposed major update changes supported Node versions and must be evaluated for remaining transitive advisories and compatibility. Track and resolve or explicitly review those findings before release; the audit result is point-in-time, not a security guarantee.
