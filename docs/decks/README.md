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
   shows the cluster `Active`. It does not show the app tier serving traffic,
   because that was never verified on EKS.
3. **No personal data.** Two files offered for the deck were excluded: one showed
   a Google account's recovery phone number, another showed a Mailtrap sandbox
   host, username and password. Neither belongs in a deck that may be shared.

## File map

**Screenshots are only valid for the build that produced them.** A cluster screenshot
from 2026-12-09 does not describe the cluster from 2026-12-13, and neither describes
a fresh rebuild. Where a file's date matters it is stated in the row; anything not
marked is about to be superseded by the current build and should not be quoted as
present state.

| File | Shows | Still current? |
|---|---|---|
| `arch-eks-target.png` | GitOps delivery diagram: build & secure → deliver → run on Kubernetes | Current — diagram, not a screenshot |
| `arch-minikube.png` | Same diagram, Minikube variant | Current — diagram |
| `eks-cluster-active-135.png` | EKS console, cluster `Active`, Kubernetes 1.35 | Re-capture — new build |
| `eks-nodes-ec2.png` | Two `main-node-group` instances Running | Re-capture — new build |
| `eks-vpc.png` | `elastiflix-vpc` Available | Re-capture — new build |
| `kubectl-get-nodes-wide.png` | Three nodes Ready, `v1.35.1-eks-…`, AL2023 | **Re-capture** — older build, node count likely differs |
| `irsa-serviceaccount-annotations.png` | ServiceAccount annotated with the ALB IRSA role ARN | **Re-capture** — AWS-only, dies at teardown |
| `terraform-apply.png` | `Apply complete!` and outputs | **Re-capture** — resource count may differ |
| `terraform-destroy-79.png` | `Destroy complete! Resources: 79 destroyed.` | Superseded at teardown |
| `teardown-orphan-check-pass.png` | Post-destroy check: no orphan volumes or load balancers | Superseded at teardown |
| `elb-leftover-classic.png` | A classic ELB left behind by an ingress Service | Historical — the bug that was fixed. Keep |
| `argocd-six-healthy-synced.png` | Six Applications Healthy + Synced (2026-12-09) | **STALE — do not use.** 2026-12-09, before the rebuild that left 3 Degraded |
| `argocd-e5-degraded.png` | After the 1.35 rebuild: 3 Degraded, 1 Missing | Historical — the failure being fixed. Keep for before/after |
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
| `mailpit-alerts-firing.png` | Two FIRING alerts in the in-cluster Mailpit sink | **Re-capture** to make the claim on this build |
| `mailtrap-slo-alert-delivered.png` | SLO alert delivered to an external mail provider | **Re-capture** to make the claim on this build |

## Missing, and honestly so

There is no screenshot of the Elastiflix application running on AWS EKS, because
the application tier never came up there: stateful pods stayed `Pending` for want
of a default StorageClass. The fix is merged; the build has not been re-run. See
the "Deployment status" section of the root README.

Also absent: the app UI in a browser, the Docker Hub image list, and a Kibana
log view.

## The capture rule

Screenshots are valid for **one cluster, one build**. When the cluster is rebuilt
every cluster-scoped image is superseded, including the ones that look timeless:

- a Grafana dashboard from a destroyed cluster is not evidence about the new one
- an Argo CD view from 2026-12-09 is not evidence about a build that ran later —
  and in this repository it actively contradicts the status table, which records
  that same rebuild as 3 Degraded + 1 Missing
- `kubectl get nodes` from a build with a different node count is worse than
  having no screenshot, because it invites the comparison

Three categories, and they are not interchangeable:

| Category | Example | Use |
|---|---|---|
| **Current** | the `main` pipeline run at `b802fe4` | Quote as present state |
| **Historical** | the PVC failure, the 3 Degraded Argo CD view, the leftover ELB | Quote as "what went wrong", never as "what is true now" |
| **Stale** | the 6/6 Healthy Argo CD view | Do not use. Superseded and contradicted |

A historical screenshot is not a problem. Using one as though it were current is.
The deck needs both — the failure and the fix — and every caption should say which
it is showing.

---

## Re-capture list for the next build

Take these on the day, in this order, and do not reuse the older versions:

1. `kubectl get nodes -o wide` — expect 3, not the 2 in `eks-nodes-ec2.png`
2. `kubectl get pods -A -o wide`, plus the phase count
3. `kubectl get svc -A` — every `EXTERNAL-IP` except the ALB must be `<none>`
4. `kubectl get ingress -A` — expect `app-ingress-public` with an ADDRESS
5. `kubectl get deploy,statefulset,rollout -n elastiflix`
6. `kubectl get pvc -A`, `kubectl get sc`, `kubectl get pv -o wide` — the three
   that prove the StorageClass fix
7. Argo CD, six Healthy — this replaces `argocd-six-healthy-synced.png` outright
8. Grafana cluster dashboard, one panel with a real series
9. Kibana Discover over `filebeat-*`, non-zero hits
10. The application UI through the internal tunnel, with a caption saying so
11. IRSA annotated ServiceAccount, the ALB, and the EBS volume — AWS-only, gone
    after teardown
12. `terraform destroy` output and the post-destroy orphan check

Items 11 and 12 are the ones that cannot be recovered without paying again.
