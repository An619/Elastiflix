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

---

## The deck set — one pass, in this order

The exact list to capture for the interview deck. Run these in one sitting while
everything is healthy, **before** teardown. Order matters: cluster-level first,
then the app, then the tools, then teardown.

Save as `NN-<name>.png` in `~/Desktop/elastiflix-eks-evidence` so filename order
equals narrative order.

### Cluster state

```bash
kubectl get nodes -o wide
```
Capture `INTERNAL-IP`, the kernel and `CONTAINER-RUNTIME`, not just the
`Ready` column — a screenshot of four `Ready` words proves very little on its
own.

```bash
kubectl get pods -A -o wide
kubectl get pods -A --sort-by='.status.phase'     # Pending first, if any
kubectl get pods -A | awk 'NR>1 {print $4}' | sort | uniq -c
```
The last line is the one worth pasting into notes: `Running 41`, `Completed 3`.
A full screen of `Running` is the screenshot; the count is the evidence.

```bash
kubectl get svc -A
```
**Every `EXTERNAL-IP` except the ALB must read `<none>`.** If the ingress-nginx
controller Service says `LoadBalancer` with a hostname, that is the duplicate-ELB
bug from 2026-12-13 — you are paying for a second load balancer and
`terraform destroy` cannot see it. Note the column, then fix it, then re-capture.

```bash
kubectl get ingress -A
```
`ingress-aws.yaml` is applied by `bootstrap-eks.sh` and is not synced by Argo. If
the ADDRESS column is empty after 5 minutes, the ALB controller has not
reconciled — do not capture an empty ADDRESS and call it done.

```bash
kubectl get deploy,statefulset,rollout -n elastiflix
kubectl get deploy -n elastiflix -o wide
```
Expect the frontend as an **Argo Rollout**, the backend as a **Deployment**, both
`2/2` READY. The `rollout` line is what shows the canary mechanism is real.

### The three that prove the StorageClass fix

This is the whole point of the rebuild. Capture all three, the third one last:

```bash
kubectl get pvc -A                       # every claim must say Bound
kubectl get sc                           # gp3 must show (default)
kubectl get pv -o wide                   # Bound, Retain/Delete, the EBS volume ID
```

If `pvc -A` shows `Pending`, **stop and fix before capturing anything else** —
every downstream screenshot will be of a broken application. Then capture **C5**
(the EBS volume in the AWS console) before teardown; it cannot be recreated.

### The application

**Decision: the app is NOT exposed to the internet.** Nothing is shared with an
interviewer. `ingress-aws.yaml` ships `scheme: internal` deliberately, the nodes
sit in private subnets, and choosing not to flip it means no public endpoint, no
cost while it idles, and no load balancer to forget to delete. The demo is
screenshots and a screen share, not a URL.

**Capture path — internal, from your own machine:**

```bash
# The Ingress in ingresses is named app-ingress-public. Do not ask for "elastiflix":
# that is the nginx one synced by Argo, and on EKS it routes nothing.
kubectl -n elastiflix get ingress app-ingress-public \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}'
```

The ALB is internal, so a browser on your laptop cannot reach that hostname
unless you are on the VPC (SSM/bastion). For the UI screenshot, tunnel to the
service instead:

```bash
kubectl -n elastiflix port-forward svc/frontend 8080:80
# open http://localhost:8080 and search for "matrix"
```

That screenshot proves the application runs and serves results. It does **not**
prove the ALB routes traffic — say so in the caption. If you want the ALB proof
without exposing it, run in a second terminal:

```bash
kubectl -n elastiflix port-forward svc/app-ingress-public 80:80   # if the ALB has no local endpoint, skip this
```

...or simply capture `kubectl get ingress app-ingress-public` showing a populated
ADDRESS, which proves the controller created an ALB and bound targets.

**Check the API as well as the page.** With `target-type: ip` the ALB addresses
pod IPs, and `backend-ingress` in `kubernetes/application/network-policy.yaml`
allows port 17700 only from the public-subnet CIDRs. The frontend (8080) admits
the ALB; the backend may not. A page that loads while search hangs is that policy,
not a broken app:

```bash
kubectl -n elastiflix port-forward svc/frontend 8080:80 &
curl -s -o /dev/null -w 'page %{http_code}\n'  http://localhost:8080/
curl -s -m 10      -w 'api  %{http_code}\n' -o /tmp/api.json "http://localhost:8080/api/search?q=matrix"
head -c 300 /tmp/api.json
```

If `api` is `000` (timeout) while `page` is `200`, the NetworkPolicy is dropping
the request. Note it and investigate; do not caption it as working.

Then the advanced routes, one curl each, so you know before you claim:

```bash
curl -s "http://localhost:8080/api/search?q=matrix"          | head -c 400
curl -s "http://localhost:8080/api/semantic/search?q=matrix" | head -c 400
```
Lexical will return results. **Semantic, hybrid and rerank may not** — they need
the ELSER/E5 inference pipelines deployed and the models loaded. If they return
errors or empty, say so; do not caption a broken route as working.

### The tooling — two of these are captured already

**Captured, in `docs/decks/screenshots/`:**

| File | What it shows | Pairing |
|---|---|---|
| `gha-main-all-green.png` | run `49206616618`, commit `b802fe4`, all seven job groups green including `sonar-qube` and `docker-push`; `docker-push` runs *after* the gates | same commit as the top Docker Hub tag |
| `dockerhub-frontend-sha-tags.png` | `an619/elastiflix-frontend`, 40-char SHA tags | top tag `b802fe4f4ad…`, 31.59 MB |
| `dockerhub-backend-sha-tags.png` | `an619/elastiflix-backend`, 40-char SHA tags | top tag `b802fe4f4ad…`, 68.06 MB |

**Keep the SHAs matching.** Run `49206616618` and the newest image tag are both
`b802fe4`. The earlier run page (`8bc89fb`) did not match the top tag and was
replaced for that reason. A reviewer comparing a run page to a tag list will
notice a mismatch, and it costs nothing to avoid.

Still to capture for the deck, all requiring the cluster:



| What | Where | Note |
|---|---|---|
| **GitHub Actions, green** | a *successful* full run on `main`, all six gates ✓ and `docker-push` ✓ | Not a PR run and not a red run. The deck currently can only show a red one, because that is all that exists. |
| **Docker Hub** | `an619/elastiflix-frontend` and `-backend`, Tags tab | New publish runs use seven-character commit prefixes. Record the full source SHA and image digest from the workflow summary; tags are mutable and prefixes can collide. Older captures may show full SHA tags. |
| **Argo CD** | Applications list, 6/6 `Healthy` + `Synced` | Prefer the fuller view over the cropped one. |
| **Grafana** | a cluster dashboard, and one panel with a real series | |
| **Kibana** | Discover over `filebeat-*`, a non-zero hit count | An empty Kibana view proves logging is configured, not that logs arrived. |

### Teardown

`N1`–`N4` above. Then the four AWS-only items — **A4, C3, C4, C5** — must already
be captured. Check the folder against this list before you type `terraform destroy`.

---

## Before you tear down

Read this list out loud and tick each one. Every item here has been missed at
least once and cost a rebuild:

- ☐ `C3` IRSA annotated ServiceAccount
- ☐ `C4` ALB hostname, and evidence it carries traffic
- ☐ `C5` EBS volume in the console, tied to a `Bound` PVC
- ☐ `A4` VPC resource map
- ☐ application UI screenshot (internal via port-forward) with a caption that
      says it was captured internally, not through the ALB
- ☐ Kibana showing a **non-zero** document count
- ☐ Docker Hub tags that are commit SHAs
- ☐ one **successful** GitHub Actions run

---

## The one that is actually red: the SonarCloud quality gate

**Diagnosed. One condition fails, and it is a false alarm.**

⚠️ **Read this section as PR #99-specific, not as "the gate always fails on
coverage".** On 2026-12-14 PR #110 failed the same gate for a completely
different reason — `new_security_rating` 2, from a `shell:S5332` clear-text
finding in a script the PR added — and its condition list did not contain
`new_coverage` at all. The fix below is correct for a docs-only diff; the
general rule is that the failing condition has to be read per pull request,
and SonarCloud's per-analysis response only lists the conditions that apply
to that analysis. Fetch it before assuming which one is red.

The gate verdict, from the SonarCloud API for this pull request:

| Condition | Threshold | Actual | Result |
|---|---|---|---|
| new_reliability_rating | > 1 | 1 | OK |
| new_security_rating | > 1 | 1 | OK |
| new_maintainability_rating | > 1 | 1 | OK |
| **new_coverage** | **< 80%** | **0.0** | **ERROR** |
| new_duplicated_lines_density | > 3% | 0.0 | OK |
| new_security_hotspots_reviewed | < 100% | 100.0 | OK |

Reproduce:

```bash
curl -s "https://sonarcloud.io/api/qualitygates/project_status?projectKey=An619_Elastiflix&pullRequest=<N>"
```

### Why the coverage condition fails on a docs-only change

The PR that failed touched **zero lines** of analysed code:

```bash
git diff --stat origin/main...HEAD -- frontend/src backend/src data-loader scripts
# (no output)
```

`sonar.sources` is `frontend/src, backend/src, data-loader, scripts`. The PR changed
docs, runbooks, Kubernetes YAML and screenshots — none of which Sonar analyses.

So "new code" has **no executable lines**. Sonar reports `new_coverage = 0.0` because
there is nothing to cover, and `0.0 < 80` fails. The gate is arithmetic on an empty
set, not a judgement on the change. A docs-only pull request cannot pass a
coverage-on-new-code gate, which is what makes this a false alarm rather than a
defect.

### Why not just add tests

There is no production code in the diff. Writing tests for code the PR does not
change would move the number without testing anything, and the next docs-only PR
would fail identically. That is treating the symptom.

### The structural fix — two options

1. **Scope the coverage condition to changes that contain code.** In SonarCloud:
   *Project → Quality Gate → new_coverage*, and use the **"no new code"** / condition
   scope so the gate is skipped when the diff contains no analysed lines. This is
   the correct setting for a repository where documentation and manifest changes
   are a normal class of pull request.
2. **Override on the PR, once, with a recorded reason.** Accept the pull request in
   the SonarCloud UI with a note that it contains no analysed code. Keeps the gate
   strict for real changes but leaves no permanent fix.

Either way, **change the gate in SonarCloud or record the acceptance — do not
delete the enforcement step.**

### What must not happen

**Do not remove the quality-gate step from `.github/workflows/sonar-scan.yml`.** The
step exists because the gate once reported ERROR while GitHub Actions stayed green:
a failing gate was blocking nothing. Deleting it restores that exact bug.
