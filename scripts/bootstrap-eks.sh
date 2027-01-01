#!/usr/bin/env bash
# Bootstrap the EKS cluster - the bash equivalent of ansible/playbook.yml.
#
# Why this exists: Ansible cannot run as a control node on Windows, with or
# without Git Bash. On a Windows workstation the playbook is unrunnable, and
# the bastion Terraform builds has no tools on it either. This script does the
# same work with only kubectl, helm and aws - the three tools a Windows
# workstation already has.
#
# The playbook remains the reference implementation and CI still syntax-checks
# it. If you change one, change the other.
#
# Usage, from the repository root, after `terraform apply`:
#
#   export AWS_REGION=us-east-2
#   export EKS_CLUSTER_NAME=$(terraform -chdir=terraform output -raw eks_cluster_name)
#   export ALB_ROLE_ARN=$(terraform -chdir=terraform output -raw alb_controller_role_arn)
#   export ESO_ROLE_ARN=$(terraform -chdir=terraform output -raw eso_role_arn)
#   aws eks update-kubeconfig --region "$AWS_REGION" --name "$EKS_CLUSTER_NAME"
#   ./scripts/bootstrap-eks.sh
#
# Re-runnable: every helm install is `upgrade --install` and every kubectl
# apply is idempotent.

# Safety gate: the legacy procedure below installs infrastructure and syncs
# manifests that have not been reviewed for the isolated AWS staging design.
# It is retained for historical review only. There is deliberately no override.
printf '%s\n' 'ERROR: legacy EKS bootstrap is disabled; it is not approved for staging or production.' >&2
printf '%s\n' 'See docs/production-readiness-tracker.md for the open deployment gates.' >&2
exit 2

set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$REPO_ROOT"

# ---------------------------------------------------------------------------
# Pinned chart versions. These mirror ansible/playbook.yml exactly. `--version`
# on the command line, not a moving branch: the same script installed different
# software on different days before these were pinned, and the ALB controller
# drifted past the v2.7.2 IAM policy vendored in terraform/policies/.
# ---------------------------------------------------------------------------
ARGOCD_CHART_VERSION="10.20.6"        # app v3.6.4
ESO_CHART_VERSION="2.15.0"            # app v2.15.0
ROLLOUTS_CHART_VERSION="2.43.12"      # app v1.10.2
ALB_CHART_VERSION="1.7.2"             # app v2.7.2
FALCO_CHART_VERSION="9.2.2"
INGRESS_NGINX_CHART_VERSION="4.15.1"  # app v1.15.1

say()  { printf '\n\033[36m==> %s\033[0m\n' "$*"; }
ok()   { printf '    \033[32mok\033[0m %s\n' "$*"; }
# Non-fatal: the bootstrap continues, but the operator has to know.
warn() { printf '    \033[33mwarn\033[0m %s\n' "$*" >&2; }
die()  { printf '\n\033[31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# Preconditions
# ---------------------------------------------------------------------------
say "Checking environment"

# metrics-server is installed by bootstrap, not by Terraform.
#
# cluster_addons installs coredns, kube-proxy and vpc-cni only. On Minikube,
# bootstrap.sh ran `minikube addons enable metrics-server`, so every HPA there
# reported live CPU. On EKS nothing installed it, and the consequence was silent:
# the API server simply has no metrics endpoint, so `kubectl top` fails and the
# HorizontalPodAutoscaler in kubernetes/application/hpa-pdb.yaml reports
# TARGETS <unknown>/80% and never scales. No error, no warning, no failing pod.
#
# kubernetes/application/hpa-pdb.yaml has always claimed "bootstrap.sh enables it,
# so a cluster built from this repository reports live CPU", which was true of
# one bootstrap and not the other. This is the other.
METRICS_SERVER_VERSION="v0.9.1"
METRICS_SERVER_URL="https://github.com/kubernetes-sigs/metrics-server/releases/download/${METRICS_SERVER_VERSION}/components.yaml"

: "${AWS_REGION:?AWS_REGION is not set. Run: export AWS_REGION=us-east-2}"
: "${EKS_CLUSTER_NAME:?EKS_CLUSTER_NAME is not set. Run: export EKS_CLUSTER_NAME=\$(terraform -chdir=terraform output -raw eks_cluster_name)}"
: "${AWS_ACCOUNT_ID:=$(aws sts get-caller-identity --query Account --output text)}"

# The role ARNs come from Terraform, never from string concatenation.
#
# Terraform names IAM resources with var.cluster_name ("elastiflix") and the
# cluster with "${var.cluster_name}-eks" ("elastiflix-eks"). Building the ARN
# as role/${EKS_CLUSTER_NAME}-eso-role therefore points at a role that does not
# exist. The annotate succeeds; the controller then fails with AccessDenied,
# which reads as a permissions problem rather than a typo.
: "${ALB_ROLE_ARN:?ALB_ROLE_ARN is not set. Run: export ALB_ROLE_ARN=\$(terraform -chdir=terraform output -raw alb_controller_role_arn)}"
: "${ESO_ROLE_ARN:?ESO_ROLE_ARN is not set. Run: export ESO_ROLE_ARN=\$(terraform -chdir=terraform output -raw eso_role_arn)}"

for tool in kubectl helm aws; do
  command -v "$tool" >/dev/null 2>&1 || die "$tool not on PATH"
done

# Helm 3 is required, not merely preferred.
#
# Every chart below is pinned to a version range written for Helm 3 (see the
# ARGOCD_CHART_VERSION block). Helm 4's `--wait` also waits on custom resources,
# not just on pods, so a chart that is settling normally can exceed its 10m
# timeout. Under `set -e` that kills the script at whichever install happens to
# be running, with no message naming the chart, half the platform installed and
# the cluster already billing.
#
# The failure this prevents was hit for real: Helm 4.1.4 on the workstation, six
# `helm upgrade --install ... --wait --timeout 10m` calls, and no guard here to
# say why the third one stopped. Checking at the one place that can stop it costs
# nothing; checking only in check-eks-prereqs.sh means the script runs whether or
# not anyone read the warning.
HELM_VERSION_RAW=$(helm version --short 2>/dev/null || true)
case "$HELM_VERSION_RAW" in
  v3.*) ok "helm $HELM_VERSION_RAW" ;;
  v4.*|v5.*|v6.*|v7.*|v8.*|v9.*)
    die "helm is $HELM_VERSION_RAW, but the pinned charts are written for Helm 3.
       Helm 4's --wait also waits on custom resources, so a chart install may
       hit its 10m timeout - and under 'set -e' that aborts this script at
       whichever chart was installing, with no indication of which one.
       Use Helm 3 for this run. In Git Bash:
         export PATH=\"\$HOME/bin:\$PATH\"
         helm version        # must print v3.x
       Your 'helm' currently resolves to: $(command -v helm)" ;;
  "") die "could not read 'helm version'. Helm is on PATH but is not runnable." ;;
  *) die "unexpected helm version '$HELM_VERSION_RAW'. This script expects Helm 3." ;;
esac

CURRENT_CONTEXT=$(kubectl config current-context)
case "$CURRENT_CONTEXT" in
  *"$EKS_CLUSTER_NAME"*) ok "kubeconfig context: $CURRENT_CONTEXT" ;;
  *) die "kubeconfig context is '$CURRENT_CONTEXT', which does not contain '$EKS_CLUSTER_NAME'.
       Run: aws eks update-kubeconfig --region $AWS_REGION --name $EKS_CLUSTER_NAME" ;;
esac

ok "account $AWS_ACCOUNT_ID, region $AWS_REGION"

# ---------------------------------------------------------------------------
# Secrets Manager - AWS API only, no cluster access needed
# ---------------------------------------------------------------------------
# ESO copies values *from* Secrets Manager. If the source secret is absent, the
# ExternalSecret reports SecretSyncedError and creates nothing; the failure only
# shows up as a pod stuck in ContainerCreating while every Argo Application
# still reports Synced.
#
# Created only when missing, so a re-run never rotates a password out from
# under a running database.
say "Ensuring database secrets exist in Secrets Manager"

ensure_secret() {
  local name="$1" key="$2"
  if aws secretsmanager describe-secret --region "$AWS_REGION" --secret-id "$name" >/dev/null 2>&1; then
    ok "$name already exists (password untouched)"
    return
  fi
  # ASCII-only random, 32 chars. The ExternalSecrets read `.property`
  # redis-password / rabbitmq-password out of a JSON document, so a bare string
  # here would sync an empty value.
  #
  # `cut -c1-32`, NOT `head -c 32`. Under `set -o pipefail`, `tr | head` makes
  # head exit first and tr die on SIGPIPE, so the pipeline returns 141, the
  # assignment fails, and `set -e` aborts the whole script - silently, with no
  # message, right after the "Ensuring database secrets exist" banner. cut reads
  # to EOF and closes the pipe cleanly, so the pipeline returns 0.
  local password
  password=$(head -c 200 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9' | cut -c1-32)
  aws secretsmanager create-secret \
    --region "$AWS_REGION" \
    --name "$name" \
    --secret-string "{\"$key\":\"$password\"}" >/dev/null
  unset password
  ok "created $name (password not shown)"
}

ensure_secret "elastiflix/redis" "redis-password"
ensure_secret "elastiflix/rabbitmq" "rabbitmq-password"

# ---------------------------------------------------------------------------
# Helm repositories
# ---------------------------------------------------------------------------
say "Adding Helm repositories"
# --force-update rather than matching an "already exists" string: helm prints
# that to stdout, so testing stderr never fired.
add_repo() {
  helm repo add "$1" "$2" --force-update >/dev/null
  ok "$1"
}
add_repo argo             https://argoproj.github.io/argo-helm
add_repo external-secrets https://charts.external-secrets.io
add_repo eks              https://aws.github.io/eks-charts
add_repo falcosecurity    https://falcosecurity.github.io/charts
add_repo ingress-nginx    https://kubernetes.github.io/ingress-nginx
helm repo update >/dev/null
ok "repos updated"

# ---------------------------------------------------------------------------
# Platform charts
# ---------------------------------------------------------------------------
# bootstrap.sh sets server.insecure for Minikube because there is no TLS in
# front of it there. On EKS the ALB terminates TLS, so the same patch would be
# a downgrade, not a convenience. Deliberately absent here too.

say "Installing Argo CD $ARGOCD_CHART_VERSION"
helm upgrade --install argocd argo/argo-cd \
  --namespace argocd --create-namespace \
  --version "$ARGOCD_CHART_VERSION" \
  --wait --timeout 10m >/dev/null
ok "argocd"

# Minikube gets ingress-nginx from `minikube addons enable ingress`. EKS does
# not, and every nginx Ingress in this repository declares ingressClassName:
# nginx. Without the controller those objects are created, report a status, and
# route nothing - the ALB serves its own 404.
#
# controller.service.type is forced to ClusterIP. The chart's default is
# LoadBalancer, and on EKS that asks the cloud provider for a classic ELB: a
# second, billable load balancer that routes nothing the ALB does not already
# route, and one an operator has to remember to delete. On 2026-12-13 it
# survived `kubectl delete ingress --all -A` and was still serving after the
# ALBs were gone:
#
#   ingress-nginx  ingress-nginx-controller  LoadBalancer  ...
#   a252331316b9b42e08549fddd0a2d585-1167081042.us-east-2.elb.amazonaws.com
#
# Deleting an Ingress removes the ALB. It does not remove a Service's ELB, and
# terraform destroy cannot either, because neither object is Terraform's.
say "Installing ingress-nginx $INGRESS_NGINX_CHART_VERSION"
helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  --namespace ingress-nginx --create-namespace \
  --version "$INGRESS_NGINX_CHART_VERSION" \
  --set controller.service.type=ClusterIP \
  --wait --timeout 10m >/dev/null
ok "ingress-nginx"

say "Installing Argo Rollouts $ROLLOUTS_CHART_VERSION"
helm upgrade --install argo-rollouts argo/argo-rollouts \
  --namespace argo-rollouts --create-namespace \
  --version "$ROLLOUTS_CHART_VERSION" \
  --wait --timeout 10m >/dev/null
ok "argo-rollouts"

say "Installing External Secrets Operator $ESO_CHART_VERSION"
helm upgrade --install external-secrets external-secrets/external-secrets \
  --namespace external-secrets --create-namespace \
  --version "$ESO_CHART_VERSION" \
  --wait --timeout 10m >/dev/null
ok "external-secrets"

# The ClusterSecretStore authenticates as the ServiceAccount named in
# terraform/eks.tf: namespace_service_accounts = ["external-secrets:external-secrets"].
# Renaming the release renames the SA and breaks the IRSA trust policy
# silently - the store then reports "could not get secret" with no mention of IAM.
say "Annotating the External Secrets ServiceAccount with its IRSA role"
kubectl annotate serviceaccount external-secrets \
  --namespace external-secrets \
  "eks.amazonaws.com/role-arn=${ESO_ROLE_ARN}" \
  --overwrite >/dev/null
ok "eso IRSA"

# serviceAccount.create=false so the chart uses the IRSA-annotated SA below.
# Without it the controller pods crash-loop with "serviceaccount not found".
say "Creating the AWS Load Balancer Controller ServiceAccount"
kubectl create serviceaccount aws-load-balancer-controller \
  --namespace kube-system \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl annotate serviceaccount aws-load-balancer-controller \
  --namespace kube-system \
  "eks.amazonaws.com/role-arn=${ALB_ROLE_ARN}" \
  --overwrite >/dev/null
ok "alb IRSA"

say "Installing AWS Load Balancer Controller $ALB_CHART_VERSION"
helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller \
  --namespace kube-system \
  --version "$ALB_CHART_VERSION" \
  --set clusterName="$EKS_CLUSTER_NAME" \
  --set region="$AWS_REGION" \
  --set serviceAccount.create=false \
  --set serviceAccount.name=aws-load-balancer-controller \
  --wait --timeout 10m >/dev/null
ok "aws-load-balancer-controller"

# bootstrap.sh installs Falco with driver.kind=modern_ebpf. That does not carry
# over: managed nodes run Bottlerocket or Amazon Linux 2023, neither of which
# lets the chart load a module the way Minikube's kernel does. The chart's
# default driver is what actually starts here.
say "Installing Falco $FALCO_CHART_VERSION"
helm upgrade --install falco falcosecurity/falco \
  --namespace falco --create-namespace \
  --version "$FALCO_CHART_VERSION" \
  --set tty=true \
  --wait --timeout 10m >/dev/null
ok "falco"

# ---------------------------------------------------------------------------
# GitOps: projects, namespaces, Applications
# ---------------------------------------------------------------------------
# Without this the cluster runs Argo CD with zero Applications: every pod is
# healthy and nothing is deployed.

say "Applying namespaces with their Pod Security labels"
kubectl apply -f kubernetes/namespaces/namespaces.yaml >/dev/null
ok "namespaces"

# Both AppProjects. The monitoring Application targets project
# monitoring-stack, and Argo CD rejects an Application whose project does not
# exist - it surfaces as InvalidSpecError, not as "project missing".
say "Applying AppProjects"
kubectl apply -f kubernetes/argocd-project.yaml >/dev/null
kubectl apply -f kubernetes/argocd-project-monitoring.yaml >/dev/null
ok "projects"

# Ordering matters for the first sync: `namespaces` creates the namespaces the
# workload Applications deploy into. Argo CD tolerates the others syncing
# first, but the failure appears as a burst of "namespace not found" retries.
say "Applying the namespaces Application first"
kubectl apply -f kubernetes/argocd-namespaces.yaml >/dev/null
kubectl -n argocd wait --for=jsonpath='{.status.sync.status}'=Synced \
  application/namespaces --timeout=180s >/dev/null
ok "namespaces Application Synced"

# EKS ships the EBS CSI driver add-on (terraform/ebs-csi.tf) and no
# StorageClass: creating one is the caller's job. Every PVC in kubernetes/infra
# and the volumeClaimTemplates in kubernetes/elastic-stack omit storageClassName
# and ask for the cluster default, so without this they sit Pending forever.
#
# Deliberately before the workload Applications are registered. The failure is
# silent - a Pending PVC only logs FailedBinding once per retry - so asserting
# here names the cause in the first two minutes instead of leaving it to be
# diagnosed 40 minutes later as "the pods will not start".
#
# This object lives in kubernetes/aws/ rather than kubernetes/namespaces/
# because it is EKS-only. Minikube already has a default class (`standard`) and
# the default annotation is effectively a cluster-wide singleton, so a second
# default would make every Minikube PVC request gp3 and go Pending there.
say "Applying the default StorageClass"
kubectl apply -f kubernetes/aws/storageclass.yaml >/dev/null
# The CRD can lag the object by a moment on a fresh API server.
for _ in $(seq 1 15); do
  default_class=$(kubectl get storageclass \
    -o jsonpath='{range .items[?(@.metadata.annotations.storageclass\.kubernetes\.io/is-default-class=="true")]}{.metadata.name}{"\n"}{end}' 2>/dev/null || true)
  [ -n "$default_class" ] && break
  sleep 2
done
if [ -z "$default_class" ]; then
  die "no default StorageClass after applying kubernetes/aws/storageclass.yaml.
       Redis, RabbitMQ and Elasticsearch will stay Pending with
       \"no persistent volumes available for this claim and no storage class is set\".
       Check the driver is up:
       kubectl -n kube-system get pods -l app.kubernetes.io/name=aws-ebs-csi-driver"
fi
ok "default StorageClass: $default_class"

# ESO needs those namespaces before it can write a Secret into any of them.
say "Applying the ESO ClusterSecretStore and ExternalSecrets"
kubectl apply -f kubernetes/aws/eso.yaml >/dev/null

# ALB Ingress - opt-in, because it is billable and outlives terraform destroy
# ---------------------------------------------------------------------------
# kubernetes/aws/ has three files. This script applied two, and README.md said
# it applied three, including "ALB Ingress". Neither the README nor the file's
# own header caught the gap: ingress-aws.yaml documents itself as "orphaned: no
# Application path, no kubectl apply, no doc reference", that audit finding is
# written into the file, and nothing was ever changed to fix it.
#
# On 2026-12-14 the cluster ran with 50 pods and zero load balancers:
#
#   $ aws elbv2 describe-load-balancers --region us-east-2 --output json
#   { "LoadBalancers": [] }
#
# Nothing was broken - the frontend was served by ingress-nginx on a
# cluster-internal address - but the ALB the README promised had never existed.
#
# It is not applied unconditionally. An ALB is billed hourly, is not Terraform's
# object, and therefore survives `terraform destroy`; kubernetes/aws/ingress-aws.yaml
# says to flip it to internet-facing "only for the length of a demo, and delete
# the object afterwards". Auto-creating a billable, non-Terraform resource on
# every bootstrap is how the classic ELB leak of 2026-12-13 happened. So it is
# opt-in, and the default is documented rather than silent.
if [ "${CREATE_ALB_INGRESS:-0}" = "1" ]; then
  say "Applying the internal ALB Ingress (CREATE_ALB_INGRESS=1)"
  kubectl apply -f kubernetes/aws/ingress-aws.yaml >/dev/null
  # The controller reconciles asynchronously and the hostname is generated by
  # AWS, so wait for a status rather than returning a cluster that looks ready
  # and has no load balancer behind the Ingress.
  alb_host=""
  for _ in $(seq 1 60); do
    alb_host=$(kubectl -n elastiflix get ingress app-ingress-public \
      -o jsonpath='{.status.loadBalancer.ingress[0].hostname}' 2>/dev/null || true)
    [ -n "$alb_host" ] && break
    sleep 5
  done
  if [ -z "$alb_host" ]; then
    # Not fatal: the app is still reachable through ingress-nginx, and this
    # object is a convenience. A hard failure here would block a bootstrap that
    # otherwise succeeded.
    warn "no ALB hostname after 5 minutes. Check:
       kubectl -n kube-system logs -l app.kubernetes.io/name=aws-load-balancer-controller --tail=50
       kubectl -n elastiflix describe ingress app-ingress-public"
  else
    ok "ALB Ingress hostname: $alb_host"
    # No scheme in that line, and it is not coyness: listen-ports configures
    # HTTP:80 only, and the cluster has no ACM certificate to point a listener
    # at, so plain HTTP is the only transport this object offers. Printing a
    # URL beside the hostname reads as a recommendation rather than a
    # limitation. The object is internal-scheme and short-lived; anything that
    # needs TLS terminates at an ALB listener with an ACM cert, which does not
    # exist here.
    warn "listener is HTTP:80 only (no ACM certificate) - do not carry credentials over it"
    warn "This ALB is billable and is NOT Terraform's. Delete it before destroy:
       kubectl delete ingress app-ingress-public -n elastiflix"
  fi
else
  # Say so, because the silence is what let README.md drift.
  say "Skipping the ALB Ingress (default). The app is served by ingress-nginx."
  say "  To add one: CREATE_ALB_INGRESS=1 ./scripts/bootstrap-eks.sh"
fi

# kubernetes/infra mounts redis-secret and rabbitmq-secret, and no Secret
# manifest exists anywhere in Git. On Minikube bootstrap.sh creates them
# locally; on EKS they can only come from ESO. Nothing applied eso.yaml before,
# so the mounts had no object to bind to and both pods sat in
# ContainerCreating while every Argo Application reported Synced.
# namespace:name, because they are not all in one namespace. redis-secret and
# rabbitmq-secret are in `infra` for the database pods; backend-secret is in
# `elastiflix` because that is where the backend's volume mounts it, and ESO
# writes a Secret into the namespace of its ExternalSecret.
#
# backend-secret was the missing one until 2026-12-14. Because the deployment
# mounts it with `optional: true`, its absence never blocked scheduling - the pod
# started, found no password file, built a credential-less redis URL, and
# crash-looped on NOAUTH while every Application reported Synced. Waiting for it
# here turns that into an immediate, named failure.
say "Waiting for redis-secret, rabbitmq-secret and backend-secret (up to 5 minutes)"
for pair in infra:redis-secret infra:rabbitmq-secret elastiflix:backend-secret; do
  ns=${pair%%:*}
  secret=${pair##*:}
  for attempt in $(seq 1 30); do
    if kubectl -n "$ns" get secret "$secret" >/dev/null 2>&1; then
      ok "$secret ($ns)"
      break
    fi
    if [ "$attempt" -eq 30 ]; then
      die "secret $secret did not appear in $ns. Check:
       kubectl -n external-secrets get pods
       kubectl -n $ns describe externalsecret $secret"
    fi
    sleep 10
  done
done

# ---------------------------------------------------------------------------
# Alertmanager needs two Secrets that the chart deliberately does not create
# ---------------------------------------------------------------------------
# kubernetes/argocd-monitoring.yaml sets `useExistingSecret: true` with
# `configSecret: alertmanager-config`, and mounts `alertmanager-smtp` as a volume.
# The chart therefore creates neither. Nothing ran scripts/alertmanager-smtp.sh
# on a fresh EKS build, so Alertmanager always failed with:
#
#   Warning FailedMount  MountVolume.SetUp failed for volume
#   "secret-alertmanager-smtp": secret "alertmanager-smtp" not found
#
# and the `monitoring` Application reported Degraded while every other one was
# Healthy. This applies the Secrets before the Application that consumes them.
#
# Personal SMTP details stay out of the repository: they arrive through the
# environment, and when none is given this points at the in-cluster Mailpit
# inbox, which accepts unauthenticated mail on 1025 and needs no account. View it
# with: kubectl -n monitoring port-forward svc/mailpit 8025:8025
#
# Mailpit is the default because the alternative - a fresh build where alerts are
# silently dropped - is worse than alerts landing in a mailbox inside the cluster.
if [ -z "${ALERTMANAGER_SMTP_HOST:-}" ]; then
  say "No ALERTMANAGER_SMTP_HOST set - pointing Alertmanager at the in-cluster Mailpit inbox"
  export ALERTMANAGER_SMTP_HOST="mailpit.monitoring.svc.cluster.local:1025"
  export ALERTMANAGER_SMTP_FROM="alertmanager@elastiflix.local"
  export ALERTMANAGER_SMTP_TO="sre@elastiflix.local"
  export ALERTMANAGER_SMTP_REQUIRE_TLS=false
else
  say "Creating Alertmanager Secrets for the relay in ALERTMANAGER_SMTP_HOST"
fi
./scripts/alertmanager-smtp.sh >/dev/null
ok "alertmanager-config, alertmanager-smtp"

say "Installing metrics-server $METRICS_SERVER_VERSION"
# Pinned to a release URL, not `releases/latest`: the same script installed
# different software on different days before the chart versions above were
# pinned, and this manifest is no different.
if kubectl -n kube-system get deployment metrics-server >/dev/null 2>&1; then
  ok "metrics-server already present"
else
  kubectl apply -f "$METRICS_SERVER_URL" >/dev/null
  # The APIService is registered immediately but stays unavailable until the pod
  # is Ready, and `kubectl top` fails with the same message either way. Wait for
  # the Deployment rather than reporting success on the apply.
  if kubectl -n kube-system rollout status deployment metrics-server --timeout=180s >/dev/null 2>&1; then
    ok "metrics-server"
  else
    die "metrics-server did not become ready. Check:
       kubectl -n kube-system get pods -l k8s-app=metrics-server
       kubectl -n kube-system logs -l k8s-app=metrics-server --tail=30"
  fi
fi

say "Applying the remaining Applications"
for app in \
  argocd-app.yaml \
  argocd-infra.yaml \
  argocd-elk.yaml \
  argocd-monitoring.yaml \
  argocd-monitoring-objects.yaml
do
  kubectl apply -f "kubernetes/$app" >/dev/null
  ok "$app"
done

# `monitoring-objects` syncs ServiceMonitors and PrometheusRules, which live in
# monitoring.coreos.com. That API group only exists once the kube-prometheus-stack
# release has installed its CRDs, and Argo CD may register this Application
# before that happens. The symptom is not an error anyone reads - the Application
# reports Missing / "Sync failed" once and then sits there for up to the default
# 3-minute reconciliation interval. On 2026-12-13 it stayed Missing until the
# cluster was destroyed, because skipCrds meant the CRDs were never installed at
# all; now that the flag is gone it only needs to wait for them.
say "Waiting for the monitoring.coreos.com CRDs"
for attempt in $(seq 1 60); do
  crd_count=$(kubectl get crd -o name 2>/dev/null | grep -c 'monitoring\.coreos\.com' || true)
  if [ "${crd_count:-0}" -ge 10 ]; then
    ok "monitoring CRDs ($crd_count)"
    break
  fi
  if [ "$attempt" -eq 60 ]; then
    die "monitoring.coreos.com CRDs never appeared (found ${crd_count:-0}, want 10).
       monitoring-objects cannot sync without them and will report Missing.
       Check the Helm release:
       kubectl -n argocd get application monitoring -o yaml | grep -A10 status"
  fi
  sleep 10
done
# Ask Argo CD to re-evaluate now rather than at the next reconcile.
kubectl -n argocd patch application monitoring-objects --type=merge \
  -p '{"operation":{"sync":{}}}' >/dev/null 2>&1 || true
ok "monitoring-objects refresh requested"

# ---------------------------------------------------------------------------
# Wait for the workload tier to actually run
# ---------------------------------------------------------------------------
# `Synced` is not `Healthy` and neither is `Running`. This step exists because
# on 2026-12-13 every Application reported Synced and no stateful workload ever
# started, and nothing in this script noticed. It repaired the cluster only if a
# pod happened to be caught later, by hand, which it was not.
#
# This waits for the pods. It does not create anything and it cannot fix a
# missing StorageClass - that is asserted above, before the Applications exist.
say "Waiting for the stateful tier (up to 10 minutes)"
for check in \
  "infra:app=redis:redis" \
  "infra:app=rabbitmq:rabbitmq" \
  "elastic-stack:app=elasticsearch:elasticsearch"
do
  ns=${check%%:*}
  rest=${check#*:}
  selector=${rest%%:*}
  label=${rest#*:}
  ready=""
  for attempt in $(seq 1 60); do
    ready=$(kubectl -n "$ns" get pods -l "$selector" \
      -o jsonpath='{range .items[*]}{.status.conditions[?(@.type=="Ready")].status}{"\n"}{end}' 2>/dev/null \
      | grep -c '^True$' || true)
    if [ "${ready:-0}" -ge 1 ]; then
      break
    fi
    if [ "$attempt" -eq 60 ]; then
      printf '\n'
      kubectl -n "$ns" get pods -l "$selector" || true
      kubectl -n "$ns" get pvc || true
      die "$label was not Ready after 10 minutes.
       Read the event on its claim before reading anything else:
       kubectl -n $ns describe pvc | sed -n '/Events:/,\$p'"
    fi
    sleep 10
  done
  ok "$label Ready"
done

# Elasticsearch answering means the frontend's search path has a backend behind
# it. The rollout of the backend Deployment follows on its own once Redis is up;
# its CrashLoopBackOff backoff can be up to 5 minutes, so it is restarted here
# rather than waited out.
say "Restarting backend now that its dependencies are up"
kubectl -n elastiflix rollout restart deployment backend >/dev/null 2>&1 || true
if kubectl -n elastiflix rollout status deployment backend --timeout=180s >/dev/null; then
  ok "backend"
else
  die "backend did not become ready. Check:
       kubectl -n elastiflix logs deployment/backend --tail=50
       kubectl -n infra get externalsecret"
fi

say "Waiting for the remaining pods (up to 5 minutes)"
for attempt in $(seq 1 30); do
  unhappy=$(kubectl get pods -A --no-headers 2>/dev/null \
    | awk '$4 != "Running" && $4 != "Completed" && $4 != "Succeeded"' \
    | grep -v 'kube-system' || true)
  if [ -z "$unhappy" ]; then
    ok "all application pods Running"
    break
  fi
  if [ "$attempt" -eq 30 ]; then
    printf '\n'
    printf '%s\n' "$unhappy"
    die "pods above never reached Running. Describe the first one:
       kubectl -n <namespace> describe pod <name> | sed -n '/Events:/,\$p'"
  fi
  sleep 10
done

say "Waiting for Argo CD to report Healthy (from the live cluster, not Git)"
# SelfHeal will revert a kubectl patch, and Health is derived from the live
# pods, so this converges on its own once the pods are Running. The refresh
# only saves waiting for the next reconcile.
for app in elastiflix infra-databases elastic-stack; do
  kubectl -n argocd patch application "$app" --type=merge \
    -p '{"operation":{"sync":{}}}' >/dev/null 2>&1 || true
done
for attempt in $(seq 1 36); do
  unhealthy=$(kubectl -n argocd get applications \
    -o jsonpath='{range .items[*]}{.metadata.name}={.status.health.status}{"\n"}{end}' 2>/dev/null \
    | grep -v '=Healthy$' | grep -v '=Missing$' || true)
  if [ -z "$unhealthy" ]; then
    ok "elastiflix, infra-databases, elastic-stack all Healthy"
    break
  fi
  if [ "$attempt" -eq 36 ]; then
    printf '\n'
    kubectl -n argocd get applications || true
    die "Applications still not Healthy after 6 minutes. Argo CD reports the
       resource; the cause is in its events:
       kubectl -n argocd get application \${APP} \\
         -o jsonpath='{range .status.resources[*]}{.kind}/{.name} {.health.status}{\"\\n\"}{end}' \\
         | grep -v Healthy"
  fi
  sleep 10
done

# The Ingress is deliberately last, and now genuinely last: the AWS Load
# Balancer Controller turns it into a real ALB that bills from the moment it
# exists, so it is created only after the thing behind it is known to work.
# Before this change it was created after the Applications were merely
# registered, which on 2026-12-13 meant paying for an ALB in front of a
# frontend whose search backend did not exist.
say "Applying the ingress Application (this creates the billable ALB)"
kubectl apply -f kubernetes/argocd-ingress.yaml >/dev/null
ok "argocd-ingress.yaml"

# ---------------------------------------------------------------------------
# Report, do not assume
# ---------------------------------------------------------------------------
say "Applications"
kubectl -n argocd get applications -o wide || true

printf '\n\033[32mBootstrap complete.\033[0m\n\n'
printf 'Next:\n'
printf '  kubectl -n argocd get applications        # expect 6 Synced/Healthy\n'
printf '  ./scripts/verify-deployment.sh            # end-to-end verification\n'
printf '\n'
printf 'Before you close the laptop, tear down: docs/runbooks/eks-day.md phase 7.\n'
