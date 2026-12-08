#!/usr/bin/env bash
# Compare an Argo CD Application's live spec against the file in Git.
#
# Why this exists: on 2026-12-07 and again on 2026-12-08, a change to
# kubernetes/argocd-monitoring.yaml sat on main while the cluster kept running
# the previous Application spec. Argo CD reported Synced/Healthy throughout,
# because it compares the cluster against the Application object it can see -
# not against the file in Git. Nothing in the repository applied Application
# objects after bootstrap, so a merged change to one had no effect until someone
# ran `kubectl apply` by hand.
#
# This compares the two copies of the Helm values block, which is where the
# drift actually bit. Application objects with no Helm values carry no such
# risk and are reported separately rather than silently skipped.
#
# Read-only: it never applies anything.
#
# Usage: scripts/check-application-drift.sh [--verbose]
# Exit:  0 no drift, 1 drift found, 2 cannot evaluate.
set -uo pipefail

VERBOSE=0
case "${1:-}" in
  --verbose|-v) VERBOSE=1 ;;
  "") ;;
  *) echo "unknown argument: $1" >&2; exit 2 ;;
esac

NS_ARGOCD="${NS_ARGOCD:-argocd}"
# The repository root, so the script works from any working directory.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found" >&2; exit 2
fi
if ! kubectl -n "$NS_ARGOCD" get applications >/dev/null 2>&1; then
  echo "cannot read Applications in namespace $NS_ARGOCD" >&2; exit 2
fi

# normalise: strip leading indentation common to all lines and trailing blanks.
# The live object stores the YAML block scalar without its indentation; the file
# has it. Comparing raw text would report drift on every Application forever.
normalise() {
  sed -e 's/[[:space:]]*$//' -e '/^$/d' \
    | awk 'NR==1 { match($0, /^ */); n = RLENGTH } { print substr($0, n+1) }'
}

# Extract the block scalar that follows `values: |` from a manifest file.
file_values() {
  awk '
    /^[[:space:]]*values:[[:space:]]*\|/ { inside = 1; match($0, /^ */); base = RLENGTH; next }
    inside {
      match($0, /^ */); ind = RLENGTH
      if ($0 ~ /^[[:space:]]*$/) { print ""; next }
      if (ind <= base) exit
      print
    }
  ' "$1"
}

drift=0
checked=0
skipped=0

for f in "$REPO_ROOT"/kubernetes/argocd-*.yaml; do
  name=$(awk '/^kind: Application$/{k=1} k && /^  name:/{print $2; exit}' "$f")
  [[ -z "$name" ]] && continue

  if ! grep -q '^[[:space:]]*values:[[:space:]]*|' "$f"; then
    skipped=$((skipped + 1))
    [[ "$VERBOSE" -eq 1 ]] && echo "  skip  $name (no Helm values in the manifest)"
    continue
  fi

  checked=$((checked + 1))
  if ! kubectl -n "$NS_ARGOCD" get application "$name" >/dev/null 2>&1; then
    echo "  FAIL  $name  not present in the cluster (the manifest is inert)"
    drift=1
    continue
  fi

  want=$(file_values "$f" | normalise)
  got=$(kubectl -n "$NS_ARGOCD" get application "$name" \
        -o jsonpath='{.spec.source.helm.values}' 2>/dev/null | normalise)

  if [[ -z "$want" ]]; then
    echo "  SKIP  $name  could not read the values block from $f"
    continue
  fi

  if [[ "$want" = "$got" ]]; then
    echo "  PASS  $name  live spec matches $(basename "$f")"
  else
    echo "  FAIL  $name  live spec differs from $(basename "$f")"
    drift=1
    if [[ "$VERBOSE" -eq 1 ]]; then
      # A unified diff shows which keys moved, without dumping the whole block.
      diff -u <(printf '%s\n' "$want") <(printf '%s\n' "$got") \
        | sed -e '1,2d' -e 's/^/        /' | head -40
    fi
  fi
done

echo ""
if [[ "$drift" -eq 0 ]]; then
  echo "No drift: ${checked} Application(s) with Helm values match the repository."
  [[ "$skipped" -gt 0 ]] && echo "${skipped} Application(s) carry no Helm values and were not compared."
  echo "If a manifest has already been applied, re-apply it with:"
  echo "  kubectl apply -f kubernetes/<file>"
  exit 0
fi

echo "Drift found. The cluster is running an Application spec older than the repository."
echo "Apply the file to bring the live object up to date, then let Argo CD reconcile:"
echo "  kubectl apply -f kubernetes/<file>"
exit 1
