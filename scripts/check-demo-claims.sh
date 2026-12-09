#!/usr/bin/env bash
# Verifies the claims DEMO.md makes, against the running cluster.
# Read-only except for one deliberate burst of searches (see section 3).
#
#   bash /tmp/dc/check.sh
#
# Exit 0 = every claim holds and the demo can be given from this state.
set -uo pipefail
pass=0; bad=0
chk() { # chk "label" "expected-regex" "actual"
  if printf '%s' "$3" | grep -qE "$2"; then
    printf '  OK    %-44s %s\n' "$1" "$(printf '%s' "$3" | head -1)"; pass=$((pass+1))
  else
    printf '  WRONG %-44s got: %s\n' "$1" "$(printf '%s' "$3" | head -1)"; bad=$((bad+1))
  fi
}

echo "--- section 0: the ingress answers on port 80 ---"
# A bare 200 is not proof the cluster answered: IIS ships with Windows, holds
# port 80, and serves its own 200 page. The body must be the app.
ingress_body=$(curl -s --max-time 5 -H 'Host: elastiflix.local' http://127.0.0.1/ 2>/dev/null)
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 \
        -H 'Host: elastiflix.local' http://127.0.0.1/ 2>/dev/null)
if printf '%s' "$ingress_body" | grep -qi 'Internet Information Services'; then
  chk "ingress answers" '^200$' "IIS not ingress"
elif printf '%s' "$ingress_body" | grep -q 'Elastiflix'; then
  chk "ingress answers" '^200$' "${code:-000}"
else
  chk "ingress answers" '^200$' "${code:-000} wrong body"
fi

echo "--- section 3: Elasticsearch is green, catalogue is 6,959 ---"
espod=$(kubectl -n elastic-stack get pods -l app=elasticsearch \
        -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)
es=$(kubectl -n elastic-stack exec "$espod" -- \
       sh -c "curl -s --max-time 10 'http://localhost:9200/_cluster/health'" 2>/dev/null)
chk "cluster health green" '"status":"green"' "$es"
cnt=$(kubectl -n elastic-stack exec "$espod" -- \
        sh -c "curl -s --max-time 10 'http://localhost:9200/elastiflix-movies/_count'" 2>/dev/null)
chk "catalogue 6,959 documents" '"count":6959' "$cnt"

echo "--- section 5: six Applications, five elastiflix + one monitoring-stack ---"
apps=$(kubectl -n argocd get applications --no-headers \
       -o custom-columns=NAME:.metadata.name,PROJ:.spec.project,SYNC:.status.sync.status,HEALTH:.status.health.status 2>/dev/null)
printf '%s\n' "$apps" | sed 's/^/      /'
chk "six Applications" '^6$' "$(printf '%s\n' "$apps" | grep -c .)"
chk "five in project elastiflix" '^5$' "$(printf '%s\n' "$apps" | awk '$2=="elastiflix"' | grep -c .)"
chk "one in monitoring-stack" '^1$' "$(printf '%s\n' "$apps" | awk '$2=="monitoring-stack"' | grep -c .)"
# DEMO.md section 5 claims "six Applications, all Synced and Healthy". Argo CD
# self-heals this Application back to the digest pinned in Git, so a cluster
# bootstrapped with locally built tags returns to the published images once a
# sync completes - and the summary below is where that is visible.
chk "six Synced" '^6$' "$(printf '%s\n' "$apps" | awk '$3=="Synced"' | grep -c .)"
chk "six Healthy" '^6$' "$(printf '%s\n' "$apps" | awk '$4=="Healthy"' | grep -c .)"

imgs=$(kubectl -n argocd get application elastiflix \
        -o jsonpath='{.status.summary.images}' 2>/dev/null)
case "$imgs" in
  *"@sha256:"*) echo "      running Git-pinned digests - Argo self-healed away any local tag" ;;
  "")           echo "      no images reported" ;;
  *)            echo "      running $imgs" ;;
esac

echo "--- section 5: the canary is Healthy ---"
can=$(kubectl -n elastiflix get rollout frontend -o jsonpath='{.status.phase}' 2>/dev/null)
chk "frontend Rollout Healthy" '^Healthy$' "$can"

echo "--- section 1: the two routes DEMO says return 500 are SKIPped ---"
# The verifier colourises PASS/SKIP with ANSI escapes, so the status word and
# the check name are not separated by plain spaces. Matching the literal
# "SKIP  POST" returned zero on a working cluster and reported a false failure.
skips=$(./scripts/verify-deployment.sh 2>/dev/null \
        | grep -c 'SKIP.*POST /api/\(rerank\|hybrid\)/search')
chk "verifier skips rerank + hybrid" '^2$' "$skips"

echo "--- section 3: traffic raises requests/5m off zero ---"
echo "      (this sends real searches; ~90s including the wait)"
kubectl -n elastiflix port-forward svc/backend 17700:17700 >/dev/null 2>&1 &
pf=$!
sleep 3
API=http://localhost:17700/api/search ./generate-traffic.sh >/dev/null 2>&1
kill "$pf" 2>/dev/null
sleep 70   # one scrape plus one rule evaluation
rate=$(kubectl -n monitoring get --raw \
  "/api/v1/namespaces/monitoring/services/http:monitoring-kube-prometheus-prometheus:9090/proxy/api/v1/query?query=elastiflix%3Arequests%3Arate5m" 2>/dev/null \
  | sed -n 's/.*"value":\[[^,]*,"\([0-9.e+-]*\)".*/\1/p')
chk "requests/5m above zero" '^(0\.0*[1-9]|[1-9])' "${rate:-0}"

echo
if [ "$bad" -eq 0 ]; then
  echo "All $pass claims hold. This cluster can carry the demo."
else
  echo "$bad of $((pass+bad)) claims do not hold. Do not demo from this state."
fi
exit $((bad > 0))
