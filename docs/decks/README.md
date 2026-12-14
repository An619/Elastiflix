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

| File | Shows |
|---|---|
| `arch-eks-target.png` | GitOps delivery diagram: build & secure → deliver → run on Kubernetes |
| `arch-minikube.png` | Same diagram, Minikube variant |
| `eks-cluster-active-135.png` | EKS console, cluster `Active`, Kubernetes 1.35 |
| `eks-nodes-ec2.png` | Two `main-node-group` instances Running |
| `eks-vpc.png` | `elastiflix-vpc` Available |
| `kubectl-get-nodes-wide.png` | Three nodes Ready, `v1.35.1-eks-…`, AL2023 |
| `irsa-serviceaccount-annotations.png` | ServiceAccount annotated with the ALB IRSA role ARN |
| `terraform-apply.png` | `Apply complete!` and outputs |
| `terraform-destroy-79.png` | `Destroy complete! Resources: 79 destroyed.` |
| `teardown-orphan-check-pass.png` | Post-destroy check: no orphan volumes or load balancers |
| `elb-leftover-classic.png` | A classic ELB left behind by an ingress Service |
| `argocd-six-healthy-synced.png` | Six Applications Healthy + Synced (2026-12-09) |
| `argocd-e5-degraded.png` | After the 1.35 rebuild: 3 Degraded, 1 Missing |
| `pvc-no-storageclass.png` | `kubectl describe pvc` → "no storage class is set" |
| `gha-gates-failed-push-skipped.png` | Gates fail, `docker-push` skipped — the gate working |
| `gha-pr-checks-green.png` | PR #87: 9 successful checks, merge enabled |
| `gha-required-status-checks.png` | The six required status checks |
| `gha-ruleset-main-protection.png` | "main-protection" ruleset |
| `grafana-cluster-cpu.png` | Cluster CPU, requests/limits commitment, quota table |
| `grafana-memory-by-namespace.png` | Memory by namespace |
| `prometheus-targets.png` | Targets up via ServiceMonitor |
| `mailpit-alerts-firing.png` | Two FIRING alerts in the in-cluster Mailpit sink |
| `mailtrap-slo-alert-delivered.png` | SLO alert delivered to an external mail provider |

## Missing, and honestly so

There is no screenshot of the Elastiflix application running on AWS EKS, because
the application tier never came up there: stateful pods stayed `Pending` for want
of a default StorageClass. The fix is merged; the build has not been re-run. See
the "Deployment status" section of the root README.

Also absent: the app UI in a browser, the Docker Hub image list, and a Kibana
log view.
