# EKS evidence capture — screenshot checklist

**Purpose:** the screenshots that prove the EKS build to someone who was not there.
Capture as you go. Three of these cannot be recreated after teardown without
rebuilding the cluster for another ~$2.50 and 30 minutes.

Tick the box when the file is saved. Write the actual number you saw next to it —
a screenshot with no number in your notes is a claim, not evidence.

Save everything to one folder so the deck can be built from it:

```bash
mkdir -p ~/Desktop/elastiflix-eks-evidence
```

Legend: **[AWS]** = AWS Console, cannot be recreated after teardown ·
**[CLI]** = terminal output, paste into the deck as text, not an image.

---

## Phase A — Terraform apply

### ☐ A1 — apply result **[CLI]**

```
Apply complete! Resources: 79 added, 0 changed, 0 destroyed.
```

Plus all seven outputs. **This is the Infrastructure-as-Code proof.** Everything
else is Kubernetes; without this, the deck is a Kubernetes demo.

Record: resources added = ______

### ☐ A2 — AWS Console, EKS cluster **[AWS]**

Console → **EKS** → `elastiflix-eks`

Capture: status **Active**, Kubernetes version **1.35**, Networking tab showing
the VPC.

Record: version = ______

### ☐ A3 — AWS Console, EC2 instances **[AWS]**

Console → **EC2** → **Instances**

Two instances, **`t3.large`**, **Running**.

Record: instance types = ______

### ☐ A4 — AWS Console, VPC resource map **[AWS]**

Console → **VPC** → select the VPC → **Resource map** tab

The rendered network diagram. One of the strongest architecture slides in the
deck, and it is free.

---

## Phase B — the cluster answers

### ☐ B1 — nodes **[CLI]**

```bash
kubectl get nodes -o wide
```

Must show a real AWS instance type (`t3.large`) and `v1.35.x`. This is the
"not Minikube" proof.

Record: node count = ______  kubelet = ______

### ☐ B2 — capacity **[CLI]**

```bash
kubectl get nodes -o custom-columns=\
NAME:.metadata.name,CPU:.status.allocatable.cpu,MEM:.status.allocatable.memory
```

Expect roughly `1930m` and `7.2Gi` per node. If memory shows `3.4Gi`, the
instance type change did not take effect.

Record: MEM per node = ______

---

## Phase C — after the bootstrap script finishes

### ☐ C1 — six Applications Synced **[CLI]**

```bash
kubectl -n argocd get applications -o wide
```

Expect exactly six: `elastiflix`, `elastic-stack`, `infra-databases`,
`monitoring`, `monitoring-objects`, `namespaces`.

Take this **at the end**, once everything reports `Synced` / `Healthy` — not
mid-bootstrap.

Record: Synced count = ______ / 6

### ☐ C2 — pods running **[CLI]**

```bash
kubectl get pods -A
```

A full screen of `Running`. Include `kube-system` on purpose: it shows the VPC
CNI, CoreDNS and the ALB controller.

Record: total pods = ______

### ☐ C3 — IRSA is real **[AWS] + [CLI]** — **cannot be captured after teardown**

```bash
kubectl -n kube-system get sa aws-load-balancer-controller -o yaml | grep role-arn
kubectl -n external-secrets get sa external-secrets -o yaml | grep role-arn
```

Then Console → **IAM** → **Roles**, showing both roles exist.

**The single strongest "EKS not Minikube" proof in the deck.** Minikube has no
IAM at all. You need both halves: the annotation on the ServiceAccount, and the
role in the console.

Record: ALB role ARN = ______
Record: ESO role ARN = ______

### ☐ C4 — the ALB is real **[AWS] + [CLI]** — **cannot be captured after teardown**

```bash
kubectl -n elastiflix get ingress -o jsonpath='{.items[0].status.loadBalancer.ingress[0].hostname}'
```

Then Console → **EC2** → **Load Balancers**.

Record: ALB DNS name = ______

### ☐ C5 — the EBS volume is real **[AWS] + [CLI]** — **cannot be captured after teardown**

```bash
kubectl -n elastic-stack get pvc
```

Then Console → **EC2** → **Volumes** — a `gp3` volume bound to Elasticsearch's
`2Gi` claim.

EKS-only: on Minikube this is a hostPath, so nothing appears in AWS.

Record: PVC capacity = ______

---

## Phase D — the demo

### ☐ D1 — the canary ladder **[CLI]**

```bash
kubectl argo rollouts -n elastiflix get rollout frontend --watch
```

Capture at the **25%** step. The window is 30 seconds per step.

**If you miss it, re-run the promotion — it is repeatable. Do not reconstruct it
from memory for the deck.**

Record: steps observed = ______

### ☐ D2 — the abort **[CLI]**

```bash
kubectl -n elastiflix get rollout frontend -o yaml | grep -A6 "status:"
```

Want: `Status: ✖ Degraded`, `Updated: 0`, `Ready: 2`, `Available: 2`.

**This is the safe-deploy slide:** the abort did nothing to the running service.

Record: Updated = ______  Ready = ______  Available = ______

### ☐ D3 — document count **[CLI]**

```bash
kubectl -n elastic-stack exec statefulset/elasticsearch -- \
  curl -s localhost:9200/elastiflix-movies/_count
```

Proves the catalogue actually loaded, not merely that pods are green.

Record: count = ______

### ☐ D4 — Kibana with data **[AWS/browser]**

Open Kibana, search a movie, show results and the document count.

A screenshot of a working search beats any amount of terminal output.

### ☐ D5 — the application itself **[AWS/browser]**

Open the ALB hostname, search a movie, get results.

Record: ALB URL used = ______

---

## Phase E — teardown, before the terminal closes

### ☐ E1 — nothing left billing **[CLI]**

```bash
aws eks list-clusters --query clusters --output text
aws elb describe-load-balancers --query 'LoadBalancerDescriptions[].LoadBalancerName' --output text
aws elbv2 describe-load-balancers --query 'LoadBalancers[].LoadBalancerName' --output text
aws ec2 describe-volumes --query 'Volumes[].VolumeId' --output text
```

All four empty. **This is the FinOps slide** — proving the cluster was destroyed
and nothing was left behind. An unhosted ALB bills ~$0.023/hour indefinitely and
survives `terraform destroy`.

Two corrections to the checks this section used to prescribe, both learned on
2026-12-13:

- **`elb`, not just `elbv2`.** The ingress-nginx controller's own Service is
  `type: LoadBalancer` by default, and that is a **classic** ELB, which
  `elbv2 describe-load-balancers` does not list. Checking only `elbv2` reports
  clean while a load balancer is still billing.
- **No `Name=status,Values=available` filter.** `available` means *detached*, so
  that filter excludes a volume still attached to a running instance — the exact
  leak the check was meant to catch.

⚠️ If `aws resourcegroupstaggingapi get-resources` returns IDs, it is probably
lagging (15 minutes to several hours, per AWS). Confirm each ID with
`describe-instances` / `describe-volumes` before concluding anything; see
`docs/runbooks/eks-day.md` §7.3a.

### ☐ E2 — credit consumed **[AWS]**

Console → **Billing** → **Credits**

Before and after, so the deck can say what the exercise actually cost.

Record: cost = ______

---

## The four that cannot be recreated

**A4** (VPC map), **C3** (IRSA), **C4** (ALB), **C5** (EBS) all require the
cluster to be alive. After `terraform destroy` they are gone, and recreating them
means another full build.

**Take those four before you start the teardown, not during it.**

---

## Notes file

Keep a plain text file next to the screenshots with the numbers above. Every
claim in the deck should trace to a captured number:

```text
resources added   = 79
k8s version       = 1.35
nodes             = 2 x t3.large, ~1930m / ~7.2Gi each
applications      = 6/6 Synced
alb dns           = <hostname>
eso role          = arn:aws:iam::...:role/elastiflix-eso-role
alb role          = arn:aws:iam::...:role/elastiflix-alb-role
documents         = 6959
canary steps      = 10 / 25 / 50 / 100
abort             = Updated 0, Ready 2, Available 2
teardown          = no clusters, no ALBs, no available volumes
cost              = $______
```
