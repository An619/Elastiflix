# Deck screenshots

Evidence images used in the interview decks. These are the source of truth; the
`.pptx` files built from them are generated output and are git-ignored.

## Why the images are here but the deck is not

The deck is rebuilt from these images by `build_deck.py` at the repository root:

```bash
python3 -m venv /tmp/pptxenv && /tmp/pptxenv/bin/pip install python-pptx pillow
/tmp/pptxenv/bin/python build_deck.py    # writes docs/decks/elastiflix-deck.pptx
```

Committing the binary would mean the deck and the images can drift apart with no
way to tell which is current. Committing the images keeps the evidence small,
reviewable and diffable.

## Caption discipline

Every caption states what the screenshot shows, in the state it was captured.
Three rules, learned the hard way:

1. **A failing run is not a success.** The CI screenshot on the pipeline slide is
   deliberately a red run: two gates failed, so `docker-push` was skipped. That
   proves the gate works. Substituting a green run would prove less.
2. **A green cluster is not a working application.** `eks-cluster-active-135.png`
   shows the cluster `Active`, not application health. The EKS verifier run on
   2026-12-14 is historical: it reports 42 passed, 0 failed, 3 skipped, and the
   cluster was destroyed after validation. Do not infer current health from the
   older console image.
3. **No personal data.** Two files offered for the deck were excluded: one showed
   a Google account's recovery phone number, another showed a Mailtrap sandbox
   host, username and password. Neither belongs in a deck that may be shared.

## File map

**Screenshots are only valid for the build that produced them.** The EKS verifier
run dated 2026-12-14 18:19:43 UTC is historical and reports 42 passed, 0 failed,
3 skipped. The cluster was destroyed after validation; this repository has no
current-build EKS screenshots. Treat every cluster capture as historical, even
when its content happens to match that verifier result. A new EKS build is required
before collecting current EKS evidence.

| File | Shows | Still current? |
|---|---|---|
| `arch-eks-target.png` | GitOps delivery diagram: build & secure → deliver → run on Kubernetes | Current — diagram, not a screenshot |
| `arch-minikube.png` | Same diagram, Minikube variant | Current — diagram |
| `eks-cluster-active-135.png` | EKS console, cluster `Active`, Kubernetes 1.35 | Historical infrastructure evidence only; not app health. The cluster was destroyed after validation |
| `eks-nodes-ec2.png` | Two `main-node-group` instances Running | Historical capture only; the 2026-12-14 verifier reported two Ready nodes. Re-capture after a future EKS rebuild |
| `eks-vpc.png` | `elastiflix-vpc` Available | Historical VPC state; re-capture after a future EKS rebuild if needed |
| `kubectl-get-nodes-wide.png` | Three nodes Ready, `v1.35.1-eks-…`, AL2023 | Historical capture; the 2026-12-14 verifier reported two Ready nodes. Do not present either as current |
| `irsa-serviceaccount-annotations.png` | ServiceAccount annotated with the ALB IRSA role ARN | Historical AWS-only evidence; it does not describe current infrastructure. Re-capture after a future EKS rebuild |
| `terraform-apply.png` | `Apply complete!` and outputs | Historical apply evidence only. The later 1-add/1-change Terraform plan has no confirmed apply result |
| `terraform-destroy-79.png` | `Destroy complete! Resources: 79 destroyed.` | Historical teardown evidence; the EKS cluster was destroyed after validation |
| `teardown-orphan-check-pass.png` | Post-destroy check: no orphan volumes or load balancers | Historical post-destroy verification; not a current AWS inventory |
| `elb-leftover-classic.png` | A classic ELB left behind by an ingress Service | Historical — the bug that was fixed. Keep |
| `argocd-six-healthy-synced.png` | Six Applications Healthy + Synced (2026-12-09) | Historical capture only; the repository defines seven Argo CD Applications, and this older image is not proof of the 2026-12-14 run or any current state |
| `argocd-e5-degraded.png` | Earlier EKS build: 3 Degraded, 1 Missing | Historical failure evidence; label it as an earlier build, never as current |
| `pvc-no-storageclass.png` | `kubectl describe pvc` → "no storage class is set" | Historical — the failure being fixed. Keep for before/after |
| `gha-gates-failed-push-skipped.png` | Gates fail, `docker-push` skipped — the gate working | Current — keep |
| `gha-main-all-green.png` | Run `49206616618`, commit `b802fe4`: seven job groups green, `docker-push` after the gates | Current — commit `b802fe4` |
| `dockerhub-frontend-sha-tags.png` | `an619/elastiflix-frontend`, 40-char SHA tags | Current — commit `b802fe4` |
| `dockerhub-backend-sha-tags.png` | `an619/elastiflix-backend`, 40-char SHA tags | Current — commit `b802fe4` |
| `gha-pr-checks-green.png` | PR #87: 9 successful checks, merge enabled | Current — required-check evidence |
| `gha-required-status-checks.png` | The six required status checks | Current |
| `gha-ruleset-main-protection.png` | "main-protection" ruleset | Current |
| `grafana-cluster-cpu.png` | Cluster CPU, requests/limits commitment, quota table | **Re-capture** — old cluster |
| `grafana-memory-by-namespace.png` | Memory by namespace | **Re-capture** — old cluster |
| `prometheus-targets.png` | Targets up via ServiceMonitor | **Re-capture** — old cluster |
| `mailpit-alerts-firing.png` | Two FIRING alerts shown in the local Mailpit sink | Historical local-path evidence only; it does not establish current EKS or real-mailbox delivery |
| `mailtrap-slo-alert-delivered.png` | SLO alert visible in the Mailtrap test inbox | Historical sandbox evidence; real-mailbox delivery is unverified |

## Historical EKS verification and evidence limits

The operator-run EKS verifier on 2026-12-14 at 18:19:43 UTC reported **42 passed,
0 failed, 3 skipped**. This result is historical: the EKS cluster was destroyed
after validation. It does not establish current AWS resources, application
availability, or health. The separate local Minikube verifier reported **43 passed,
0 failed, 2 skipped**; keep that local result distinct from the EKS run.

This checkout contains no screenshots independently tied to the 2026-12-14
verifier run. Do not use unverified candidate screenshots as proof of that EKS
result or as current-build evidence.

The EKS verifier skipped rerank and hybrid search because the free Elasticsearch
licence did not provide the required inference services, and skipped host
reachability because the ALB was internal. Separately, semantic relevance was not
measured: an HTTP 200 response does not establish result quality. The historical
deployment used a private ALB. For any future approved demo, keep access private and
use `kubectl port-forward` rather than making the ALB public.

Also absent from this checkout: current EKS application UI, Argo CD,
Prometheus target/rule, and Kibana captures. Mailpit confirms only the local alert
path; real-mailbox delivery remains unverified.

## The capture rule

Screenshots are valid for **one cluster, one build**. The 2026-12-14 EKS cluster
was destroyed after validation, so all captures from it are historical. A future
rebuild needs its own evidence; old images do not become current again.

- a Grafana dashboard from a destroyed cluster is not evidence about the new one
- the 2026-12-09 Healthy Argo CD view and the older Degraded/Missing view are
  separate historical captures; neither establishes the status of a later build
  or the current state
- `kubectl get nodes` from a build with a different node count is worse than
  having no screenshot, because it invites the comparison

Three categories, and they are not interchangeable:

| Category | Example | Use |
|---|---|---|
| **Current** | None: the EKS cluster was destroyed after validation | No current EKS state is verified in this checkout |
| **Historical** | The 2026-12-14 EKS verifier result (42/0/3), earlier PVC failure, Argo CD captures, and extra ELB | Quote only with date and context; do not imply current service health |
| **Stale** | The 2026-12-09 6/6 Healthy Argo CD screenshot | Not proof of the later verifier run or present-day status; recapture only after a rebuild |

A historical screenshot is not a problem. Using one as though it were current is.
The deck needs both — the failure and the fix — and every caption should say which
it is showing.

---

## Capture checklist for a future EKS rebuild

The 2026-12-14 EKS cluster was destroyed after validation; there is no live build
to capture from. Use this checklist only after an EKS rebuild is authorized. Capture
evidence from that new build, save raw verifier output and screenshots with a UTC
timestamp and cluster context, and keep it distinct from the historical 42/0/3 run.
Do not include credentials, personal account details, or secret values in images.

1. `./scripts/verify-deployment.sh` — save the full output and timestamp, and
   report the results actually observed. The 2026-12-14 EKS result remains
   historical: 42 passed, 0 failed, 3 skipped.
2. `kubectl get nodes -o wide` and `kubectl get pods -A -o wide` — capture the
   actual node and pod state; do not assume the old two-node result still applies.
3. `kubectl get pvc -A`, `kubectl get sc`, `kubectl get pv -o wide` — capture the
   current storage state; do not infer it from an earlier build.
4. Argo CD Applications — capture the actual application count and Sync/Health
   state. The repository defines seven Applications; the old screenshot showed six.
5. Prometheus Targets and the SLO recording rule — capture only if available in
   this build, and record the observed target and rule values.
6. If the app UI is useful, access it through a private `kubectl port-forward` and
   label the capture as a local tunnel. Do not make the ALB public.
7. Record the verifier skips and their reasons as observed in this run; do not
   assume the historical rerank, hybrid, or host-reachability skips still apply.
   Keep semantic relevance separate: HTTP 200 alone does not measure result quality.
8. If showing AWS console resources, crop account IDs, user names and any sensitive
   values. Keep the deployment private; do not add public DNS or a public listener
   for the sake of a screenshot.
