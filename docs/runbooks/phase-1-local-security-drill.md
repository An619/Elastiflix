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
