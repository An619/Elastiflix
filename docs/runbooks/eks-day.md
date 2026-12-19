# EKS day — build, prove, tear down

**Purpose:** one page, one command per line, for the single session that builds
the cluster, proves it works, and destroys it.

**Read this before you sit down.** The sequence matters more than the commands:
`terraform destroy` does not remove the ALB, and a leftover ALB breaks the next
`terraform apply` with "Duplicate load balancer". Phase 7 is not optional and it
is not an afterthought.

**Budget:** ~6 hours, ~$2.50. The single most expensive decision is leaving the
cluster up between sessions — that is roughly **$6 per day** for a cluster
nobody is using. See "Why not split this over three nights" at the end.

Legend: ✅ pass criterion · ⚠️ expected-but-surprising · ❌ stop and diagnose.

---

## 0. Before the day — free checks

### 0.1 Credit and expiry

**Do not start without this.** A build day costs ~$2.50; a forgotten cluster
costs $6/day. If the credit expires before the session, the plan changes.

AWS Console → **Billing and Cost Management** → **Credits**. Note the balance
and the expiry date.

### 0.2 Pre-flight tool check

```bash
./scripts/check-eks-prereqs.sh
```

✅ **Expected:** every line `OK`, ending "All checks passed."

**This is the check that matters.** It is the reason the day does not start with
a 35-minute `terraform apply` and end with a bootstrap you cannot run.

❌ **If `ansible-playbook` fails:** that is expected on Windows and is not
fixable there — Ansible cannot run as a control node on Windows, with or
without Git Bash. **Use `scripts/bootstrap-eks.sh` in phase 4 instead.** It needs
only `kubectl`, `helm` and `aws`, which you already have.

⚠️ **If `helm` warns about version 4:** also expected. The playbook and the
bootstrap script both pin chart versions written for Helm 3. Helm 4 installs
them, but its `--wait` also waits on custom resources, so a chart install may
sit until its 10-minute timeout. If a `helm upgrade --install` times out, the
release is usually still progressing — check `kubectl -n <namespace> get pods`
before assuming failure.

### 0.3 Your public IP

```bash
curl -s https://checkip.amazonaws.com
```

Note the value. It goes into `dev.tfvars` as `"<ip>/32"`. **Never `0.0.0.0/0`** —
the variable rejects it, but say it out loud anyway. A stale IP locks you out of
the cluster you just built, and the fix is an apply that changes an endpoint you
cannot reach.

### 0.4 Pick your endpoint shape and write `dev.tfvars`

Two supported shapes. Choose one **now**, not mid-build.

| | A. Private + bastion | B. Public, locked to your IP |
|---|---|---|
| tfvars | `cluster_endpoint_public_access_cidrs = []`, `enable_bastion = true` | `cluster_endpoint_public_access_cidrs = ["<ip>/32"]`, `enable_bastion = false` |
| Run commands from | the SSM bastion | your workstation |
| Extra cost | ~$8/month for a t3.micro | none |
| Extra work | **the bastion has no kubectl, helm or aws** — you must install them over SSM first | none |

**Recommended: B.** Shape A needs four tool installs on a box you can only reach
through SSM, and those installs are not scripted. Shape B costs nothing extra and
the endpoint is still restricted to one address.

```bash
cp terraform/environments/dev.tfvars.example terraform/dev.tfvars
```

Edit `terraform/dev.tfvars`:

```hcl
aws_region                           = "us-east-2"
cluster_name                         = "elastiflix"
environment                          = "dev"
cluster_endpoint_public_access_cidrs = ["<your-ip>/32"]
enable_bastion                       = false
private_subnet_cidrs                 = ["10.0.1.0/24", "10.0.2.0/24", "10.0.3.0/24"]
public_subnet_cidrs                  = ["10.0.101.0/24", "10.0.102.0/24", "10.0.103.0/24"]
```

✅ `*.tfvars` is git-ignored. Confirm with `git status` — `terraform/dev.tfvars`
must not appear.

### 0.5 What the cluster will be

Read these two values now so they are not a surprise later.

```bash
grep -n "cluster_version\|instance_types" terraform/variables.tf terraform/main.tf
```

✅ **Expected:** `default = "1.35"` and `instance_types = ["m7i-flex.large"]`.

⚠️ **Why these values:** both were wrong and both did ruin a run.

- `cluster_version` was `1.30`. Its extended support ended **2026-07-23**, and
  EKS refuses to create a cluster on a version past end of extended support.
  `terraform apply` would have built the VPC and NAT gateway and then failed at
  the cluster. Anything below 1.35 also bills $0.60 per cluster-hour instead of
  $0.10.
- Nodes were `t3.medium` × 2 ≈ **6.4 GiB allocatable**, against a stack that
  requests ≈ **6.8 GiB**. Pods would have sat `Pending`, or a node would have
  OOM-killed whatever the kubelet picked.

**Instance type is constrained by the account plan, not just by memory.** A
Free-plan AWS account refuses every type AWS does not mark free-tier-eligible:

```
AsgInstanceLaunchFailures: Could not launch On-Demand Instances.
InvalidParameterCombination - The specified instance type is not eligible for
Free Tier.
```

`t3.large` is **not** eligible. Check your own account before choosing — this is
the authoritative answer, not a table in a document:

```bash
aws ec2 describe-instance-types --region us-east-2 \
  --filters Name=free-tier-eligible,Values=true \
  --query 'InstanceTypes[].[InstanceType,VCpuInfo.DefaultVCpus,MemoryInfo.SizeInMiB]' \
  --output table
```

In `us-east-2` that returned `c7i-flex.large` (2/4 GiB), `m7i-flex.large`
(2/8 GiB), `t3.micro`, `t3.small`, `t4g.micro`, `t4g.small`, `t8i.micro`,
`t8i.small`, `t9g.micro`, `t9g.small`. **Only `m7i-flex.large` has enough memory
for this stack** — two of them give ≈ 13 GiB allocatable. `c7i-flex.large` at
4 GiB per node is not enough for 6.8 GiB of requests.

On a **paid** plan the constraint disappears and `t3.large` is fine and cheaper.
Edit `instance_types` only after re-running the command above.

Verify the support calendar is still accurate before relying on it:

```bash
aws eks describe-cluster-versions \
  --query "clusterVersions[?status=='STANDARD_SUPPORT'].[clusterVersion,endOfStandardSupportDate]" \
  --output table
```

❌ If `1.35` is not listed, stop and bump `cluster_version` — the comment block
above the default carries the dates and the command.

### 0.6 FinOps budget — **before the cluster, not after**

AWS Budgets does not stop spend; it tells you it is happening. An alert that
arrives after the cluster exists is still an alert you can act on. One that
arrives after `terraform destroy` is a receipt.

```bash
cp terraform/finops/demo.tfvars.example terraform/finops/demo.tfvars
```

Edit `terraform/finops/demo.tfvars` — set `monthly_budget_amount_usd` and a real
`alert_email_addresses`:

```hcl
aws_region                 = "us-east-2"
project_name               = "elastiflix"
environment                = "demo"
monthly_budget_amount_usd  = 20
alert_email_addresses      = ["your-real-address@example.com"]
alert_threshold_percentages = [25, 50, 75, 100]
```

The FinOps root is a **separate state file** and has no S3 backend, so its `init` takes no backend config:

```bash
terraform -chdir=terraform/finops init
terraform -chdir=terraform/finops apply -var-file=demo.tfvars
```

✅ **Expected:** `Apply complete` with the budget and eight notifications
(`ACTUAL` and `FORECASTED` at each of four thresholds).

⚠️ **Confirm the subscription email.** AWS sends a confirmation link to the
address before any alert is delivered. Without clicking it you get no alerts at
all, and the budget looks configured.

---

## 1. Build the cluster (~30 minutes)

### 1.1 State backend — create the bucket first

**The bucket must exist before `terraform init`.** `init` lists the bucket to find existing workspaces, so a missing bucket fails immediately with:

```
Error: Failed to get existing workspaces: S3 bucket "..." does not exist.
```

That is not a credentials problem and not a bug — the bucket genuinely has to be created once, by hand, in this order.

#### Step 1 — the bucket

```bash
aws s3api create-bucket --bucket elastiflix-terraform-state-an619 \
  --region us-east-2 --create-bucket-configuration LocationConstraint=us-east-2
```

⚠️ **Use `us-east-2` in both places.** The `LocationConstraint` only works because the region is not `us-east-1`; for `us-east-1` you must omit that flag entirely. A mismatch produces `IllegalLocationConstraintException`.

✅ If the bucket already exists, this fails with `BucketAlreadyOwnedByYou`. That is fine — the bucket is there, carry on.

#### Step 2 — versioning and encryption

Creating the bucket is the minimum. These make a lost or corrupted state file recoverable, and they cost pennies:

```bash
aws s3api put-bucket-versioning --bucket elastiflix-terraform-state-an619 \
  --versioning-configuration Status=Enabled --region us-east-2

aws s3api put-bucket-encryption --bucket elastiflix-terraform-state-an619 \
  --region us-east-2 \
  --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'

aws s3api put-public-access-block --bucket elastiflix-terraform-state-an619 \
  --region us-east-2 \
  --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
```

✅ No output means success. `put-bucket-versioning` on an already-versioned bucket is a no-op, so all three are safe to re-run.

⚠️ **The EKS root does not manage its own state bucket, KMS key, or lock table.**
The former `terraform/backend-bootstrap.tf` was in fact part of the EKS root,
despite older documentation calling it separate. It has been removed from that
root; `docs/examples/state-backend-hardening.tf.txt` is an inactive historical
reference, **not** an apply-ready configuration. Manage backend durability only
through a separately designed, reviewed state and migration procedure.

**Existing deployments:** Before upgrading this configuration, back up the state
securely and inspect `terraform state list`. If it includes backend-related
resources such as `aws_kms_key.terraform_state`, `aws_s3_bucket_versioning.terraform_state`,
or `aws_dynamodb_table.terraform_locks`, **stop**: removing their declarations
can make Terraform plan to destroy them. Do not apply or destroy that plan.
Arrange a reviewed migration/import into independent state, including KMS key
and state-bucket recovery, before continuing. Never blindly remove a state entry
or delete an encryption key. An empty/new state does not need this migration.
Discard any saved plan made before this change and create a fresh plan.

#### Step 3 — the lock table, or S3-native locking

`*.backend.hcl` sets `dynamodb_table = "terraform-locks"`. Terraform 1.16 warns that this parameter is deprecated and suggests `use_lockfile`. **Both work; pick one.**

**Option A — DynamoDB (matches the committed examples, no edits needed):**

```bash
aws dynamodb create-table --table-name terraform-locks \
  --attribute-definitions AttributeName=LockID,AttributeType=S \
  --key-schema AttributeName=LockID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST --region us-east-2
```

**Option B — S3-native locking (no table, and it is what Terraform is moving to):**

Edit `terraform/environments/dev.backend.hcl` and **replace** the `dynamodb_table` line with:

```hcl
use_lockfile = true
```

Then skip the DynamoDB command entirely. `use_lockfile` is stable from Terraform 1.10; older clients reject it.

**Which to choose:** `use_lockfile` if your Terraform is 1.10 or newer (yours is 1.16), because it is one less resource to create and one less thing to pay for. **DynamoDB** only if the table is separately managed and another machine on this project runs Terraform older than 1.10.

⚠️ **The deprecation warning is not an error.** `init` reaches the backend, then stops at the missing bucket — that message is about the *bucket*, not the warning. Fix the bucket and the warning remains, harmlessly, if you keep Option A.

### 1.2 Plan, then apply

**`init` needs a backend config or it hangs on an interactive prompt.** `terraform/backend.tf` declares an *empty* `backend "s3" {}` on purpose — the bucket and lock table are supplied at init time rather than hard-coded. Without the flag, `init` asks for a bucket name and waits.

```bash
cp terraform/environments/dev.backend.hcl.example terraform/environments/dev.backend.hcl
```

The example already points at bucket `elastiflix-terraform-state-an619`, key `eks/dev/terraform.tfstate`, region `us-east-2` and table `terraform-locks`. Edit it if your bucket differs.

⚠️ **Run every Terraform command with `-chdir=terraform`.** Running `terraform init` from the repository root prints *"Terraform initialized in an empty directory"* and creates nothing — there are no `.tf` files at the root. It is harmless, just noisy; re-run with the flag.

```bash
terraform -chdir=terraform init -backend-config=environments/dev.backend.hcl
terraform -chdir=terraform validate
terraform -chdir=terraform plan -var-file=dev.tfvars -out=eks.tfplan
```

✅ **Expected:** `Successfully configured the backend "s3"!`, then
`Success! The configuration is valid.`, then a plan ending
`Plan: N to add, 0 to change, 0 to destroy.`

❌ **If `init` fails with `NoSuchBucket`:** the state bucket does not exist yet — do §1.1. If it fails with `AccessDenied`, your AWS credentials cannot reach that bucket.

**Read the plan before applying.** Two things to confirm:

- `aws_eks_cluster` shows `version = "1.35"`
- the node group shows `instance_types = ["m7i-flex.large"]`

```bash
terraform -chdir=terraform apply eks.tfplan
```

⏱ **~25–35 minutes.** The EKS control plane alone is ~15. Do not interrupt it.

✅ **Expected:** `Apply complete!` with outputs including `eks_cluster_name`,
`configure_kubectl`, `alb_controller_role_arn`, `eso_role_arn`.

❌ **If it fails at the cluster with `InvalidParameterException`:** the version
is not creatable. Re-run §0.5's `describe-cluster-versions`. The VPC, NAT and
subnets already exist — fix `cluster_version` and re-apply, do not destroy and
start over.

### 1.3 Point kubectl at it

```bash
export AWS_REGION=us-east-2
export EKS_CLUSTER_NAME=$(terraform -chdir=terraform output -raw eks_cluster_name)
aws eks update-kubeconfig --region "$AWS_REGION" --name "$EKS_CLUSTER_NAME"
kubectl get nodes
```

✅ **Expected:** two nodes, `Ready`, version `v1.35.x`.

❌ Nothing else in this runbook works until this does. If the endpoint is
private, this command only works from the bastion.

❌ **`error: You must be logged in to the server (the server has asked for the
client to provide credentials)`** — this is a 401 from the API server, so it is
**not** an endpoint or CIDR problem. A blocked CIDR gives a timeout; this gives an
authentication challenge, which means TLS connected and your address was allowed
through.

Terraform creates no EKS access entry for your principal, so cluster access comes
from the creator entry that EKS writes at build time. It usually works
immediately; when it does not, the fix is explicit:

```bash
CALLER=$(aws sts get-caller-identity --query Arn --output text)
case "$CALLER" in
  arn:aws:sts::*)
    ACCT=$(echo "$CALLER" | cut -d: -f5)
    ROLE=$(echo "$CALLER" | cut -d: -f6 | cut -d/ -f2)
    PRINCIPAL="arn:aws:iam::${ACCT}:role/${ROLE}" ;;
  *)
    PRINCIPAL="$CALLER" ;;
esac
echo "principal: $PRINCIPAL"

aws eks create-access-entry --region "$AWS_REGION" --cluster-name "$EKS_CLUSTER_NAME" \
  --principal-arn "$PRINCIPAL" --type STANDARD
aws eks associate-access-policy --region "$AWS_REGION" --cluster-name "$EKS_CLUSTER_NAME" \
  --principal-arn "$PRINCIPAL" \
  --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy \
  --access-scope type=cluster
```

The `case` block is the part that matters. `get-caller-identity` returns
`arn:aws:sts::<acct>:assumed-role/<role>/<session>` when you are assuming a role,
but `create-access-entry` wants `arn:aws:iam::<acct>:role/<role>`. Passing the STS
form creates an entry for a principal that never authenticates, and the error does
not change - so the failure looks like it was not fixed.

### 1.4 Capacity sanity check — 30 seconds, saves an hour

```bash
kubectl get nodes -o custom-columns=\
NAME:.metadata.name,CPU:.status.allocatable.cpu,MEM:.status.allocatable.memory
```

✅ **Expected:** ~`1930m` CPU and ~`7.2Gi` memory **per node** on `m7i-flex.large`. On a `c7i-flex.large` it is ~`4Gi` and the stack will not fit.

⚠️ If memory shows ~`3.4Gi`, you are still on `t3.medium` and the stack will not
fit. Stop and fix §0.5 before going further — this is much cheaper to fix now
than after eight Helm releases.

---

## 2. Bootstrap the platform (~45–60 minutes)

Two ways to do the same thing. **On Windows, use the script.**

### 2.1 Set the environment

Both routes need these four values. The two ARNs come from Terraform outputs —
**never build them by hand.**

```bash
export AWS_REGION=us-east-2
export EKS_CLUSTER_NAME=$(terraform -chdir=terraform output -raw eks_cluster_name)
export ALB_ROLE_ARN=$(terraform -chdir=terraform output -raw alb_controller_role_arn)
export ESO_ROLE_ARN=$(terraform -chdir=terraform output -raw eso_role_arn)
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
```

⚠️ **This is a real bug that was just fixed, and it is worth knowing why.**

Terraform names IAM roles with the resource prefix `elastiflix`:
`elastiflix-eso-role`, `elastiflix-alb-role`. The cluster is named
`elastiflix-eks`. The playbook used to build the ARNs as
`arn:aws:iam::<account>:role/${EKS_CLUSTER_NAME}-eso-role`, which produces
`elastiflix-eks-eso-role` — **a role that does not exist**.

The `kubectl annotate` succeeds anyway. The controller then fails with
`AccessDenied`, which reads like a permissions problem rather than a typo, and
the "Refuse to bootstrap the wrong cluster" assert passes because both
spellings contain `elastiflix`. Hence the outputs.

### 2.2 Route A — the script (recommended on Windows)

```bash
./scripts/bootstrap-eks.sh
```

⏱ **~45–60 minutes.** Each Helm release waits up to 10 minutes.

✅ **Expected:** a line per component, then a table of the 6 Applications (elastiflix, elastic-stack, infra-databases, monitoring, monitoring-objects, namespaces).

### 2.3 Route B — the Ansible playbook (needs Linux/WSL)

```bash
ansible-playbook ansible/playbook.yml
```

⚠️ Not runnable from Git Bash. Ansible has no Windows control node.

✅ Both routes install identical chart versions — they are pinned to the same
six values, and `scripts/bootstrap-eks.sh` says so at the top. **If you change
one, change the other.**

### 2.4 If a Helm release times out

On Helm 4 the `--wait` waits on custom resources too, so Argo Rollouts and Falco
can exceed 10 minutes while making progress.

```bash
kubectl -n argocd get pods
kubectl -n argo-rollouts get pods
kubectl -n falco get pods
```

✅ If pods are `Running` or `ContainerCreating` and improving, re-run the same
`helm upgrade --install` command — it is idempotent and will pick up where it
stopped.

❌ If pods are `CrashLoopBackOff`, read the logs before re-running. A repeated
`AccessDenied` means the IRSA annotation is wrong, not that Helm is slow.

---

## 3. Wait for Argo CD (~30–50 minutes)

### 3.1 Watch the Applications

```bash
kubectl -n argocd get applications -w
```

✅ **Expected:** all 6 reach `Synced` / `Healthy`. Ctrl-C when they do.

⚠️ Elasticsearch and Logstash are the slow ones. Elasticsearch needs 2–3 minutes
to start before its readiness probe passes; Logstash waits on it.

❌ **`OutOfSync` that never resolves:** check `kubectl -n argocd get app <name>
-o yaml` for the sync error. The most common cause is a pod that cannot be
scheduled for memory.

### 3.2 Pods everywhere

```bash
kubectl get pods -A | grep -v Running | grep -v Completed
```

✅ **Expected:** nothing, or only short-lived `Init`/`ContainerCreating` rows.

❌ **`Pending` with `Insufficient memory`:** the cluster is too small. See §1.4.
Scaling is `aws eks update-nodegroup-config --cluster-name "$EKS_CLUSTER_NAME"
--nodegroup-name main-node-group --scaling-config minSize=2,maxSize=3,desiredSize=3`
— about 3 minutes, no rebuild.

### 3.3 Secrets synced

**Three Secrets in two namespaces.** `redis-secret` and `rabbitmq-secret` are in
`infra` for the database pods; `backend-secret` is in `elastiflix`, because that
is where the backend mounts it and ESO writes into the namespace of its
ExternalSecret.

```bash
kubectl -n infra get secrets | grep -E "redis|rabbitmq"
kubectl -n elastiflix get externalsecret          # backend-secret, SecretSynced
kubectl -n monitoring get secret alertmanager-smtp
```

✅ **Expected:** both `infra` Secrets `Opaque`; `backend-secret` `SecretSynced`
with `READY True`; `alertmanager-smtp` present.

❌ **`backend-secret` missing:** the backend still starts, because the deployment
mounts it `optional: true`. It then finds no password file, builds a
credential-less Redis URL, and **crash-loops on NOAUTH** while every Application
reports `Synced`:

```
{"level":"error","event":"redis_error","error":"NOAUTH HELLO must be called with
 the client already authenticated"}
```

`scripts/bootstrap-eks.sh` now waits for this Secret by name and namespace, so a
fresh build fails loudly here instead of looping later.

❌ **Missing:** ESO could not read Secrets Manager.
`kubectl -n external-secrets logs deploy/external-secrets | grep -i error`. If it
says `AccessDenied`, the IRSA annotation in §2.1 is the cause.

### 3.3b Alertmanager

The chart sets `useExistingSecret: true` and mounts `alertmanager-smtp`, so it
creates neither Secret. `scripts/bootstrap-eks.sh` runs
`scripts/alertmanager-smtp.sh` for you. Confirm it took:

```bash
kubectl -n monitoring get pods -l app.kubernetes.io/name=alertmanager
```

✅ **Expected:** `2/2 Running`.

❌ **`0/2 Init:0/1`, `monitoring` Degraded while the other five are Healthy:**

```
Warning  FailedMount  MountVolume.SetUp failed for volume
"secret-alertmanager-smtp": secret "alertmanager-smtp" not found
```

The Application still reports `Synced` — the manifests applied correctly; the
Secret they reference did not exist. Run `./scripts/alertmanager-smtp.sh` (the
script's header has the environment variables) and restart the StatefulSet.

### 3.4 Catalogue ingestion (background, do not block on it)

Logstash loads 6,959 documents. It takes 20–40 minutes and needs nothing from
you.

```bash
kubectl -n elastic-stack logs -l app=logstash --tail=20
```

✅ Eventually: document counts near 6,959. Verify later, in §4.4.

---

## 4. Prove it (~20 minutes)

### 4.1 The Ingress and the ALB

```bash
kubectl get ingress -A
```

⏱ The AWS Load Balancer Controller takes **~2 minutes** to create the ALB. It is
billable from that moment.

```bash
kubectl -n elastiflix get ingress -o jsonpath='{.items[0].status.loadBalancer.ingress[0].hostname}'
```

✅ **Expected on a public ALB:** an `*.elb.amazonaws.com` hostname. **Copy it** —
you need it for the remaining steps.

⚠️ **This repository defaults to `scheme: internal`** (`kubernetes/aws/ingress-aws.yaml`),
and an internal ALB reports a **VPC address** instead — the 2026-12-14 rebuild
showed `172.20.196.252`. That address is routable only from inside the VPC, so
§4.2's `curl http://$ALB/` **will not work from a workstation**. Reach the app
through a port-forward instead:

```bash
kubectl -n elastiflix port-forward svc/frontend 8080:80
```

A private address here is the design working, not a failure to provision.

### 4.2 Reach the app

⚠️ `kubernetes/aws/ingress-aws.yaml` deliberately declares no `host:` rule (see
the comment at line 47), because the ALB's DNS name is not known when the file
is written. Every request that reaches the ALB is routed, so use the ALB DNS
name directly:

```bash
ALB=$(kubectl -n elastiflix get ingress -o jsonpath='{.items[0].status.loadBalancer.ingress[0].hostname}')
curl -s -o /dev/null -w '%{http_code}\n' "http://$ALB/"
```

✅ **Expected:** `200`.

❌ `503` from the ALB means the controller cannot find healthy targets — check
the target group health in the EC2 console, and `kubectl -n ingress-nginx get pods`.

### 4.3 The canary, on real AWS

This is the demo, and it is the one thing Minikube cannot prove end to end
because the canary analysis needs Prometheus.

```bash
kubectl argo rollouts -n elastiflix get rollout frontend
```

✅ **Expected:** `✔ Healthy`, 2 replicas.

Follow the phase-4 sequence in
[phase-validation-minikube-to-eks.md](phase-validation-minikube-to-eks.md) §4:
ladder 10 → 25 → 50 → 100, then the abort test.

⚠️ **If the krew plugin is absent**, use the API instead of installing it:

```bash
kubectl -n elastiflix get rollout frontend -o yaml | grep -A3 "status:"
```

### 4.4 Documents in Elasticsearch

```bash
kubectl -n elastic-stack exec statefulset/elasticsearch -- \
  curl -s localhost:9200/elastiflix-movies/_count
```

✅ **Expected:** a non-zero count. The index is `elastiflix-movies` — the same
name `scripts/verify-deployment.sh` uses.

⚠️ **This used to say `"count":6959` or close, and that number is wrong.** The
2026-12-14 rebuild produced **60,596** documents in that index. Either the
ingestion Job ran more than once against the same index without clearing it, or
the dataset is larger than the figure recorded here; the runbook does not
distinguish, so treat the expected value as "non-zero and stable" rather than a
literal.

Do not delete the index to make the number match. A count that differs from a
stale note in a runbook is a documentation problem; an index deleted mid-ingestion
is a data problem, and re-indexing takes another 20-40 minutes.

```bash
kubectl -n elastic-stack exec statefulset/elasticsearch -- \
  curl -s 'localhost:9200/_cat/indices?v' | grep -E 'elastiflix-(movies|logs)'
```

Expect two lines: `elastiflix-movies` (single index) and `elastiflix-logs-YYYY.MM.DD`
(daily, one per day the cluster ran). The dashboards read the logs index through
the `elastiflix-logs-*` wildcard, not the literal name.

### 4.5 End-to-end verification

```bash
./scripts/verify-deployment.sh
```

✅ **Expected:** `0 failed`, and exit code `0`. The pass/skip split depends on the
environment — the script records `SKIP` for anything it cannot evaluate (for
example the slow index checks under `--quick`), and a `SKIP` is never counted as
a pass. **The baseline from the Minikube run was `42 passed, 0 failed, 3
skipped`; treat the *fail count* as the gate, not the pass count.**

❌ **Any `FAIL`:** read the evidence it printed. This script is read-only and
never mutates the cluster, so it is safe to re-run after a fix.

---

## 5. Consume the cluster

Redeploy from Git, watch Argo CD self-heal, take a turn through the UI at the ALB
hostname. **Take the screenshots now** — the evidence is the point of the day, and
the cluster is gone in an hour.

What to capture:

- Argo CD Applications all `Synced` / `Healthy`
- `kubectl get nodes` with real AWS node names
- The canary ladder mid-promotion
- The abort output with `Ready: 2, Available: 2`
- The document count near 6,959

---

## 6. What was proven that Minikube could not

Say these plainly in the write-up; they are the reason the day cost money.

| Claim | Minikube | EKS |
|---|---|---|
| IAM / IRSA actually authorises | ✗ (SealedSecrets instead) | ✅ real role, real STS |
| VPC CNI enforces NetworkPolicy | ✗ (Calico does) | ✅ `ENABLE_NETWORK_POLICY=true` |
| ALB controller provisions an ALB | ✗ | ⚠️ **not on 2026-12-13** — see below |
| EBS CSI binds a PVC | ✗ (hostPath) | ⚠️ **not on 2026-12-13** — see below |
| Terraform creates the platform | ✗ | ✅ |

⚠️ **Two rows above did not hold on the 2026-12-13 build, and the difference is
the most useful part of the write-up.** Claiming them would be false:

- **"EBS CSI binds a PVC" — the driver installed and no PVC ever bound.**
  `kubernetes/` created no StorageClass, so every claim emitted
  `FailedBinding … no storage class is set` (x162 over 44 min) and
  Elasticsearch, Redis and RabbitMQ stayed `Pending`. The backend then
  CrashLoopBackOff'd for want of a database and Kibana never started.
  Fixed in `kubernetes/namespaces/storageclass.yaml`; the driver itself was
  working the whole time.
- **"ALB controller provisions an ALB" — no ALB was ever created.** The only
  load balancer that existed was a **classic** ELB owned by the ingress-nginx
  Service, and `kubernetes/aws/ingress-aws.yaml` is applied by nothing, so the
  `ingressClassName: alb` object that would have produced an ALB never existed.
  Fixed for the nginx Service by
  `--set controller.service.type=ClusterIP` in `scripts/bootstrap-eks.sh`.

**State it as: the cluster, the IAM layer and the platform install were proven;
the application tier was not, and the reason was a missing StorageClass rather
than anything EKS-specific.** Frontend pods were `1/1 Running` throughout — the
search path was not, because its backing services never scheduled.

⚠️ **Two things this day does not prove**, and should not be claimed:

- **The Ansible playbook against a real cluster.** If you used
  `scripts/bootstrap-eks.sh`, the playbook is still CI-verified only.
- **`kubernetes/aws/eso.yaml` against ESO 2.15.** If the secrets synced, it is
  proven — record it. If you did not get that far, do not claim it.

---

## 6a. "It says Degraded — why?" (the diagnosis to run, in order)

Argo CD reports **two independent things** and conflating them wastes time:

- **SYNC STATUS** — does the cluster match Git? `Synced` = nothing left to
  apply. `OutOfSync` = Git and cluster disagree. `Missing` = the resource does
  not exist at all.
- **HEALTH STATUS** — are the objects that *do* exist actually working?
  `Degraded` = something exists but is not healthy.

So **`Synced` + `Degraded` is not a contradiction**: the manifest was applied
correctly and the pod it describes will not run. **`Missing` is a different
fault** — usually an API group that does not exist yet, so the object was never
created.

### Step 1 — read the Application's own message

```bash
kubectl -n argocd get application <name> \
  -o jsonpath='{range .status.conditions[*]}{.type}: {.message}{"\n"}{end}'
```

This names the cause more often than anything else. `failed to discover server
resources for group version X` means a CRD is absent. `namespace not found`
means sync ordering.

### Step 2 — find which resource is unhealthy

```bash
kubectl -n argocd get application <name> \
  -o jsonpath='{range .status.resources[*]}{.kind}/{.name} {.health.status}{"\n"}{end}' \
  | grep -v Healthy
```

### Step 3 — read events on the object it names

```bash
kubectl -n <ns> describe pod <pod> | sed -n '/Events:/,$p'
kubectl -n <ns> describe pvc <pvc> | sed -n '/Events:/,$p'
```

**The event is the answer.** `FailedBinding … no storage class is set` is a
complete diagnosis in one line.

### The four states seen on 2026-12-13 and what each actually was

| Argo said | Real cause | Command that proved it |
|---|---|---|
| `Synced/Degraded` ×3 | No StorageClass → PVCs unbound → ES/Redis/RabbitMQ Pending → backend CrashLoop | `describe pvc` → `FailedBinding`, x162 |
| `Missing` + `Sync failed` | `skipCrds: true` meant the `monitoring.coreos.com` CRDs never existed | `kubectl get crd \| grep -c monitoring.coreos.com` → 0 |
| `Healthy` + `Sync failed` | Chart's `alertmanager-config` Secret absent (`useExistingSecret: true`) | `describe pod` → `Init:0/1` |
| `monitoring` Degraded, `0/2 Init:0/1` | `alertmanager-smtp` Secret absent — the chart creates neither Secret, and nothing ran `scripts/alertmanager-smtp.sh` | §3.3b |
| backend `CrashLoopBackOff` logging `NOAUTH HELLO ...` | `backend-secret` absent → no password file → credential-less Redis URL | §3.3 |
| `kubectl top` → `Metrics API not available`, HPA `<unknown>` | metrics-server not installed; it is in no `cluster_addons` block | rerun `bootstrap-eks.sh`, which now installs it |
| `kubectl` → `asked for the client to provide credentials` | 401 from the API server, not a CIDR problem — no access entry for your principal | §1.3 |
| `OutOfSync` | Correctly refusing to sync before the CRDs existed | n/a — resolved |

**None of the four was an Argo CD fault.** In every case Argo reported accurately
and the repository was wrong.

### Step 4 — the fix, and how to know it worked

```bash
kubectl -n argocd get application <name> \
  -o jsonpath='{.status.sync.status} {.status.health.status}{"\n"}'
```

`SelfHeal` will revert `kubectl patch` and `kubectl edit` on Git-managed
objects. **Edit the repository, or `kubectl apply` the file the Application
reads** — a one-off `patch` is a demonstration, not a fix, and it will
disappear. If you need a live patch to survive long enough to observe, set
`spec.syncPolicy.automated` to `null` first and restore it afterwards.

---

## 7. Teardown — **do not close the laptop before this**

**Run these in order.** `terraform destroy` removes what Terraform created. It
does **not** remove what Kubernetes created after Terraform finished, and the ALB
is the expensive one: ~**$0.023/hour plus LCU charges** for as long as it exists.
It survives the cluster that owns it, and every later `terraform apply` fails with
**"Duplicate load balancer"**.

### 7.1 Load balancers first

Two **different** load balancers have to go, and deleting one does not delete the
other. Miss the second and it keeps billing after the cluster is gone.

**(a) The ALBs**, which the AWS Load Balancer Controller created from Ingress
objects:

```bash
kubectl delete ingress --all -A
aws elbv2 describe-load-balancers --query 'LoadBalancers[].LoadBalancerName' --output text
```

✅ **Expected:** empty.

**(b) The classic ELB**, which is a different service and does **not** appear in
`elbv2`. The ingress-nginx chart ships `controller.service.type: LoadBalancer`
by default, so on EKS the cloud provider gives the controller its own classic
ELB:

```bash
kubectl get svc -A --field-selector spec.type=LoadBalancer
```

**This step used to say "Expected: `No resources found.`" and that was wrong.**
On 2026-12-13 it returned:

```
NAMESPACE       NAME                       TYPE           EXTERNAL-IP
ingress-nginx   ingress-nginx-controller   LoadBalancer   a252331316b9b42e08549fddd0a2d585-1167081042.us-east-2.elb.amazonaws.com
```

`kubectl delete ingress` removes Ingress objects, not a Service's load balancer.
Patch it down to ClusterIP and the ELB is released:

```bash
kubectl -n ingress-nginx patch svc ingress-nginx-controller --type=merge \
  -p '{"spec":{"type":"ClusterIP"}}'
aws elb describe-load-balancers --query 'LoadBalancerDescriptions[].LoadBalancerName' --output text
```

✅ **Expected:** empty. **`elb`, not `elbv2`** - a classic ELB is invisible to
`elbv2 describe-load-balancers`, so checking only `elbv2` reports "clean" while
one is still billing.

`scripts/bootstrap-eks.sh` now installs the controller with
`--set controller.service.type=ClusterIP`, so a cluster built from current `main`
has no classic ELB to clean up. This section still applies to any cluster built
before that change.

⏱ Wait ~2 minutes after the patch. The controller reconciles before the ELB
actually disappears.

✅ **Do not proceed until both `elb` and `elbv2` return empty.**

### 7.1b Then the PersistentVolumeClaims

**This step is not optional, and its absence cost three orphaned volumes.**

`kubernetes/aws/storageclass.yaml` sets `reclaimPolicy: Delete` and says so:

> *"`Retain` would keep the EBS volume after its claim is deleted… **Delete** takes the volume with the claim."*

That is true, and it is still not enough. The reclaim policy is enforced by the
**EBS CSI controller**, which acts only when a PersistentVolumeClaim is *deleted*.
`terraform destroy` does not delete PVCs — it deletes the node group and then the
VPC, so the controller is gone before any claim is reaped. On 2026-12-14 the
destroy reported all 79 resources removed, `elbv2` and the NAT gateways both
returned `[]`, and three volumes were still sitting in the account:

```
vol-0f1c76d111467617c   2 GiB   elasticsearch
vol-012bcc809509666ff   1 GiB   rabbitmq
vol-0d358ef27100bad93   1 GiB   redis
```

A reclaim policy is a promise made by a running controller. Kill the controller
first and the promise is never called in.

```bash
kubectl get pvc -A
kubectl delete pvc --all -A
```

⏱ Wait until `kubectl get pv` is empty — a moment, not a minute, while the
controller and nodes are still alive. If a PVC is stuck `Terminating`, it is
still attached to a running pod: delete the consuming StatefulSet first, then the
claim.

✅ **Expected:** `kubectl get pvc -A` and `kubectl get pv` both empty.

⚠️ **Do this while the cluster is up.** Once `terraform destroy` has run there is
no controller left to honour `reclaimPolicy: Delete`, and the volumes must be
deleted by hand — which §7.3 covers, but by then you have paid for the mistake
and have to catch it yourself.

### 7.2 Then the cluster

```bash
terraform -chdir=terraform destroy -var-file=dev.tfvars
```

⚠️ **No `-backend-config` needed here.** Once `init` has written the backend into `.terraform/`, later commands read it. If you are in a **fresh clone** or the `.terraform/` directory is gone, `destroy` will ask you to re-run `init` first — use the same command from §1.2:

```bash
terraform -chdir=terraform init -backend-config=environments/dev.backend.hcl
```

⏱ **~15–20 minutes.**

✅ **Expected:** `Destroy complete! Resources: N destroyed.` — and `N` should equal
the number the matching `apply` reported created.

### 7.3 Prove it is gone

Billing lags; the API does not.

```bash
aws eks list-clusters --query 'clusters' --output text
aws elb describe-load-balancers --query 'LoadBalancerDescriptions[].LoadBalancerName' --output text
aws elbv2 describe-load-balancers --query 'LoadBalancers[].LoadBalancerName' --output text
aws ec2 describe-volumes --query 'Volumes[].VolumeId' --output text
```

✅ **Expected:** all four empty.

⚠️ **The EBS check used to be `--filters Name=status,Values=available`, and that
filter cannot detect the failure it was written for.** `available` means
*detached*. A volume still attached to a running instance - the actual
post-`destroy` leak, because `terraform destroy` deletes the node group before
its volumes are always released - is `in-use` and is excluded by that filter.

Drop the filter and list every volume. A stray gp3 is **$0.08/GB-month** and
invisible unless you look. Delete any you find:

```bash
aws ec2 delete-volume --volume-id <id>
```

The same wrong filter was in `docs/runbooks/eks-evidence-capture.md` and in
`docs/runbooks/phase-validation-minikube-to-eks.md`.

### 7.3a Prove it by ID, since the Tagging API lies for a while

`aws resourcegroupstaggingapi get-resources` is **eventually consistent** - AWS
documents a lag of 15 minutes to several hours - so straight after a destroy it
still returns instances, volumes, ENIs and NAT gateways that no longer exist.
Confirming each returned ID is the only way to tell lag from a real orphan:

```bash
aws ec2 describe-instances --instance-ids <id> \
  --query 'Reservations[].Instances[].[InstanceId,State.Name]' --output text
aws ec2 describe-volumes --volume-ids <id> --query 'Volumes[].[VolumeId,State]' --output text
aws ec2 describe-nat-gateways --nat-gateway-ids <id> --query 'NatGateways[].[NatGatewayId,State]' --output text
```

`terminated` / `deleted` / `InvalidVolume.NotFound` all mean **gone**.
`running` / `in-use` / `available` means a real orphan that needs deleting by
hand.

### 7.4 What survives on purpose

| Resource | Cost | Why it stays |
|---|---|---|
| Secrets Manager secrets (2) | ~$0.80/month | Recreated only when absent; deleting them rotates passwords |
| S3 state bucket | pennies | Terraform needs it for the next apply |
| DynamoDB lock table | pennies | same |
| AWS Budget + notifications | free | the guard should outlive the cluster |

```bash
aws secretsmanager list-secrets --query 'SecretList[?starts_with(Name,`elastiflix/`)].Name' --output text
```

✅ **Expected:** `elastiflix/redis  elastiflix/rabbitmq`. **These are meant to be
there.**

---

## 8. If something fails, check these first

| Symptom | Most likely cause | Check |
|---|---|---|
| `InvalidParameterException` at the cluster | `cluster_version` not creatable | §0.5 `describe-cluster-versions` |
| `AccessDenied` from ALB controller or ESO | IRSA annotation built from the wrong string | §2.1 — use the Terraform outputs |
| Pods `Pending`, `Insufficient memory` | nodes are `t3.medium` | §1.4 |
| `ImagePullBackOff` | pinned tag mismatch | `kubectl -n elastiflix describe pod … \| grep Image:` |
| Every NetworkPolicy ignored | VPC CNI without network policy | `kubectl -n kube-system get ds aws-node -o yaml \| grep ENABLE_NETWORK_POLICY` |
| Canary analysis errors `no such host` | Prometheus service name differs | `kubectl -n monitoring get svc \| grep prometheus` |
| Canary aborts immediately | Prometheus has no data — fails closed | §3.1, then the phase-4 sequence |
| Helm release times out at 10m | Helm 4 `--wait` waits on CRs | §2.4 — check pods, re-run |
| `terraform destroy` refuses on the VPC | ALB or ENIs still present | §7.1, then retry |
| Next `apply` says "Duplicate load balancer" | an ALB outlived the last teardown | §7.1 and §7.3 |

---

## 9. Why not split this over three nights

Same six hours of work, three different bills:

| Plan | Cost | What you keep between sessions |
|---|---|---|
| **One 6-hour block, destroy after** | **~$2.50** | nothing — and nothing billing |
| Three sessions, cluster left running | **~$18** | everything, at $6/day |
| Three sessions, nodes scaled to 0 | **~$11** | EBS volumes and etcd, at $3.48/day |

**The control plane is $0.10/hour and the NAT gateway $0.045/hour, both billed
whether or not a single pod is running.** Scaling nodes to zero overnight still
costs ~$3.48/day to own a cluster that does nothing.

And the hidden cost is not money: Elasticsearch's 2 GiB PVC does survive on EBS,
but every node that comes back pulls every image again and Logstash re-checks
6,959 documents. That is roughly the setup time, paid twice.

**If six hours genuinely cannot be found, cut scope rather than split time:**
skip Falco and `argocd-monitoring-objects.yaml`, and accept the verifier's
`42 passed, 0 failed` instead of the full demo. That is a ~4-hour single block
for ~$1.30, and it still proves Terraform, Ansible/script, Argo CD and the canary
on real AWS.
