# Isolated security-lab overlay — draft, NOT deployment-ready

This is an **unwired, synthetic-only configuration candidate**, not a production configuration or an AWS plan. It is not referenced by the existing Argo applications. No cluster has been contacted. Do not apply it to an existing namespace, cluster, PVC, state, secret or data. Any Kubernetes/AWS execution requires a separately reviewed plan, cost estimate, explicit owner approval and protected cleanup list. This lab is **not a substitute for staging or production** and cannot by itself close any phase.

The overlay deliberately does not create its namespace, Secrets, ingress or a valid backend image. Elasticsearch uses an `emptyDir`: **all lab data is lost when its pod is replaced**. It is suitable only for synthetic fixtures and is incompatible with the user's production data-preservation objectives. It contains no Redis, RabbitMQ, frontend, Filebeat, snapshots, AWS resources, production traffic or externally accessible Service. Network policies are candidates only; actual EKS CNI enforcement, DNS selectors and operator access remain unverified. Kubernetes policies cannot prevent a privileged user from creating matching pod labels. Kibana and Logstash use TCP-only process probes, not true application readiness; backend `/healthz` is process-only; the candidate `/readyz` checks a bounded, authenticated ES search. The owner reported that the real-backend disposable Docker drill passed at commit `9771aaa` for valid and negative credentials/CA; readiness has not been verified in Kubernetes. ES uses the tested candidate authenticated readiness script and TCP startup/liveness; restart and failure behavior is not proven in Kubernetes. It is single-node and provides neither high availability nor verified multi-node transport TLS.

## Intended local wiring to review

- Dedicated **not-created** namespace `elastiflix-secure-lab`, ClusterIP ES/backend Services, and candidate default-deny/DNS/client-to-ES policies. There is deliberately no Kibana or application Ingress and no Beats ingress.
- ES 9.1: authentication and HTTP/transport TLS enabled; server certificate/key, bootstrap password, public CA and separately scoped readiness header mounted from distinct Secret references. Required names/keys are listed below. Certificate SANs must cover DNS `elasticsearch` and IP `127.0.0.1`; full certificate chain, ownership, expiry and trust must be reviewed. The readiness header is a **single LF-terminated line** `Authorization: ApiKey <encoded-key>` and is not a superuser credential. Never put actual values into Git, chat, process arguments, logs or ConfigMaps.
- Backend uses TLS and the fixed API key/CA paths implemented in the code. Its image is intentionally `invalid.invalid/...:review-required`: it must be replaced by the exact separately reviewed immutable image digest before any test; do not point it to the legacy image. No Redis/RabbitMQ configuration is provided, so no event delivery is tested.
- Kibana uses a separate service token and full ES certificate verification. Kibana's own HTTP listener is **not TLS-protected**, so it must not be exposed as a public or shared-network administrative endpoint; even private operator access requires a separately reviewed protected access design and test. Tokens are referenced via environment; a sufficiently privileged pod/container inspector can access them.
- Logstash uses the two unwired TLS pipeline candidates and separate key references, checked-in templates and one synthetic movie. `manage_template` requires broad cluster privileges; the final least-privilege/provisioning design is unresolved. Logstash's Beats listener is not TLS-protected; no client or ingress is permitted by these candidate policies. Real Filebeat/Beats, pipeline negative tests, input authenticity and logs privacy remain open.

## Secret contracts (names and keys only; no values)

All would be independently created **only inside the separately approved, isolated namespace**, with access and encryption protected. Do not reuse the two existing AWS secrets.

| Secret | Keys | Purpose |
|---|---|---|
| `security-lab-es-tls` | `http.crt`, `http.key`, `transport.crt`, `transport.key`, `transport-ca.crt` | ES server/transport material; private to ES |
| `security-lab-es-bootstrap` | `password` | Initial synthetic bootstrap password; establish rotation/removal procedure |
| `security-lab-es-ca` | `ca.crt` | Public HTTP CA trust for clients and readiness |
| `security-lab-es-readiness` | `authorization` | Synthetic scoped probe header, as described above |
| `security-lab-backend` | `api-key` | Synthetic encoded read-only backend API key |
| `security-lab-kibana` | `service-token` | Synthetic Kibana service account token |
| `security-lab-logstash-movies` | `api-key` | Synthetic movie writer `id:api_key` |
| `security-lab-logstash-logs` | `api-key` | Distinct synthetic log writer `id:api_key` |

**Bootstrap ordering is a major unresolved gate.** The probe Secret is optional so the ES process can start before its scoped synthetic key exists, but readiness stays false and the Service has no ready endpoint until a valid header appears. All other credential Secrets are required. A reviewed isolated test must describe how to reach the **pod** safely for initial synthetic authentication without exposing it, create scoped keys/tokens and secrets without leaking values, confirm projected-volume refresh, then verify readiness and clients. A pod port-forward, its RBAC, and certificate hostname behavior would need explicit testing; do not assume network policies govern that path. The bootstrap password behavior, account rotation and safe removal are unverified. There is no automatic provisioning here.

## Offline checks only

From repository root after installing pinned `scripts/requirements.txt`:

```sh
python scripts/generate-security-lab-configmaps.py --check
python -m unittest discover -s data-loader -p 'test_security_lab_overlay.py' -v
```

`configmaps.yaml` is generated from the checked-in secure pipelines, probe, templates, Logstash config and a tiny synthetic fixture. To refresh it after reviewing source changes, run `python scripts/generate-security-lab-configmaps.py`, then review the diff. The overlay has a standard `kustomization.yaml`; `kubectl kustomize kubernetes/security-lab` or a compatible `kustomize build` can render it **offline** when installed. The owner reported that `kubectl kustomize kubernetes/security-lab` rendered successfully after pulling `82f05b7`; the kubectl/Kustomize version was not recorded. Neither tool was available in the assistant sandbox. Rendering and static tests do not validate Kubernetes, secrets, policies or permission to deploy. Never run `kubectl apply` merely because it renders.

Before any staging proposal: obtain a live client inventory, validated secure ingress/operator access, active-role and certificate lifecycle plan, immutable image digests, Secret bootstrap/rotation plan, real readiness semantics, multi-node and data-recovery design, privacy and abuse controls, all positive/negative integration tests, a cost estimate and scoped cleanup review. Use the [cross-phase staging evidence plan](../../docs/runbooks/cross-phase-staging-evidence.md) and preserve the existing resources and two Ohio secrets.
