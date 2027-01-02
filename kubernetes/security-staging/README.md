# Isolated secure staging candidate — synthetic only, not deployment-ready

This **unwired generated candidate** connects the existing synthetic secure-lab ES, backend, Kibana and Logstash settings to a frontend and a persistent single-node Elasticsearch claim. It is not referenced by Argo CD, creates no namespace or Secrets, and must not be applied to an existing cluster, namespace, claim or data. Backend and frontend images are deliberately invalid until their exact tested immutable digests are selected and reviewed. No Kubernetes or AWS validation or deployment has taken place. It is not a production overlay, a backup, a zero-downtime design or permission to spend.

The intended dedicated namespace is `elastiflix-secure-staging`, which is not created here. The single ES StatefulSet enables authentication and HTTP/transport TLS; backend uses HTTPS with an API-key mount, Kibana uses a separate service token and CA, and the two Logstash outputs use separate API keys and trusted CA. The frontend's existing Nginx image configuration proxies `/api` to the same-namespace backend; only a synthetic movie is ingested. No Redis, RabbitMQ, event archive, public ingress, Kibana Service, Filebeat or backup exists in this candidate. Suspended event-consumer and event-replay Job scaffolds are present but cannot run or access a broker or S3. Container startup order, synthetic credential bootstrap, CA/SANs, key rotation, plugin permissions, probes, log privacy and actual connectivity have not been validated in Kubernetes. The backend `/readyz` has passed a disposable Docker drill but not a Kubernetes readiness test.

The 2 GiB `data` claim is deliberately retained on StatefulSet deletion or scale-down, but this does **not** protect a PVC explicitly deleted by a user or controller, a volume with a `Delete` reclaim policy, snapshots, keys, state or data. This is synthetic-only storage and creates real EBS charges if ever deployed. No storage class, encryption, snapshot policy or backup repository is provisioned. Never substitute an existing PVC or production dataset. Any later test requires a reviewed isolated storage class, restore/cleanup plan, cost estimate and explicit approval.

All Services are internal, and there is no public ingress. Candidate default-deny policies permit a same-namespace `app=staging-smoke` pod to reach the frontend, frontend to backend, and backend/Kibana/Logstash to ES, plus DNS. No smoke pod is created. Labels alone are not authentication; any principal allowed to create or relabel pods can impersonate them. CNI enforcement, DNS labels, node probes, proxy behavior, encrypted frontend/backend traffic, and administrative access still require tests and review. The transport service is headless and its port remains denied; single-node mode is not multi-node transport validation. Kibana's listener and Logstash's Beats listener are not TLS-protected, and are not exposed to other workloads by this candidate. Public HTTPS, Filebeat-to-Logstash TLS, broader client inventory, rate limiting, autoscaling, durable events and alerting are explicitly unfinished.

## Generated sources and checks

Generated from `kubernetes/security-lab/{workloads,configmaps,network-policy}.yaml` and the existing frontend Rollout template; `scripts/generate-security-staging.py` performs deterministic transformations, uses different namespace and Secret names, converts the synthetic ES deployment into a retained StatefulSet, and deliberately invalidates both application images. Do not edit generated YAML by hand. After reviewing source changes and installing `scripts/requirements.txt`:

```sh
python scripts/generate-security-lab-configmaps.py --check
python scripts/generate-security-staging.py --check
python -m unittest discover -s data-loader -p 'test_security_staging_candidate.py' -v
```

The 32 current core staging and autoscaling resources passed strict, bundled Kubernetes 1.36 schema validation locally; this is not API-server or controller validation. The owner reported that offline `kubectl kustomize kubernetes/security-staging` rendered successfully at commits `822a176` and `74d3d11` (the latter includes disabled event-worker scaffolds); the kubectl/Kustomize version was not reported. Rendering and static tests cannot prove Kubernetes API compatibility, networking, identity scope, data recovery or deployment safety. Before requesting AWS approval, reconcile the full workload inventory, reviewed image digests and SBOM/signatures, namespace/RBAC/Secrets/certificate bootstrap, expected DNS SANs, ingress and access, storage encryption/recovery, privacy, security tests, costs, exact targets and non-destructive cleanup. Never `kubectl apply` based on this candidate alone.

### Referenced Secret contracts (names and keys only)

These names are confined to the isolated staging namespace; no Secrets or values are created by the candidate. They must be provisioned through a separately reviewed process, not copied from the user's existing Ohio secrets.

| Secret | Required keys |
|---|---|
| `secure-staging-es-tls` | `http.crt`, `http.key`, `transport.crt`, `transport.key`, `transport-ca.crt` |
| `secure-staging-es-bootstrap` | `password` |
| `secure-staging-es-ca` | `ca.crt` |
| `secure-staging-es-readiness` | `authorization` (optional projection for bootstrap; missing key leaves ES unready) |
| `secure-staging-backend` | `api-key` |
| `secure-staging-kibana` | `service-token` |
| `secure-staging-logstash-movies` | `api-key` |
| `secure-staging-logstash-logs` | `api-key` |

ES readiness and the secure clients create a bootstrap ordering problem; authenticated scoped identities must be created without exposing the bootstrap credential. Certificate ownership, SANs, trust, bootstrap/rotation and projected-volume behavior remain open gates. Never put real values in Git, chat, image builds or process arguments.

### Dormant event-worker scaffolding

The generated `event-consumer` and `event-replay` Jobs are suspended, each with an invalid image, an explicitly false enable flag, one completion, one parallel slot, `restartPolicy: Never` and `backoffLimit: 0`. They have separate unannotated ServiceAccounts, disabled default Kubernetes token automount, read-only projected Secret mounts, non-root security contexts and direct Node entrypoints. They do not create any Secrets, queue, broker, ES event index, IAM roles, workload identity, S3 bucket, KMS key, alert, or AWS routes. Only a candidate consumer-to-ES network path is described; AMQPS, S3 and STS traffic remain default-denied. An ES ServiceAccount or token does not imply AWS identity. IRSA token projection with this pod configuration and CNI/DNS enforcement have not been verified.

| Secret | Keys | Used by |
|---|---|---|
| `secure-staging-event-consumer` | `es-api-key`, `rabbitmq-password` | consumer |
| `secure-staging-event-replay` | `rabbitmq-password` | replay |
| `secure-staging-rabbitmq-ca` | `ca.crt` | both |

The consumer now fails its preflight if Elasticsearch metadata lacks the expected strict five-field mapping or reports an alias. This is a local point-in-time check, not a guarantee that the index remains unchanged or that all aliases are visible. The consumer identity needs reviewed index-metadata access, and the exact API response and privileges have not been verified in Kubernetes or AWS.

Before considering use, supply separately reviewed immutable images, exact synthetic environment values and scoped identities; design a TLS-enabled broker, pre-created stable ES index and least-privilege role, AWS/KMS/S3/STS networking and replay-generation retention. Verify certificate SANs, projected files, read-only filesystem compatibility, actual pod startup, loss/replay and alert delivery. These settings are intended to stop automatic retries after a failed Pod so a poison record does not continuously restart the process. They are not a distributed lock or exactly-once guarantee: controller races, node loss, deletion or separate Jobs can produce overlapping workers, and Kubernetes behavior is untested. Failed Jobs require a reviewed operator-led replacement and alerting; a Job is not a service supervisor. Do not unsuspend either scaffold. Never apply this change over existing Deployments: different Kubernetes kinds can coexist under the same name and leave the old worker running. No security, 30-day retention, single-writer, AWS readiness or operational claims follow from this YAML. Static tests are not deployment evidence.

A restricted offline test models the current pod-label NetworkPolicy subset and checks intended same-namespace flows and DNS egress, including default deny. It fails on unmodeled selector/peer/port constructs rather than treating them as safe. This is not a Kubernetes network simulator: Service DNAT, host/node traffic, CNI enforcement, actual namespace labels and live connectivity remain unverified.
