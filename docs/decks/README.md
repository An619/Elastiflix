# Deck screenshots

Evidence images used in the interview decks. These are the source of truth; the
`.pptx` files built from them are generated output and are git-ignored.

## Why the images are here but the deck is not

The legacy `build_deck.py` previously generated `docs/decks/elastiflix-deck.pptx`.
Generation is now **disabled** until its screenshots, captions, speaker notes and
redactions have been reviewed and corrected. The PPTX is generated output and
is git-ignored. Do not remove the safety guard without completing that review.

## Evidence audit and sharing warning

For the separate PR #105 rebuild screenshots and their limitations, see the
[PR #105 evidence review](pr-105-evidence-review.md) and the
[selected edited evidence](pr-105-preserved-evidence.md).

**Do not rely on screenshot filenames.** A visual audit found that several files
contain a different capture from the one their name suggests. Some original AWS
screenshots contain account identifiers; redact those identifiers before sharing.
Do not commit or publish unreviewed redacted copies, private information, or
locally generated deck artifacts. The original images have not been altered.

**The disabled legacy `build_deck.py` has not been reconciled with this audit.** It uses
misnamed images with incorrect captions and may include unredacted source
captures. Do not distribute its generated deck until each slide, speaker note,
image and redaction has been reviewed and corrected.

| Source filename | Visually identified content | Evidence limitation |
|---|---|---|
| `eks-cluster-active-135.png` | EC2 Instances list with two running workers | Not an EKS Active / Kubernetes 1.35 cluster detail page |
| `eks-nodes-ec2.png` | AWS VPC list, including `elastiflix-vpc` | Not an EC2 instance list; redact account identifier |
| `eks-vpc.png` | Terminal output including two Ready nodes | Not a VPC screenshot; redact account identifiers before sharing |
| `kubectl-get-nodes-wide.png` | Terminal output with ALB and External Secrets role ARNs | Not a node list; redact account identifiers before sharing |
| `irsa-serviceaccount-annotations.png` | AWS load balancer list with a Classic ELB | Not ServiceAccount annotations; redact account identifier |
| `terraform-apply.png` | Terraform apply in progress | No completed `79 created` summary visible |
| `terraform-destroy-79.png` | Post-destroy AWS queries and resource listing | Not the destroy completion summary; redact account identifiers |
| `teardown-orphan-check-pass.png` | An update apply summary and outputs | Not a post-destroy orphan check |
| `elb-leftover-classic.png` | PVC FailedBinding events, including x162 over 44 minutes | Historical failure, not a load balancer list |
| `argocd-e5-degraded.png` | Terraform destroy output reporting 79 destroyed | Not an Argo CD screenshot; count is limited to the reported Terraform run |
| `pvc-no-storageclass.png` | Grafana resource dashboard | Not PVC events; EKS attribution is not independently established |
| `grafana-cluster-cpu.png` | Grafana memory usage and requests by namespace | Historical dashboard; EKS attribution is not independently established |
| `grafana-memory-by-namespace.png` | Prometheus Targets page | Not a Grafana memory dashboard; EKS attribution is not independently established |
| `prometheus-targets.png` | Argo CD list with 3 Degraded, 1 Missing and 2 Healthy | Historical failure state; not a Prometheus capture |
| `argocd-six-healthy-synced.png` | Six applications Healthy and Synced | Older snapshot, not evidence of a later run or current status |

The remaining source images must also be checked visually before reuse. Do not
infer that a screenshot establishes current infrastructure health, account-wide
cleanup, application correctness or search relevance.

## Missing evidence and reported verification

The requested completed apply screenshot showing **79 created** and EKS cluster
detail screenshot showing **Active / Kubernetes 1.35** remain evidence needed.
The incomplete apply and EC2 captures are not substitutes. A successful apply
would document one run, not reproducibility. The 79-resource destroy summary is
not proof that every account-level artifact was removed.

The session reported EKS verification dated **14 Dec 2026** as 42 passed,
0 failed and 3 skipped; a separate Minikube run reported 43 passed, 0 failed and
2 skipped. These are reported results, not a current cluster inventory, and the
verifier transcript is not included here. The EKS environment was reported
destroyed after validation. HTTP 200 is not proof of search relevance.

## Before the next build or evidence refresh

Capture the completed apply summary, EKS cluster details, node and pod status,
PVCs and StorageClass, application behavior, controller health, and teardown
results for that specific run. Redact account identifiers. Re-check AWS for
retained resources separately, and test ALB routing, alert delivery, search
relevance and an actual backup restore before claiming them as verified.

## Verifier transcript search

The checkout does not contain an identifiable original transcript for either
of the two reported results. `INTERVIEW-REMINDERS.md` and `DEMO.md` describe
43/0/2 as an expected local result; they are not saved execution transcripts.
`docs/runbooks/eks-day.md` attributes 42/0/3 to a Minikube baseline, whereas
the session report attributes it to EKS. These references are not enough to
resolve the conflict. Preserve the distinction and obtain the original logs
(including cluster context, command, timestamp, individual checks and skips)
before treating either attribution as independently verified.
