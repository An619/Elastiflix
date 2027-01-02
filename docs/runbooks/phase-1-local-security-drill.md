# Phase 1 local Elasticsearch security drill

**Status: owner-reported pass on a local Docker Desktop run.** The four offline helper tests passed, followed by the disposable drill: anonymous/invalid credentials were denied; wrong CA and hostname rejected; the Search UI connector searched the synthetic Elasticsearch node; and the scoped-reader and API-key rotation checks passed. Cleanup reported no error. This is a disposable development test, not a deployment, security approval, staging test or Phase 1 sign-off.

The script starts only a newly named local Elasticsearch 9.1 single-node container, a temporary certificate generator container and an isolated named bridge network. It generates a short-lived synthetic self-signed certificate, bootstrap password and scoped API keys, creates one synthetic document, and removes only the Docker resources whose IDs it created. The Elasticsearch port is randomly assigned on `127.0.0.1` and its binding is checked; Docker Engine 28 or newer is required to avoid older loopback-publishing behavior. The Docker daemon must use a local Unix socket or Windows named pipe; remote contexts and `DOCKER_HOST` are refused. No host folder is mounted into the container, and no AWS resource, real index, state file or existing secret is touched. The bridge is not an internal Docker network, so it may have outbound connectivity. Docker image download needs internet, disk space and about 2 GB available memory for Elasticsearch; local electricity/network charges may apply, but the drill makes no AWS calls.

It checks authentication is enforced; wrong credentials, CA and hostname are rejected; a synthetic least-privilege key can search but cannot write or administer users; the actual backend Search UI connector and custom HTTPS transport can query the real synthetic node; and a replacement synthetic API key works before and after the old key is invalidated. This tests only an illustrative ES reader role; it is **not** proof of the final application's index, inference or other required privileges. The script checks the randomly generated cluster identity before creating test data.

## Prerequisites and command (Windows VS Code Git Bash)

- Run Docker Desktop with a local context and Engine 28+, Python 3.9+, Node 20+ and npm. Allow enough time for the Elastic image download and startup.
- Use a reviewed checkout containing this runbook and `data-loader/integration-security-docker.py`. Do not paste secrets or real endpoint URLs into the command.
- At the repository root:

```bash
cd backend
npm ci
cd ..
python -m unittest discover -s data-loader -p 'test_security_docker_harness.py' -v
python data-loader/integration-security-docker.py
```

The offline helper tests should pass before starting the Docker drill. `npm ci` downloads backend dependencies and changes local `backend/node_modules`, not AWS. The Docker drill prints PASS lines and exits zero only when its checks and cleanup succeed. If it fails, send the final **sanitized** `SECURITY DRILL FAILED` line and any PASS lines; never share passwords, API keys, CA private keys, Docker inspect output or container environment. The script deliberately suppresses potentially sensitive command details, so a failure may need further local diagnosis. If cleanup fails, it reports the unique disposable names to inspect; do not use bulk prune commands or remove unrelated resources. If a command fails before an ID is returned, an ambiguous test resource could remain: inspect only names with the printed or visible `elastiflix-security-` prefix and confirm the unique ID and label before manual cleanup. Docker may retain the downloaded image for reuse; the script does not delete images.

## What this does not establish

- Not the Kubernetes deployment or its Secrets, service-account/RBAC or NetworkPolicy behavior.
- Not transport TLS between multiple Elasticsearch nodes, or expired-certificate rejection, CA rotation and rollback.
- Not real Kibana, Logstash, Beat, loader, snapshot or inference integration; not all four application query modes.
- Not public ingress, abuse controls, privacy history, independent security review, cost/billing or AWS staging evidence.
- Not a production credential rotation procedure. The synthetic key test does not restart application pods or prove secret-mount refresh.

Keep Phase 1 open until the remaining controls are implemented and actual positive/negative tests, rotation, and review (or an owner-approved exception) are documented. AWS resources or spending require a separate reviewed plan and explicit approval.

## Extended Kibana and Logstash drill (owner-reported pass)

After pulling the commit containing `security_client_drill.py`, the owner can opt in to a longer test:

```bash
cd backend
npm ci
cd ..
python -m unittest discover -s data-loader -p 'test_security_docker_harness.py' -v
python data-loader/integration-security-docker.py --clients
```

This repeats the already-passed Elasticsearch test on a fresh disposable cluster, then downloads and starts Kibana 9.1 and Logstash 9.1 **one at a time** on the test network. Elasticsearch and Kibana each have a 2 GiB container limit; allow at least 4 GiB for Docker Desktop plus host overhead, and several gigabytes of disk/image download. It can take several minutes. Kibana's temporary HTTP port is published only on loopback; this is deliberately not a production ingress design. Only a synthetic ES CA certificate (not its private key) goes to client containers. Temporary tokens and API keys are synthetic, placed in those disposable container environments, and must not be copied from container inspection or logs.

The extension checks Kibana becomes available using a service token and verified HTTPS to the synthetic ES node, anonymous access to a management API is denied, and a synthetic operator succeeds. It then creates a synthetic index and limited writer key, verifies that key cannot administer users, and runs the repository movie pipeline's **input/filter stages** with a test-only verified-TLS output and one synthetic movie. It checks the title and derived score in ES. It does not run the repository's existing insecure output unchanged, test template management, prove exact production roles, or test wrong-CA/wrong-key behavior in Kibana or Logstash. The ES node and client containers are single-use and removed by ID; as before, only exact uniquely named test resources may be inspected on cleanup failure. Images may remain cached.

The owner reported that the corrected extended drill passed: Kibana connected to the disposable secured ES node with verified TLS, anonymous management was denied and a synthetic operator allowed; Logstash indexed the synthetic movie with a scoped writer key and verified TLS. Cleanup reported no error. The sandbox did not run Docker; its offline tests use mocks. If a later run fails, report only the printed `PASS` lines and sanitized `SECURITY DRILL FAILED` line; never share container environment, log dumps, tokens, CA private keys or Docker inspect output. Runtime failure may require a reviewed harness correction and rerun. This does not test Kubernetes, actual client mounts or network policies, CA rotation, ingress, public HTTPS, AWS, or a security review; Phase 1 stays open.

### First extended run and correction

The owner's first extended run repeated the Elasticsearch passes but stopped at service-token creation with HTTP 400, before Kibana started. The harness had sent an empty JSON body to an Elasticsearch 9.1 endpoint that does not accept a body. The harness now sends a bodyless POST and an offline regression test checks that request shape. The [Elasticsearch 9.1 handler](https://github.com/elastic/elasticsearch/blob/v9.1.0/x-pack/plugin/security/src/main/java/org/elasticsearch/xpack/security/rest/action/service/RestCreateServiceAccountTokenAction.java) reads URL parameters and does not consume a request body; its [base handler](https://github.com/elastic/elasticsearch/blob/v9.1.0/server/src/main/java/org/elasticsearch/rest/BaseRestHandler.java) rejects unconsumed content. The corrected extended drill subsequently passed on the owner’s laptop, as described above.

## Negative client checks (owner-reported pass)

To test wrong trust and revoked credentials for both clients against a **new disposable** cluster:

```bash
python -m unittest discover -s data-loader -p 'test_security_docker_harness.py' -v
python data-loader/integration-security-docker.py --negative-clients
```

This repeats the positive Elasticsearch, Kibana and Logstash drill first, then starts four additional clients **one at a time**. It generates a second unrelated synthetic certificate; gives Kibana/Logstash either that wrong trust anchor or a validly formed synthetic credential verified as working and then revoked; and looks for an explicit TLS or authentication denial in each client's logs. Raw logs are inspected locally inside the script and never printed. Each Logstash negative check also confirms its unique synthetic document was not indexed. Absence of a document alone, a container crash, or a timeout is not considered a pass. If the expected version-specific denial message isn't recognized, the test fails rather than assuming protection. All credentials and indices belong only to the disposable cluster.

The owner reported a passing Docker run for all four wrong-CA and revoked-credential checks, including absent Logstash test documents. The sandbox itself has only run offline mocked tests. It may require multiple minutes, Docker Desktop memory and cached Elastic images as above. Share only PASS lines or the sanitized failure line; do not share Docker logs or environment values. Cleanup removes only created IDs; printed unique test names identify possible leftovers if cleanup fails. This does not test the deployed manifests, all client roles, inter-node TLS, expired certificates, CA rotation, Kubernetes network enforcement or AWS; it cannot close Phase 1 on its own.

### First negative-client run

The owner reported that all positive checks and Kibana's wrong-CA check passed. The subsequent Kibana revoked-token check timed out without a recognized denial; the Logstash negative checks did not run. The test had already verified the synthetic token worked before revocation and was rejected by Elasticsearch afterward, but the timeout does **not** establish what Kibana did. No cleanup failure was reported.

The classifier originally recognized `unable to authenticate service account` but not `failed to authenticate service account`. The latter is the wording used in [Elasticsearch 9.1's service-account authentication exception](https://github.com/elastic/elasticsearch/blob/v9.1.0/x-pack/plugin/security/src/main/java/org/elasticsearch/xpack/security/authc/service/ServiceAccountService.java); [Kibana 9.1 includes the Elasticsearch error message in its node-version failure](https://github.com/elastic/kibana/blob/v9.1.0/src/core/packages/elasticsearch/server-internal/src/version_check/ensure_es_version.ts). The matcher now accepts either wording only in conjunction with Kibana's Elasticsearch node-version error. This is a plausible explanation, **not confirmation** of the unseen log. On the corrected rerun, the owner reported all four negative client checks passed; the test remains fail-closed. If it still cannot classify a denial, it now reports only fixed yes/no diagnostic flags; it never prints the log or credential values.

## Synthetic certificate swap and rollback (owner-reported pass)

The optional rotation drill repeats the base Elasticsearch security checks and then operates **only on the newly created, uniquely labeled test container**. It verifies its label and cluster identity, creates a second synthetic self-signed certificate, and checks:

1. The original certificate is accepted by the old and overlapping trust bundles and rejected by the new-only bundle.
2. After stopping and restarting that disposable node with the replacement certificate, new and overlapping trust work, old-only trust fails, the synthetic document survives, and the Search UI backend transport still searches using a scoped test key.
3. After another stop/restart restoring the original certificate, old and overlapping trust work, new-only trust fails, and the synthetic backend search works again.

It deliberately restarts the single node and therefore **does not demonstrate zero downtime**. These are synthetic self-signed leaf certificates used as trust anchors, not a production PKI or a proof of CA-issued chain rotation. It does not test Elasticsearch inter-node TLS, Kubernetes mounted-secret reload, Kibana/Logstash rollover, expiry, public ingress, AWS or real data. The script removes only resources it creates; no existing resource or secret is selected. Private test keys remain in the temporary test directory and disposable containers and must not be shared. Cleanup is best-effort; inspect only printed unique test names if a cleanup failure is reported. Downloaded images can remain cached.

The owner reported a passing Docker run: old/new/overlap trust behaved as expected across the synthetic certificate replacement and rollback, and backend search and the synthetic document remained available after each restart. The sandbox ran mocked offline tests only. For an owner-run test, after pulling the reviewed commit and starting Docker Desktop:

```bash
python -m unittest discover -s data-loader -p 'test_security_docker_harness.py' -v
python data-loader/integration-security-docker.py --rotation
```

Send the PASS lines and final result or only the sanitized failure line. Never send Docker logs, environment values or certificate/private-key files. The completed local drill would be useful evidence, but would not by itself close Phase 1.

## Real backend over TLS with unavailable event broker (owner-reported pass)

The optional `--backend` drill repeats the base Elasticsearch test, then builds a **local temporary image** using the tracked, unmodified backend `Dockerfile.prod`, package files and tracked backend source. The build context is a temporary curated copy: it excludes untracked files, `.env`, `node_modules`, real credentials and local secret folders. If tracked backend build inputs differ from the checked-out commit, the drill refuses to run; review the changes instead of discarding them. Docker may download base images and npm packages and retain build cache. The script does not push the image.

It starts three uniquely named disposable backend containers, one at a time, using only synthetic files copied into each container after the build. On the first container, the broker is deliberately pointed at a closed loopback port **inside that container**. The drill requires the backend to report its broker connection failure and still serve anonymous synthetic search and autocomplete through verified Elasticsearch TLS. It also exercises the four base-query search routes and rejects invalid and oversized input. The semantic, hybrid and rerank checks use an empty search term and **do not exercise inference models**. It then checks that containers using a previously revoked synthetic key or a different synthetic CA return sanitized search errors. Synthetic credentials and the main synthetic search term must not appear in backend logs; the script inspects those logs privately and does not print them.

The temporary containers and uniquely tagged test image are removed by ID/tag on a successful run; the image tag is checked for collision before building and its unique test label is rechecked before removal. Docker build cache or downloaded base images can remain. Only printed uniquely named test resources may be inspected if cleanup fails. This does not test a broker that fails after startup, event durability, real user data, a Kubernetes Secret mount, production ingress, real inference models, AWS or an actual deployment. It is not proof of a zero-loss or availability objective.

At commit `298d321`, the owner reported 21/21 offline harness tests passing and a successful Docker run: the baseline Elasticsearch checks passed; the real backend served anonymous synthetic search and autocomplete with the broker connection refused at startup; validation and four base-query routes passed; and revoked-key and wrong-CA cases returned sanitized errors. No cleanup failure was reported. The owner subsequently reported another passing run at `21d8d35` (confirmed by `git rev-parse --short HEAD`) with 25/25 harness tests and the same baseline, synthetic backend and negative checks. This includes the asynchronous-startup code; it tested broker connection refusal at startup, not a stalled handshake or a broker failure after startup. No cleanup failure was reported on that run. This is owner-reported local synthetic evidence, subject to the limitations above. To repeat it from the repository root after pulling the reviewed commit and starting Docker Desktop:

```bash
python -m unittest discover -s data-loader -p 'test_security_docker_harness.py' -v
python data-loader/integration-security-docker.py --backend
```

It may download images and packages and take several minutes. Send only PASS lines or the sanitized failure line, not Docker logs, environment values or generated files. No AWS resources or spending are authorized by this drill.

## Real catalog loader with Elasticsearch TLS (owner-reported pass)

The optional `--loader` extension starts the same disposable Elasticsearch baseline, then uses a separate test-only API key restricted to `synthetic-loader-*`. It checks that the key cannot write the unrelated synthetic movie index or administer users. Three uniquely named short-lived Python containers run the real catalog loader with a one-movie synthetic dataset and temporary test credentials: the first should create and populate its synthetic index over verified TLS; a second uses a revoked synthetic key; a third uses an unrelated synthetic CA. Both negative runs must show the expected rejection and create no index. The harness privately examines bounded logs for the expected errors and checks for synthetic credential disclosure; it does not print raw logs. It copies only the loader and its requirements from the working tree, after refusing tracked changes to those inputs. Containers have no host bind mounts and are removed by their recorded IDs. Images downloaded for the drill may remain in Docker's cache.

At commit `9ba5195`, the owner reported all 23 offline harness tests and the Docker drill passed. The loader created and populated its scoped synthetic index over verified TLS; the scoped key was denied an unrelated index write and security administration. Revoked-key and wrong-CA runs were rejected and created no index. Baseline Elasticsearch checks passed, and no cleanup failure was reported. This is owner-reported local synthetic evidence, not a deployment test. It downloads Python and Elasticsearch images and installs the pinned Python packages in the temporary containers. It does not modify AWS, existing indices, Kubernetes mounts, credentials or data, and is not evidence of deployed security or a production loader role.

To run from the repository root with Docker Desktop started and backend dependencies installed (`cd backend && npm ci && cd ..`, if necessary):

```bash
python -m unittest discover -s data-loader -p 'test_security_docker_harness.py' -v
python data-loader/integration-security-docker.py --loader
```

Share PASS lines or the sanitized failure line only, not logs or generated files. Do not bulk-prune Docker resources. If a cleanup failure is reported, inspect only the uniquely named test resources.

## Candidate authenticated Elasticsearch readiness probe (owner-reported local pass)

The repository contains a **candidate, not deployed** `scripts/elasticsearch-secure-readiness.sh`. It checks HTTPS cluster health on loopback with a CA and an API-key Authorization header from fixed files; the key is not a command-line argument. The Elasticsearch HTTP certificate must include IP SAN `127.0.0.1`. It requires verified TLS, a single well-formed header, successful HTTP, and a green/yellow response that did not time out; it fails silently otherwise. It is readiness only: it is not a liveness/startup policy and does not automatically restart, rotate or recover anything. It has not been wired into the legacy manifest.

The optional `--probe` extension creates a synthetic monitoring-only key and verifies it cannot read the synthetic movie index or administer security. It copies the candidate and synthetic files **only into the label-verified disposable Elasticsearch container**, then checks successful readiness, revoked-key denial and wrong-CA denial; the harness independently verifies the credential and TLS failures. A separate uniquely labeled test certificate generator is removed by ID. The parent disposes of the test Elasticsearch container. The API-key header, certificates and raw Docker output must not be shared.

The first owner Docker run at `5010b69` passed the baseline checks and all 24 mocked harness tests, but the probe failed its initial readiness check; no cleanup failure was reported. A likely Windows-specific cause was identified: the harness wrote synthetic Authorization headers in text mode, which can translate LF into CRLF, while the Linux probe deliberately rejects CR. The harness was changed to write LF bytes explicitly and include sanitized diagnostics. The owner then reported a passing Docker rerun at `cff8614`: all 25 harness tests and baseline checks passed; authenticated readiness succeeded, the synthetic role was denied index read and security administration, and revoked-key and wrong-CA probes failed silently. No cleanup failure was reported. This supports the fix but does not independently prove the original failure mechanism. The shell's offline tests pass on POSIX Python. It does not prove Kubernetes probe behavior, certificate expiry, rotation, liveness, real credentials, multi-node health, ingress, AWS or production identity scope. A `monitor` cluster privilege was sufficient as a proposed synthetic role; its minimum scope has not been established.

```bash
python -m unittest discover -s data-loader -p 'test_security_docker_harness.py' -v
python data-loader/integration-security-docker.py --probe
```

Run from the repository root with Docker Desktop running and backend dependencies installed. It may download an image. Share only PASS lines, the fixed-format `Probe diagnostic` line if present, or the sanitized failure line; inspect only specifically named disposable test resources if cleanup reports failure.

## Candidate Logstash movie and log outputs (owner-reported local pass)

The repository now contains separate opt-in TLS candidates under `elk/logstash/pipeline-secure/`. The optional `--pipelines` drill tests each candidate in a uniquely named disposable Logstash container against the parent's synthetic Elasticsearch 9.1 node. It uses separate synthetic API keys restricted to their respective test index, checks that unrelated index writes and security administration are denied, checks template installation and indexing, and confirms that the synthetic log's private-term field is not present in the indexed synthetic event. No raw Docker logs or credentials are printed. Credentials are synthetic and passed to temporary test containers only; the test does not use actual Kubernetes Secrets or data.

For isolation, the drill substitutes **file inputs** for the normal Beats log input, changes file paths and index names, and disables ILM/data streams in the test copies; it preserves the candidates' filters, verified-TLS output and template-management settings. It installs the checked-in template files into the disposable cluster, but their index patterns are unchanged and therefore do not match the synthetic index names: this tests template installation, **not** effective production mappings. Synthetic roles include cluster `monitor` and `manage_index_templates`; the latter is broad and is not an approved production privilege. Neither role minimization nor production behavior is established. This drill does not test wrong CA/hostname/revoked credentials for these candidates, actual Beats connectivity, deployed config, Kubernetes or AWS. The prior negative-client tests exercised a different test-only output.

The owner reported a successful Docker run: all five static/mocked tests and the baseline checks passed; both candidate outputs installed their templates and indexed synthetic data over verified TLS with index-scoped identities, and the log filter removed the synthetic private term. No cleanup failure was reported. The supplied output does not independently identify the checked-out commit. This is local synthetic evidence subject to the limitations above. The drill may download the pinned Logstash image and take several minutes. It refuses modified/untracked pipeline/template inputs. Run from the repository root with Docker Desktop and the backend npm dependencies installed:

```bash
python -m unittest discover -s data-loader -p 'test_logstash_secure_pipelines.py' -v
python data-loader/integration-security-docker.py --pipelines
```

Share only PASS lines or the sanitized failure line. Do not share container logs, generated files or credentials; inspect only the specific uniquely named test resources if cleanup reports failure. This is not approval to deploy or alter any real data.

## Concurrent synthetic Elasticsearch, frontend, backend, Kibana and Logstash

The optional `--stack` extension starts the regular disposable secured single-node ES baseline, then keeps **four temporary components running together**: locally built frontend and backend images, Kibana 9.1 and Logstash 9.1. The backend, Kibana and Logstash use verified TLS to Elasticsearch and separate synthetic identities. The frontend serves its built HTML and proxies an anonymous search to the backend over the disposable Docker network; the drill checks the returned synthetic movie and selected response headers. This is an HTTP routing test, not a browser interaction test. A candidate Logstash movie pipeline writes one synthetic movie; the backend must return that movie through anonymous search. Kibana must reach available status, deny anonymous administration and allow a synthetic operator. The synthetic reader and writer are checked for denied security administration and out-of-scope writes. Containers are uniquely named/labeled, ports are bound to loopback, no host bind mounts are used, the frontend and backend images are built from curated tracked-source contexts, and only recorded test resources are removed. Synthetic credentials are never included in the build context or printed. Downloaded base images and Docker build cache can remain.

This is **not a test of the Kubernetes overlay**: it uses Docker copies rather than mounted Kubernetes Secrets and a test-adapted movie file input/index with ILM disabled. The original template pattern does not match the synthetic index; it does not validate production mappings or minimum privileges. Template installation uses broad synthetic cluster permissions; Kibana's allowed operator uses the synthetic bootstrap administrator rather than a final scoped operator role. The test has no log pipeline/Beats input, ES readiness probe, Redis/RabbitMQ, real inference, public HTTPS, DNS/network-policy enforcement, multi-node transport, certificate rotation, actual AWS or real data. Separate earlier drills cover some, not all, of those cases. Before the frontend extension, the owner reported a passing Docker run: all four then-current mocked tests and the baseline passed; concurrent Logstash indexed the synthetic movie, anonymous backend search returned it, Kibana denied anonymous administration and permitted a synthetic operator, and the synthetic reader/writer were denied their tested out-of-scope operations. No cleanup failure was reported. The supplied output did not independently identify the checked-out commit. That earlier run did not test the frontend. This is owner-reported synthetic evidence, not Phase 1 completion.

An owner run of the frontend-extended drill stopped at the synthetic index lookup with an unexpected HTTP status before frontend verification. The status was not included in the original error, so the cause is not established. The drill now reports only the numeric HTTP status for this failure; it does not print Elasticsearch response bodies or retry unexpected statuses. A subsequent owner-reported rerun passed the extended synthetic drill: frontend HTML and anonymous proxy search returned the synthetic movie; concurrent backend, Logstash and Kibana checks and tested privilege denials also passed. No cleanup failure was reported for either run, but explicit cleanup completion, checkout hash and tool versions were not shown. The prior unexpected status and its cause remain unknown; a later pass does not explain it.

The five services run concurrently; their configured container memory limits total about 6.75 GiB, plus Docker/OS overhead. Ensure Docker Desktop has enough free memory and disk before starting; resource limits are not a guarantee of actual usage. The test may download images, build both application images and take several minutes. From the repository root:

```bash
python -m unittest discover -s data-loader -p 'test_security_stack_drill.py' -v
python data-loader/integration-security-docker.py --stack
```

Docker Desktop and previously installed backend npm dependencies are required. Send only PASS lines or the sanitized `SECURITY DRILL FAILED` line, not container logs, environment values or generated files. If cleanup fails, inspect only the printed uniquely named resources; do not bulk-prune Docker. No AWS action or spending is authorized by this drill.

## Backend shutdown extension — owner-reported local pass

The `--backend` drill now also sends SIGTERM (via Docker stop) to the successful, idle synthetic backend after search checks and requires a clean exit within the Docker stop window with no OOM kill. It builds from the current tracked production Dockerfile and its Dockerfile-specific context rules; it still uses only synthetic credentials and a deliberately unavailable broker. The sandbox ran mocked harness and shutdown tests, not Docker. A successful run would not test a blocked JavaScript event loop, in-flight search, active archive/S3 drain, Kubernetes termination or recovery; forced termination can still lose unarchived events.

After pulling the reviewed branch and starting Docker Desktop, run the existing combined `--backend` command shown above. Share only PASS lines or the sanitized failure line; if cleanup fails, inspect only the uniquely named disposable test resources. Do not expose synthetic or real credentials or Docker logs.

The owner subsequently reported a passing disposable Docker run after the request to pull `24f3d90`: authenticated HTTPS Elasticsearch, backend anonymous search/autocomplete with unavailable broker, request validation, revoked-key and wrong-CA tests, and the idle backend SIGTERM exit all passed. No cleanup failure was reported, although the output does not independently show a cleanup completion line, exact checkout hash or tool versions. This is a local idle shutdown check, not proof of graceful drain under load, an active S3 archive, Kubernetes termination, zero data loss or AWS readiness.
