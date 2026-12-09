# Elastiflix — Interview Demo Runbook (10–12 minutes)

Every command and claim below was checked against the repository and a running
Minikube cluster on 2026-12-08. Practice it once end-to-end before the interview:
the timings hold only if the tab you need is already open and the verifier already
said `Deployment is WORKING`.

**Read §0 first.** Six claims in the previous version of this document were wrong,
including one instruction to click a button that returns `500`.

## 0. Prep — Minikube path (before the interview, 10 min)

This is the primary path. The Compose stack is in **§0b**, and it is a fallback,
not an alternative: the canary, Argo CD, the SLO rule and the alert delivery all
exist only in the cluster.

**Terminal A** (Git Bash) and **Terminal B** (PowerShell, Administrator).

```bash
# A
minikube status

# B - only if anything holds port 80; otherwise skip straight to the tunnel
netstat -ano | findstr "LISTENING" | findstr ":80 "

# B
minikube tunnel

# A - an address is not a working ingress; only a request proves it
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: elastiflix.local" http://127.0.0.1/

# A
./scripts/verify-deployment.sh
```

Expect `200` then `Result: 43 passed, 0 failed, 2 skipped` and
`Deployment is WORKING`. **If the verifier does not say that, fix that first** —
`INTERVIEW-REMINDERS.md` has the step-by-step for every failure mode.

Tabs to have open:

| Tab | URL | Notes |
|---|---|---|
| Elastiflix app | http://elastiflix.local | plain, no port, after the tunnel |
| Grafana | http://grafana.local | `admin` / see below |
| Kibana | http://kibana.local | |
| Argo CD | http://argocd.local | `admin` / see below |
| GitHub Actions | https://github.com/An619/Elastiflix/actions | |
| SonarCloud | https://sonarcloud.io/dashboard?id=An619_Elastiflix | |

```bash
# Grafana
kubectl -n monitoring get secret monitoring-grafana -o jsonpath='{.data.admin-password}' | base64 -d; echo
# Argo CD
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
```

### 0b. Compose fallback (only if the cluster will not come up)

Same application, no cluster: no canary, no Argo CD, no SLO rule, no alerts. If
you switch, say so out loud and move §5 to a manifest walk-through instead of a
live one.

```bash
./start.sh          # first run pulls images, ~3-5 min
curl -s localhost:17700/healthz                 # -> OK
curl -s localhost:9200/_cluster/health?pretty   # -> "status": "green" (both paths set 0 replicas)
```

| Tab | URL | Notes |
|---|---|---|
| Elastiflix app | http://localhost:3000 | |
| Kibana | http://localhost:5601 | no login (demo mode) |
| RabbitMQ management | http://localhost:15672 | `user` / `elastiflix-rabbit-pass` |

Health should read **`green`** on both paths: the index templates request zero
replicas, so a single node has nothing to leave unassigned. `yellow` would mean an
index asking for a replica that cannot be placed — worth knowing, not expecting.

---

## 1. The app (2 min) — "what the product does"

1. Open the app → search **"heat"** → show instant results, facets (genres, year, rating), pagination.
2. Point at the network tab: requests go to `/api/search` — the browser never talks to Elasticsearch directly.
3. Type **"interstellar"** in the search box → show **autocomplete** (`/api/autocomplete`).
4. Search mode: `lexical` and `semantic` work. **Do not click `rerank` or `hybrid` live** — they need an Elasticsearch inference endpoint that is not deployed here, and they return `500`. Say it before it happens:

   > *"Rerank and hybrid need an inference endpoint — an ELSER or E5 model deployed into the cluster. I have the queries and the index templates in the repo, but I deliberately did not deploy a model for a demo cluster. My verifier reports those two routes as SKIP, not pass, so the gap is stated rather than hidden."*

   The one-sentence version of all four: *"Lexical is BM25 keyword matching; semantic embeds the query and retrieves nearest vectors; hybrid fuses both; rerank rescores the top hits."*

**Say:** "The UI is Elastic's react-search-ui — facets, sort, and paging are query-state, so every interaction is just a new search-ui state object."

## 2. The data path (1 min) — "how the catalog gets there"

- `data-loader/index-data.py` bulk-indexes `movies.json.gz` into `elastiflix-movies`.
- It stringifies `id` for the keyword mapping and **derives `user_score` from TMDB `vote_average`** (the UI facet was empty upstream until I fixed that).
- Index templates (`data-loader/config/*.json`, Logstash templates) mean mappings are never dynamically guessed.

## 3. Observability (2 min) — "how I would run this in production"

1. Grafana → **Elastiflix SLO** dashboard. Elasticsearch is **`green`**: one node, and the index templates request zero replicas.

   ```
   kubectl -n elastic-stack exec -it statefulset/elasticsearch -- \
     curl -s localhost:9200/_cluster/health?pretty
   ```

2. Generate traffic **through the host** — `generate-traffic.sh` defaults to `localhost:17700`, which is the Compose port, not the cluster. Forward the Service in a third terminal and override `API`:

   ```bash
   # Terminal C, left running
   kubectl -n elastiflix port-forward svc/backend 17700:17700

   # Terminal A
   API=http://localhost:17700/api/search ./generate-traffic.sh
   ```

   Then refresh Grafana: `elastiflix_http_responses_total` starts moving and `elastiflix:requests:rate5m` leaves zero. **Do this before §3 step 1** — an SLO panel reading `0` when you open it is the most avoidable bad moment in the demo, and the five-minute rate needs a couple of minutes of traffic behind it.
3. RabbitMQ tab → **queues** → `search_events` has depth/acks — "every successful search publishes an event; 24h TTL, 10k cap, drop-head."
4. Show `GET /metrics` → "hand-rolled Prometheus exposition — no dependency; in K8s the monitoring stack scrapes this."

**Say:** "In the cluster this is kube-prometheus-stack + Grafana for metrics and the same Filebeat/Logstash/Kibana pipeline for logs."

## 4. The delivery pipeline (2–3 min) — "what happens when I merge"

Open **GitHub Actions** and walk left → right:

1. `code-tests` — vitest (frontend), `node --test` (backend, mocked Redis/RabbitMQ), `terraform validate`, kubeconform.
2. `secret-scanning` — Gitleaks.
3. `dependency-checks` — prod-only `npm audit --omit=dev --audit-level=high`, pip-audit.
4. `code-quality` — Hadolint on all four Dockerfiles.
5. `sonar-qube` — SonarCloud Quality Gate on **new code**. The thresholds are server-side, not in `sonar-project.properties`, so **do not quote a coverage percentage you cannot show** — open the most recent PR and read the gate result instead. PR #83 is the honest recent example: the gate **failed** on *B Security Rating on New Code* because an `echo` line in a shell script contained `http://`, and passed once it carried a written `NOSONAR` justification. That is a better story than a coverage number: the gate caught something real, and suppressing it required stating why.
6. `docker-checks` — Trivy (CRITICAL/HIGH fails) + Checkov (Terraform **and** Kubernetes hard gates; each Kubernetes suppression is an annotation with a written reason, enforced by `scripts/check-checkov-report.py`).
7. `docker-push` (main only) — builds both images, pushes `an619/elastiflix-*:<sha>` with SBOM + provenance, signs them with cosign (keyless) and verifies the signature. It has **no write access to the repository**: the digest it reports is what a reviewer promotes in a GitOps commit.

**Say:** "Every third-party action is pinned to a commit SHA — a compromised tag can't reach the pipeline."

## 5. GitOps & the cluster (2 min) — "how it actually gets to prod"

1. `kubernetes/application/frontend/deployment.yaml` → **Argo Rollouts canary**: 10% → 25% → 50% → 100%, gated by `frontend-canary-health` AnalysisRuns over request volume and 5xx ratio. "A failing canary aborts itself and traffic returns to the stable Service; manual abort is `kubectl argo rollouts abort frontend -n elastiflix`." Be honest that the split is the Rollouts basic canary (proportional ReplicaSets) and the analysis is service-level, not per-canary.
2. `kubernetes/argocd-*.yaml` — one Application per concern (namespaces, application, infra, elastic-stack, monitoring, monitoring-objects). Five sit in the `elastiflix` **AppProject** so a mistaken Application cannot deploy into `kube-system`; **one, `monitoring-stack`, sits in its own `monitoring-stack` AppProject** — it deploys Helm charts into a third-party namespace, so it should not hold the app project's permissions. They track `main` with automated prune + self-heal, and `namespaces` is deliberately non-pruning because cluster-scoped objects must not be deleted by a prune.

   **The interesting part, if asked:** these Application manifests sit **outside every Application's `path`**, so Argo CD never reconciles them. A spec in Git that nobody applied still reports `Synced | Healthy`, because Argo compares the cluster against the live object, not the file. `scripts/check-application-drift.sh` closes that: it compares each live spec against `kubernetes/argocd-*.yaml` and reports PASS, drift, or *"not present in the cluster — the manifest is inert"*. That last verdict is the one Argo cannot express.
3. Secrets: `kubernetes/infra/*-sealedsecret.yaml` — encrypted at rest in git; only the in-cluster sealed-secrets controller can open them. On EKS the backend secret comes from **AWS Secrets Manager via ESO + IRSA** — no static AWS keys anywhere.
4. Images run **non-root**, `drop: [ALL]`, `allowPrivilegeEscalation: false`.

## 6. Architecture walk-through (1–2 min)

Open `docs/adr/` first if asked *why* (GitOps over push, SHA-tagged images, frontend canary, fail-open infra) — then open `README.md` → the architecture SVG. Narrate: *"One repo, one flow — build left to right: Developer → GitHub Actions → Docker Hub → Argo CD → the cluster. Inside the cluster: Ingress → Frontend → Backend → Elasticsearch, with Redis caching and RabbitMQ events, and everything observed by the ELK/Prometheus stack."*

---

## Likely interview questions — crisp answers

**Why GitOps instead of `kubectl apply` from CI?**
Git is the only source of truth; the cluster pulls and self-heals. CI never needs cluster credentials — the attack surface of the pipeline drops to zero, and drift is impossible or auto-corrected. Rollback = revert a commit.

**Why tag images with the git SHA instead of `latest`?**
Immutability + provenance. `kubectl describe` tells you exactly which commit runs in prod; there's no ambiguity about what `latest` points to; rollbacks and audits are trivial.

**What happens if Redis or RabbitMQ is down?**
The backend degrades gracefully: cache reads/writes fail open (search still works, `cache_hit` just stops incrementing), and event publishing is wrapped in try/catch — the request never fails because observability infra is unhealthy.

**Why is the frontend a Rollout but the backend a plain Deployment?**
The frontend is the user-visible surface where canary analysis (errors/latency at 10% traffic, before promotion to 25/50/100%) has the highest payoff and rollback is cheapest. The backend is idempotent and stateless; its rollout strategy is a deliberate trade-off (Blue/Green or analysis templates would be the next step).

**How does SonarCloud block a PR?**
Quality Gate on new code, enforced as a required status — PRs can't merge red. The thresholds live in SonarCloud, not in the repo, so demonstrate it rather than quote it: open the last few PRs and read the gate. It failed on #83 for a security rating on a `http://` string in an `echo`, and passed after a written `NOSONAR` justification. **A gate that fails on something small is a gate you can trust with something large.**

**How are secrets handled end-to-end?**
Local: `.env` (gitignored). Compose/demo: inline demo values clearly marked as such. Kubernetes: Sealed Secrets (encrypted in git). AWS EKS: External Secrets Operator syncs Secrets Manager via IRSA — the cluster never stores a long-lived credential.

**Why does single-node Elasticsearch report `green` here, when it is often `yellow`?**
Yellow means replicas are unassigned — a single node cannot place a replica beside its primary. Both paths set `"number_of_replicas": 0` in the index templates (`elk/logstash/templates/` and `kubernetes/elastic-stack/logstash-cm-templates.yaml`), so no replicas are requested and nothing is left unassigned. **A single node is green when the index asks for zero replicas, and yellow when it asks for one.** The healthcheck accepts either; what matters is that the setting is explicit rather than inherited from a default.

**How would you roll back a bad deploy?**
Frontend: `kubectl argo rollouts undo rollout/frontend -n elastiflix` (or `abort`). Backend: `kubectl rollout undo deploy/backend -n elastiflix`. GitOps-wise: revert the commit that bumped the tag — Argo CD reconciles everything back automatically.

**Why is there still a `checkov.io/skip` list?**
Both Checkov frameworks are hard gates. The Kubernetes scan reports **0 unsuppressed findings**; 35 suppressions remain, each an annotation on the workload it applies to with a written reason (digest pinning needs registry access; Filebeat needs root and hostPath to read node logs; upstream images hard-code their non-root UIDs). `scripts/check-checkov-report.py` fails the build if a finding appears without one, or if a suppression has no reason. Nothing is silently ignored.

**How would this scale?**
ES: dedicated master/data nodes, shard count tuned to the index budget. Backend: HPA on CPU + RPS (metrics already exposed). Frontend is static behind nginx — trivially horizontal. Redis: add a replica + Sentinel. RabbitMQ: quorum queues at higher throughput.

**What would you improve next?**
OPA/Gatekeeper policies in-cluster, digest-pinned references in the manifests (the digest is already published and reported), cosign signature verification at admission, per-canary metric labels so the analysis attributes failures to a release, k6 load tests in CI, and an approved Alertmanager destination so alerts actually notify someone.

## Exit one-liner

*"This repo is how I build things: boring, reproducible, self-healing — and every claim in it is enforced by a gate I can show you failing."*
