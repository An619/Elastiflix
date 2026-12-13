#!/usr/bin/env bash
# Pre-flight check for the EKS day.
#
# Run this before `terraform apply`. Everything it checks costs nothing; the
# things it prevents cost money. A missing `ansible-playbook` discovered after
# `terraform apply` has already built a VPC, a NAT gateway and an EKS control
# plane is a 35-minute wait and a billable cluster you cannot bootstrap.
#
# Usage:
#   ./scripts/check-eks-prereqs.sh
#
# Exit codes: 0 everything present, 1 something is missing.

set -uo pipefail

FAIL=0
WARN=0

pass() { printf '  \033[32mOK\033[0m    %s\n' "$1"; }
warn() { printf '  \033[33mWARN\033[0m  %s\n' "$1"; WARN=$((WARN + 1)); }
fail() { printf '  \033[31mFAIL\033[0m  %s\n' "$1"; FAIL=$((FAIL + 1)); }

echo "EKS prerequisites"
echo "-----------------"

# --- Terraform -------------------------------------------------------------
if command -v terraform >/dev/null 2>&1; then
  TF_VERSION=$(terraform version -json 2>/dev/null | sed -n 's/.*"terraform_version":"\([^"]*\)".*/\1/p')
  [ -z "$TF_VERSION" ] && TF_VERSION=$(terraform version | head -1 | sed 's/Terraform v//')
  # providers.tf requires >= 1.5.0
  if [ "$(printf '%s\n1.5.0\n' "$TF_VERSION" | sort -V | head -1)" = "1.5.0" ]; then
    pass "terraform $TF_VERSION"
  else
    fail "terraform $TF_VERSION is older than the required 1.5.0"
  fi
else
  fail "terraform not on PATH"
fi

# --- AWS CLI ---------------------------------------------------------------
if command -v aws >/dev/null 2>&1; then
  pass "aws $(aws --version 2>&1 | awk '{print $1}' | cut -d/ -f2)"
  if aws sts get-caller-identity >/dev/null 2>&1; then
    ACCOUNT=$(aws sts get-caller-identity --query Account --output text 2>/dev/null)
    pass "AWS credentials work (account $ACCOUNT)"
  else
    fail "AWS credentials do not work - run: aws sts get-caller-identity"
  fi
else
  fail "aws CLI not on PATH"
fi

# --- kubectl ---------------------------------------------------------------
if command -v kubectl >/dev/null 2>&1; then
  pass "kubectl $(kubectl version --client -o json 2>/dev/null | sed -n 's/.*"gitVersion": *"v\([^"]*\)".*/\1/p' | head -1)"
else
  fail "kubectl not on PATH"
fi

# --- Helm ------------------------------------------------------------------
# The playbook pins chart versions written for Helm 3. Helm 4 installs them but
# changes what --wait does (kstatus waits on custom resources too), so a v4
# client may time out on charts that installed cleanly under Helm 3. Not a
# blocker - a known risk to expect.
if command -v helm >/dev/null 2>&1; then
  HELM_VERSION=$(helm version --short 2>/dev/null | sed 's/^v//')
  case "$HELM_VERSION" in
    4.*) warn "helm $HELM_VERSION - playbook is written for Helm 3; Helm 4's --wait also waits on custom resources, so a chart install may hit its 10m timeout" ;;
    *)   pass "helm $HELM_VERSION" ;;
  esac
else
  fail "helm not on PATH"
fi

# --- Ansible ---------------------------------------------------------------
# This is the one that is genuinely absent on Windows: Ansible cannot run as a
# control node on Windows, with or without Git Bash. WSL is the supported route.
if command -v ansible-playbook >/dev/null 2>&1; then
  pass "ansible-playbook $(ansible-playbook --version 2>/dev/null | head -1 | awk '{print $2}')"
else
  fail "ansible-playbook not on PATH - see the note below"
fi

# --- Network reachability --------------------------------------------------
# These fail fast and for free. A blocked Helm repo surfaces 20 minutes into
# the bootstrap as a chart that will not download.
for url in \
  https://argoproj.github.io/argo-helm \
  https://charts.external-secrets.io \
  https://aws.github.io/eks-charts \
  https://falcosecurity.github.io/charts \
  https://kubernetes.github.io/ingress-nginx
do
  if curl -fsS -o /dev/null --max-time 10 "$url/index.yaml" 2>/dev/null; then
    pass "reachable: $url"
  else
    warn "cannot reach $url/index.yaml"
  fi
done

# --- Public IP -------------------------------------------------------------
# Needed for cluster_endpoint_public_access_cidrs. A stale value locks you out
# of the cluster you just built, and the fix is an apply that changes an
# endpoint you cannot reach.
PUBLIC_IP=$(curl -fsS --max-time 10 https://checkip.amazonaws.com 2>/dev/null | tr -d '\r\n')
if [ -n "$PUBLIC_IP" ]; then
  pass "public IP $PUBLIC_IP - set cluster_endpoint_public_access_cidrs = [\"$PUBLIC_IP/32\"]"
else
  warn "could not determine public IP (needed for the endpoint allowlist)"
fi

echo
if [ "$FAIL" -gt 0 ]; then
  echo "$FAIL check(s) failed. Fix these before terraform apply."
  echo
  printf '%s\n' \
    "If ansible-playbook is the only failure, you are on Windows and Ansible" \
    "cannot run there as a control node. Two options:" \
    "" \
    "  1. Install WSL and run the playbook inside it:" \
    "       wsl --install -d Ubuntu        # then, inside WSL:" \
    "       sudo apt-get update && sudo apt-get install -y python3-pip" \
    "       pip3 install --user ansible-core==2.17.7" \
    "     You will also need kubectl, helm and aws inside WSL - it does not" \
    "     see the Windows binaries." \
    "" \
    "  2. Skip Ansible and run scripts/bootstrap-eks.sh instead, which needs" \
    "     nothing beyond the tools this script already passed."
  exit 1
fi

if [ "$WARN" -gt 0 ]; then
  echo "$WARN warning(s). Nothing blocking."
else
  echo "All checks passed. terraform apply is safe to run."
fi
exit 0
