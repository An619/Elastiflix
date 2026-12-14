"""Tests for scripts/verify-deployment.sh.

The verifier is a security and correctness gate: it decides whether a deployment
"works". A verifier that always says PASS is worse than none, so these tests
drive it against a stubbed kubectl and assert both directions of every verdict:
it must report success for a healthy cluster and failure for a broken one.

`kubectl` is replaced by a generated shell stub, so no cluster is required.
The stub answers the exact invocations the script makes; if the script changes
its command shape, the stub stops matching and the tests fail loudly rather than
silently passing.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "verify-deployment.sh"

# A stub kubectl. FAKE_MODE selects healthy vs broken behaviour. Each branch
# mirrors one command the verifier issues.
# Stands in for `curl` so section 6's reachability check is deterministic.
#   FAKE_INGRESS_CODE=000  -> nothing listening (the Windows NodePort case)
#   FAKE_INGRESS_CODE=404  -> reached the controller, no matching rule
# The stub used to print the status code and nothing else, so it could answer
# "what code came back" but never "which server answered". A real curl honours
# -w and writes the body to stdout; both are needed now that section 6 reads
# the page, because IIS on port 80 returns a perfectly good 200.
#   FAKE_INGRESS_BODY=iis   -> Microsoft's placeholder page
#   FAKE_INGRESS_BODY=app   -> the app (the default, matching a working cluster)
CURL_STUB = r"""#!/usr/bin/env bash
code="${FAKE_INGRESS_CODE:-200}"
fmt=""
for a in "$@"; do
  prev="$cur"; cur="$a"
  [ "$prev" = "-w" ] && fmt="$a"
done
# ${VAR-default}, not ${VAR:-default}: an empty body is a case under test
# (a 200 from something that is neither IIS nor the app), so it must not fall
# back to the working-cluster default.
case "${FAKE_INGRESS_BODY-app}" in
  iis) body='<html><head><title>IIS Windows</title></head><body>Internet Information Services</body></html>' ;;
  "")  body='' ;;
  *)   body='<html><head><title>Elastiflix</title></head><body><div id="root"></div></body></html>' ;;
esac
if [ -n "$fmt" ]; then
  printf '%s' "${fmt//%\{http_code\}/$code}"
else
  printf '%s' "$body"
fi
exit 0
"""

KUBECTL_STUB = r"""#!/usr/bin/env bash
mode="${FAKE_MODE:-healthy}"
args="$*"

case "$args" in
  "cluster-info") exit 0 ;;
  # FAKE_CONTEXT lets a test choose the context name. Section 6 branches on
  # whether it contains "eks", so a hardcoded "fake-context" made the EKS path
  # untestable - which is how a skip guarded by a condition that was never true
  # reached main.
  "config current-context") echo "${FAKE_CONTEXT:-fake-context}"; exit 0 ;;
esac

[[ "$args" == *"get namespace"* ]] && exit 0
[[ "$args" == *"get deployment argocd-server"* ]] && exit 0
[[ "$args" == *"get deployment argo-rollouts"* ]] && exit 0
if [[ "$args" == *"get ds aws-node"* ]]; then
  case "$args" in
    *".spec.template.spec.containers"*) echo "${FAKE_CNI_CONTAINERS-aws-node aws-eks-nodeagent}" ;;
    *".status.numberReady"*) echo "${FAKE_CNI_READY-2/2}" ;;
  esac
  exit 0
fi
if [[ "$args" == *"get ds calico-node"* ]]; then
  echo "${FAKE_CNI_CALICO_READY-1/1}"; exit 0
fi

if [[ "$args" == *"--field-selector=status.phase=Running -o name"* ]]; then
  if [ "$mode" = "broken" ] && [[ "$args" == *"app=logstash"* ]]; then exit 0; fi
  echo "pod/x"; exit 0
fi

if [[ "$args" == *"get endpoints backend"* ]]; then
  [ "$mode" = "broken" ] && exit 0
  echo "10.1.2.3"; exit 0
fi
[[ "$args" == *"get endpoints frontend"* ]] && { echo "10.1.2.4"; exit 0; }

if [[ "$args" == *"localhost:9200/_cluster/health"* ]]; then
  [ "$mode" = "broken" ] && { echo '{}'; exit 0; }
  echo '{"status":"green"}'; exit 0
fi
if [[ "$args" == *"localhost:9200/elastiflix-movies/_count"* ]]; then
  if [ "$mode" = "broken" ]; then echo '{"count":0}'; else echo '{"count":6959}'; fi
  exit 0
fi
[[ "$args" == *"_source=user_score"* ]] && { echo '"user_score"'; exit 0; }

[[ "$args" == *"localhost:17700/healthz"* ]] && { echo "OK"; exit 0; }
if [[ "$args" == *"localhost:17700/api/search"* ]]; then
  if [ "$mode" = "broken" ]; then echo '{"totalResults":0,"results":[]}'
  else echo '{"totalResults":6,"results":[{"title":{"raw":"The Matrix Revolutions"},"_meta":{"rawHit":{}}},{"title":{"raw":"The Animatrix"},"_meta":{"rawHit":{}}}]}'; fi
  exit 0
fi
if [[ "$args" == *"localhost:17700/api/"* ]]; then
  [ "$mode" = "broken" ] && { echo "  HTTP/1.1 500 Oops"; exit 0; }
  # FAKE_SEARCH_CODE lets a test make one mode answer 500 while the rest are
  # healthy - the case the old branch waved through as a SKIP.
  echo "  HTTP/1.1 ${FAKE_SEARCH_CODE:-200} OK"; exit 0
fi
# What Elasticsearch says it has deployed. Empty by default: the cluster this
# suite describes has no inference endpoint, which is why rerank and hybrid
# answer 500.
if [[ "$args" == *"_inference/sparse_embedding,rerank"* ]]; then
  for id in ${FAKE_INFER:-}; do echo "\"$id\""; done
  exit 0
fi
[[ "$args" == *"localhost:17700/metrics"* ]] && { echo "# HELP elastiflix_http_responses_total"; exit 0; }

if [[ "$args" == *"127.0.0.1:8080/api/search"* ]]; then
  if [ "$mode" = "broken" ]; then echo "  HTTP/1.1 502 Bad Gateway"; else echo "  HTTP/1.1 200 OK"; fi
  exit 0
fi
[[ "$args" == *"127.0.0.1:8080/"* ]] && { echo "<!DOCTYPE html><html><body><div></div></body></html>"; exit 0; }

[[ "$args" == *"get ingress app-ingress"* ]] && { echo "192.168.49.2"; exit 0; }

# The controller's service type decides whether `minikube tunnel` can forward
# it at all: the addon installs a NodePort service, and the tunnel only
# forwards LoadBalancer services. Section 6 reads this to explain itself.
if [[ "$args" == *"get svc ingress-nginx-controller"* ]]; then
  echo "${FAKE_INGRESS_SVC_TYPE:-LoadBalancer}"; exit 0
fi

# The Prometheus diagnosis asks two questions before trusting a timeout:
# does the Service expose a port named http, and does it have endpoints?
if [[ "$args" == *"get svc monitoring-kube-prometheus-prometheus"* ]]; then
  echo "${FAKE_PROM_PORTS-http}"; exit 0
fi
if [[ "$args" == *"get endpoints monitoring-kube-prometheus-prometheus"* ]]; then
  # ${VAR-default}, not ${VAR:-default}: an EMPTY endpoint list is the
# case under test and must not fall back to the working default.
  echo "${FAKE_PROM_ENDPOINTS-10.0.2.166}"; exit 0
fi

if [[ "$args" == *"get --raw"*"up%7Bjob"* ]]; then
  if [ "${FAKE_PROM:-ok}" = "timeout" ]; then
    echo 'Error from server (ServiceUnavailable): error trying to reach service: dial tcp 10.0.2.166:9090: connection timed out' >&2
    exit 1
  fi
  if [ "$mode" = "broken" ]; then echo '{"data":{"result":[]}}'
  else echo '{"data":{"result":[{"value":[1,"1"]}]}}'; fi
  exit 0
fi
# The counter. It exists whenever the scrape works, independently of whether the
# recording rule has anything to say about it - that is the distinction the check
# now draws, so the stub has to be able to draw it too.
if [[ "$args" == *"get --raw"*"elastiflix_http_responses_total"* ]]; then
  if [ "${FAKE_PROM:-ok}" = "timeout" ]; then
    echo 'Error from server (ServiceUnavailable): error trying to reach service: dial tcp 10.0.2.166:9090: connection timed out' >&2
    exit 1
  fi
  if [ "$mode" = "broken" ]; then echo '{"data":{"result":[]}}'
  elif [ "$mode" = "no-counter" ]; then echo '{"data":{"result":[]}}'
  else echo '{"data":{"result":[{"metric":{"__name__":"elastiflix_http_responses_total"},"value":[1,"3"]}]}}'; fi
  exit 0
fi
if [[ "$args" == *"get --raw"*"elastiflix%3Arequests"* ]]; then
  # Three shapes, because the check distinguishes them:
  #   broken    - no series at all: the recording rule produces nothing (FAIL)
  #   idle      - series present with value 0: no traffic in the window (SKIP)
  #   otherwise - traffic in the window (PASS)
  if [ "$mode" = "broken" ]; then echo '{"data":{"result":[]}}'
  elif [ "${FAKE_SLO:-}" = "null" ]; then echo '{"data":{"result":[]}}'
  elif [ "${FAKE_SLO:-}" = "idle" ]; then
    echo '{"data":{"result":[{"metric":{"__name__":"elastiflix:requests:rate5m"},"value":[1,"0"]}]}}'
  else echo '{"data":{"result":[{"metric":{"__name__":"elastiflix:requests:rate5m"},"value":[1,"0.42"]}]}}'; fi
  exit 0
fi

if [[ "$args" == *"dry-run=server"* ]]; then
  [ "$mode" = "broken" ] && { echo 'pod/verify-psa created'; exit 0; }
  echo 'Error from server (Forbidden): violates PodSecurity "restricted:latest"'; exit 1
fi

if [[ "$args" == *"/usr/local/bin/x"* ]]; then
  [ "$mode" = "broken" ] && { echo "0"; exit 0; }
  echo "1"; exit 0
fi
if [[ "$args" == *"CapEff"* ]]; then
  if [ "$mode" = "broken" ]; then echo "CapEff:	0000000000200000"; else echo "CapEff:	0000000000000000"; fi
  exit 0
fi
if [[ "$args" == *"kibana.elastic-stack"* ]]; then
  [ "$mode" = "broken" ] && { echo "0"; exit 0; }
  echo "1"; exit 0
fi

if [[ "$args" == *"get application"* ]]; then
  case "$args" in
    # The Application-spec drift check (verify-deployment.sh section 11) reads
    # the live Helm values and compares them with the file in the repository.
    # FAKE_APP_VALUES selects what the cluster returns:
    #   file   - the repository's own text, which is the no-drift case
    #   stale  - one key flipped, which is the drift that went unnoticed twice
    #   empty  - nothing, which must not be read as a match
    *".spec.source.helm.values"*)
      case "${FAKE_APP_VALUES:-file}" in
        file|stale)
          # Kubernetes stores a block scalar with its indentation stripped, so
          # the stub reproduces that rather than echoing the manifest verbatim.
          _vals=$(awk '/^[[:space:]]*values:[[:space:]]*\|/{i=1;match($0,/^ */);b=RLENGTH;next}
                        i{match($0,/^ */);if($0~/^[[:space:]]*$/)next;if(RLENGTH<=b)exit;print}' \
                    "$VERIFY_REPO_ROOT/kubernetes/argocd-monitoring.yaml" | sed 's/^        //')
          if [ "${FAKE_APP_VALUES}" = "stale" ]; then
            printf '%s\n' "$_vals" | sed 's/^  enabled: true$/  enabled: false/'
          else
            printf '%s\n' "$_vals"
          fi
          ;;
        *) : ;;
      esac
      exit 0 ;;
    # Empty = automated sync disabled, which is what bootstrap.sh step 9 does.
    # FAKE_AUTOSYNC=on simulates the post-bootstrap state where it is re-enabled.
    *".spec.syncPolicy.automated"*)
      [ "${FAKE_AUTOSYNC:-}" = "on" ] && echo "{}" || echo ""
      exit 0 ;;
    # OutOfSync but Healthy. FAKE_DRIFT_APP limits it to one Application: real
    # bootstrap drift is only `elastiflix`, because step 9 overrides only that
    # one. Drifting all five would be five separate faults, not one.
    *".status.sync.status"*)
      if [ "${FAKE_MODE:-healthy}" = "drift" ]; then
        if [ -z "${FAKE_DRIFT_APP:-}" ] || [[ "$args" == *"$FAKE_DRIFT_APP"* ]]; then
          echo "OutOfSync"
        else
          echo "Synced"
        fi
      elif [ "$mode" = "broken" ]; then echo "OutOfSync"; else echo "Synced"; fi; exit 0 ;;
    *".status.health.status"*)
      if [ "${FAKE_MODE:-healthy}" = "drift" ]; then echo "Healthy"
      elif [ "$mode" = "broken" ]; then echo "Progressing"; else echo "Healthy"; fi; exit 0 ;;
  esac
  echo "Synced"; exit 0
fi

[[ "$args" == *"metadata.name}"* ]] && { echo "pod-123"; exit 0; }
[[ "$args" == *"get pods -l app=frontend -o name"* ]] && { echo "pod/frontend-abc"; exit 0; }

exit 0
"""


class VerifyDeploymentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SCRIPT.exists():
            raise unittest.SkipTest("verify-deployment.sh not present")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.tmp)]))
        stub = self.tmp / "kubectl"
        stub.write_text(KUBECTL_STUB, encoding="utf-8")
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
        # Section 6 makes a real HTTP request, so point it at a stub `curl`
        # rather than whatever happens to be listening on the build machine.
        # Without this the suite passes on a laptop that runs an ingress on
        # port 80 and fails on a clean CI runner - the shape of test that
        # reports on the environment instead of the code.
        self.curl = self.tmp / "curl"
        self.curl.write_text(CURL_STUB, encoding="utf-8")
        self.curl.chmod(0o755)

        self.env = dict(os.environ,
                        PATH=f"{self.tmp}{os.pathsep}{os.environ['PATH']}",
                        VERIFY_REPO_ROOT=str(ROOT),
                        INGRESS_URL="http://elastiflix.local:60166/")

    def run_script(self, mode, *args):
        env = dict(self.env, FAKE_MODE=mode)
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            capture_output=True, text=True, env=env, timeout=120,
        )

    # --- the two directions that matter -------------------------------------

    def test_healthy_deployment_exits_zero(self):
        result = self.run_script("healthy")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Deployment is WORKING", result.stdout)
        self.assertNotIn("FAIL", result.stdout)

    def test_eks_checks_the_vpc_cni_network_policy_agent_not_calico(self):
        env = dict(self.env, FAKE_MODE="healthy",
                   FAKE_CONTEXT="arn:aws:eks:us-east-2:123456789012:cluster/test")
        result = subprocess.run(["bash", str(SCRIPT), "--json"], capture_output=True,
                                text=True, env=env, timeout=120)
        payload = json.loads(result.stdout)
        check = next(c for c in payload["checks"] if "NetworkPolicy agent" in c["name"])
        self.assertEqual(check["status"], "PASS", check)
        self.assertIn("AWS VPC CNI", check["name"])
        self.assertIn("aws-eks-nodeagent", check["evidence"])

    def test_eks_missing_vpc_cni_policy_agent_fails(self):
        env = dict(self.env, FAKE_MODE="healthy",
                   FAKE_CONTEXT="arn:aws:eks:us-east-2:123456789012:cluster/test",
                   FAKE_CNI_CONTAINERS="aws-node")
        result = subprocess.run(["bash", str(SCRIPT), "--json"], capture_output=True,
                                text=True, env=env, timeout=120)
        payload = json.loads(result.stdout)
        check = next(c for c in payload["checks"] if "NetworkPolicy agent" in c["name"])
        self.assertEqual(check["status"], "FAIL", check)
        self.assertNotEqual(result.returncode, 0)

    def test_missing_calico_daemonset_is_not_a_pass(self):
        env = dict(self.env, FAKE_MODE="healthy", FAKE_CONTEXT="minikube",
                   FAKE_CNI_CALICO_READY="0/1")
        result = subprocess.run(["bash", str(SCRIPT), "--json"], capture_output=True,
                                text=True, env=env, timeout=120)
        payload = json.loads(result.stdout)
        check = next(c for c in payload["checks"] if "Calico NetworkPolicy agent" in c["name"])
        self.assertEqual(check["status"], "FAIL", check)
        self.assertNotEqual(result.returncode, 0)

    # --- name resolution must not depend on getent --------------------------
    #
    # `getent` ships with glibc; Git Bash/MINGW64 and macOS do not have it, so
    # on those platforms the DNS check could only ever SKIP - reporting "no
    # hosts entry" for a machine whose entry is present and correct.
    def test_dns_check_survives_a_platform_without_getent(self):
        fake = self.tmp / "nobin"
        fake.mkdir()
        (fake / "getent").write_text("#!/bin/sh\nexit 127\n", encoding="utf-8")
        (fake / "getent").chmod(0o755)
        (fake / "python3").write_text(
            "#!/bin/sh\nprintf '192.168.49.2\\n'\n", encoding="utf-8"
        )
        (fake / "python3").chmod(0o755)

        env = dict(self.env, FAKE_MODE="healthy",
                   PATH=f"{fake}{os.pathsep}{self.env['PATH']}")
        result = subprocess.run(
            ["bash", str(SCRIPT), "--quick"],
            capture_output=True, text=True, env=env, timeout=120,
        )
        lines = [l for l in result.stdout.splitlines()
                 if "elastiflix.local resolves" in l]
        self.assertTrue(lines, result.stdout + result.stderr)
        self.assertIn("PASS", lines[0])
        self.assertIn("192.168.49.2", lines[0])

    def test_dns_check_still_skips_when_nothing_resolves(self):
        fake = self.tmp / "nobin2"
        fake.mkdir()
        (fake / "getent").write_text("#!/bin/sh\nexit 127\n", encoding="utf-8")
        (fake / "getent").chmod(0o755)
        # Shadow every interpreter the helper probes, not just python3. On a
        # machine that also has `python` or the Windows `py` launcher, a failing
        # python3 alone falls through to a real interpreter and resolves the
        # name - passing on Linux and failing on Windows.
        for name in ("python3", "python", "py"):
            (fake / name).write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            (fake / name).chmod(0o755)

        env = dict(self.env, FAKE_MODE="healthy",
                   PATH=f"{fake}{os.pathsep}{self.env['PATH']}")
        result = subprocess.run(
            ["bash", str(SCRIPT), "--quick"],
            capture_output=True, text=True, env=env, timeout=120,
        )
        line = [l for l in result.stdout.splitlines()
                if "elastiflix.local resolves" in l]
        self.assertTrue(line, result.stdout + result.stderr)
        self.assertIn("SKIP", line[0])

    def test_broken_deployment_exits_nonzero(self):
        result = self.run_script("broken")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("NOT fully working", result.stdout)

    # --- specific verdicts, so a check cannot silently invert ---------------

    def test_broken_catalogue_is_reported(self):
        out = self.run_script("broken").stdout
        self.assertIn("catalogue document count", out)
        self.assertIn("0 < 6959", out)

    def test_broken_proxy_502_has_actionable_evidence(self):
        out = self.run_script("broken").stdout
        self.assertIn("nginx cannot resolve backend", out)

    def test_networkpolicy_success_is_a_failure(self):
        """If the blocked path SUCCEEDS, that is a failure, not a pass."""
        out = self.run_script("broken").stdout
        self.assertIn("policy not enforced", out)

    def test_privileged_pod_being_admitted_is_a_failure(self):
        out = self.run_script("broken").stdout
        self.assertIn("Pod Security Admission rejects a privileged pod", out)
        self.assertIn("pod/verify-psa created", out)

    def test_capabilities_present_is_a_failure(self):
        out = self.run_script("broken").stdout
        self.assertIn("0000000000200000", out)

    # --- machine-readable output -------------------------------------------

    def test_json_mode_emits_only_json(self):
        result = self.run_script("broken", "--json")
        payload = json.loads(result.stdout)  # must not need filtering
        self.assertEqual(payload["total"], payload["passed"] + payload["failed"] + payload["skipped"])
        self.assertGreater(payload["failed"], 0)
        self.assertTrue(any(c["status"] == "FAIL" for c in payload["checks"]))

    def test_json_mode_keeps_exit_code(self):
        self.assertEqual(self.run_script("broken", "--json").returncode, 1)
        self.assertEqual(self.run_script("healthy", "--json").returncode, 0)

    # --- Argo CD state: bootstrap's manual-sync override is not a fault -----

    def test_local_manual_sync_override_is_a_skip_not_a_failure(self):
        """bootstrap.sh disables auto-sync, leaving elastiflix OutOfSync.

        That is the documented local-image state, so reporting FAIL would fail
        a bootstrap that worked. It must be SKIP, and the evidence must say why.
        """
        # drift mode = OutOfSync + Healthy; leaving FAKE_AUTOSYNC unset means
        # automated sync is off, which is the state bootstrap.sh leaves behind.
        env = dict(self.env, FAKE_MODE="drift", FAKE_DRIFT_APP="elastiflix")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True, env=env, timeout=120
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("bootstrap.sh disabled auto-sync", result.stdout)
        self.assertIn("SKIP", result.stdout)
        self.assertNotIn("FAIL", result.stdout)

    def test_real_drift_with_autosync_enabled_is_still_a_failure(self):
        """The guard this change must not weaken: OutOfSync + Healthy + autosync.

        Same sync value as the local override, but here automated sync is on, so
        it is genuine drift and has to fail.
        """
        env = dict(self.env, FAKE_MODE="drift", FAKE_DRIFT_APP="elastiflix", FAKE_AUTOSYNC="on")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True, env=env, timeout=120
        )
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("OutOfSync/Healthy", result.stdout)

    # --- Application-spec drift ------------------------------------------
    #
    # Argo CD compares the cluster against the Application object it can see,
    # not against the file in Git, so a merged change to an Application
    # manifest has no effect until it is applied by hand. Twice on this
    # project that meant argocd-monitoring.yaml said one thing while the
    # cluster ran another, with Synced/Healthy reported the whole time.

    def test_matching_application_spec_is_a_pass(self):
        result = self.run_script("healthy")
        self.assertIn("Application specs match Git", result.stdout)
        self.assertIn("PASS", result.stdout)

    def test_stale_application_spec_fails_the_run(self):
        env = dict(self.env, FAKE_MODE="healthy", FAKE_APP_VALUES="stale")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True, env=env, timeout=120
        )
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("live spec differs", result.stdout)

    def test_unreadable_application_values_never_pass(self):
        """An empty values block must not compare equal to a real one.

        The failure mode worth guarding: if the query returns nothing (wrong
        path, missing RBAC) both sides could normalise to empty and the check
        would report PASS while comparing nothing at all.
        """
        env = dict(self.env, FAKE_MODE="healthy", FAKE_APP_VALUES="empty")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True, env=env, timeout=120
        )
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("live spec differs", result.stdout)

    # --- an idle SLO window is not a fault --------------------------------
    #
    # elastiflix:requests:rate5m is 0 whenever no request arrived in the last
    # five minutes, which is the normal state of a laptop cluster. The check
    # used to report that as FAIL, so a correct deployment printed "Deployment
    # is NOT fully working" and the summary became noise.

    def test_idle_slo_window_is_a_skip_not_a_failure(self):
        env = dict(self.env, FAKE_MODE="healthy", FAKE_SLO="idle")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True, env=env, timeout=120
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("no traffic in the last 5m", result.stdout)
        self.assertNotIn("FAIL", result.stdout)

    def test_absent_counter_is_a_failure(self):
        """The guard this change must not weaken.

        The distinction the check now draws is between the COUNTER and the RULE,
        not between the rule and nothing. If elastiflix_http_responses_total is
        absent the exporter or the scrape is broken, the rule has nothing to
        aggregate, and that is a real fault worth failing on.
        """
        env = dict(self.env, FAKE_MODE="no-counter")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True,
            env=env, timeout=120,
        )
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("absent", result.stdout)

    def test_null_rule_with_a_live_counter_is_a_skip(self):
        """The 2026-12-14 case, which used to be reported as a failure.

        elastiflix:requests:rate5m is
        `sum(rate(elastiflix_http_responses_total{route!="/healthz"}[5m]))`
        with no `or vector(0)`, so the series vanishes when the 5m window holds
        no samples rather than reading 0. On an idle but correct cluster that
        happened every time.

        The counter existing proves the scrape works, so a null rule here is
        "no traffic", not "no metric". It must skip, and it must not fail - on
        2026-12-14 the rules page showed all 12 rules OK, evaluated 2.4s
        earlier, while this script printed "the rule is not producing".
        """
        env = dict(self.env, FAKE_MODE="healthy", FAKE_SLO="null")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True,
            env=env, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("no traffic in the 5m window", result.stdout)
        self.assertNotIn("the rule is not producing", result.stdout)

    # --- section 6 must make a request, not read a field ---------------------
    #
    # On Windows with the docker driver, `minikube addons enable ingress`
    # installs the controller as a NodePort service and `minikube tunnel`
    # forwards only LoadBalancer services. The result: the ingress reports an
    # address, DNS resolves, every field this section used to read is correct,
    # and the browser says "site cannot be reached" because nothing on the
    # host listens on port 80. Checking a field is not checking a thing.

    def test_unreachable_ingress_fails_even_when_the_address_is_set(self):
        env = dict(self.env, FAKE_MODE="healthy", FAKE_INGRESS_CODE="000",
                   FAKE_INGRESS_SVC_TYPE="NodePort")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True,
            env=env, timeout=120,
        )
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("elastiflix.local answers on the host", result.stdout)
        self.assertIn("no answer from", result.stdout)
        # The address check still passed, which is exactly why the failure was
        # invisible before: both can be true at once. Split the line rather than
        # matching "PASS  ingress has an address", because PASS is wrapped in
        # ANSI colour codes that only appear when stdout is not a terminal.
        addr = [l for l in result.stdout.splitlines()
                if "ingress has an address" in l]
        self.assertTrue(addr, result.stdout)
        self.assertIn("PASS", addr[0])
        self.assertIn("192.168.49.2", addr[0])
        # And it must say what to do about it, not just that something is wrong.
        self.assertIn("NodePort service", result.stdout)
        self.assertIn("minikube service ingress-nginx-controller", result.stdout)

    def test_reachable_ingress_passes(self):
        env = dict(self.env, FAKE_MODE="healthy", FAKE_INGRESS_CODE="200")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True,
            env=env, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        line = [l for l in result.stdout.splitlines()
                if "answers on the host" in l]
        self.assertTrue(line, result.stdout)
        self.assertIn("PASS", line[0])
        self.assertIn("HTTP 200", line[0])

    # Both checks above assert a status code, and a status code does not name
    # the server. IIS ships with Windows, binds port 80, and answers 200 with
    # its own logo page - so the browser showed "Internet Information Services"
    # while the verifier printed PASS. Measured against a live cluster on
    # 2026-12-09. The body has to identify the app.
    def test_port_80_answered_by_iis_fails_despite_a_200(self):
        env = dict(self.env, FAKE_MODE="healthy", FAKE_INGRESS_CODE="200",
                   FAKE_INGRESS_BODY="iis")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True,
            env=env, timeout=120,
        )
        self.assertEqual(result.returncode, 1, result.stdout)
        line = [l for l in result.stdout.splitlines()
                if "answers on the host" in l]
        self.assertTrue(line, result.stdout)
        self.assertIn("FAIL", line[0])
        self.assertIn("IIS", line[0])
        # And it must name the fix, not just the fault.
        self.assertIn("net stop was /y", result.stdout)

    def test_200_from_something_else_fails(self):
        # A 200 that is neither IIS nor the app: a parked domain, a proxy, a
        # captive portal. Still the wrong server, so still a failure.
        env = dict(self.env, FAKE_MODE="healthy", FAKE_INGRESS_CODE="200",
                   FAKE_INGRESS_BODY="")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True,
            env=env, timeout=120,
        )
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("not the elastiflix page", result.stdout)

    def test_quick_skips_the_slow_index_checks(self):
        out = self.run_script("healthy", "--quick").stdout
        self.assertIn("SKIP", out)
        self.assertIn("--quick", out)

    # --- guards ------------------------------------------------------------

    def test_unknown_argument_is_usage_error(self):
        self.assertEqual(self.run_script("healthy", "--nonsense").returncode, 2)

    def test_help_mentions_exit_codes(self):
        out = self.run_script("healthy", "--help").stdout
        self.assertIn("Exit codes", out)

    def test_skips_are_never_counted_as_passes(self):
        """A SKIP must not inflate the pass count - that is the whole point."""
        payload = json.loads(self.run_script("healthy", "--json").stdout)
        statuses = [c["status"] for c in payload["checks"]]
        self.assertEqual(statuses.count("PASS"), payload["passed"])
        self.assertEqual(statuses.count("SKIP"), payload["skipped"])

    # --- Prometheus: say WHY it is unreachable, not that it is --------------
    #
    # "Prometheus not reachable via API: ...connection timed out" is a fact with
    # no remedy attached. The proxy path is API server -> pod IP:9090, and only
    # one of the four reasons it can fail is the operator's to fix by running
    # something. These tests pin the diagnosis, including the two manifest
    # defects that a timeout would otherwise disguise.

    def _prom_evidence(self, extra_env):
        env = dict(self.env, FAKE_MODE="healthy", **extra_env)
        result = subprocess.run(["bash", str(SCRIPT), "--json"], capture_output=True,
                                text=True, env=env, timeout=120)
        payload = json.loads(result.stdout)
        for check in payload["checks"]:
            if "Prometheus scrapes the backend" in check["name"]:
                return check
        return None

    def test_unreachable_prometheus_says_port_forward_is_diagnostic_only(self):
        check = self._prom_evidence({"FAKE_PROM": "timeout"})
        self.assertEqual(check["status"], "SKIP", check)
        self.assertIn("port-forward can diagnose", check["evidence"])
        self.assertIn("does not test this proxy path", check["evidence"])

    def test_eks_prometheus_timeout_names_the_observed_node_sg_path(self):
        check = self._prom_evidence({
            "FAKE_PROM": "timeout",
            "FAKE_CONTEXT": "arn:aws:eks:us-east-2:123456789012:cluster/test",
        })
        self.assertEqual(check["status"], "SKIP", check)
        self.assertIn("node security-group ingress", check["evidence"])
        self.assertIn("EKS cluster security group", check["evidence"])
        self.assertIn("TCP/9090", check["evidence"])
        self.assertIn("does not test this proxy path", check["evidence"])

    def test_missing_http_port_is_named_rather_than_blamed_on_the_network(self):
        """The proxy path spells the port name http; a renamed port is a manifest bug."""
        check = self._prom_evidence({"FAKE_PROM": "timeout", "FAKE_PROM_PORTS": "web"})
        self.assertIn("no port named 'http'", check["evidence"])

    def test_no_endpoints_is_a_scheduling_problem_not_a_timeout(self):
        check = self._prom_evidence({"FAKE_PROM": "timeout", "FAKE_PROM_ENDPOINTS": ""})
        self.assertIn("no ready endpoints", check["evidence"])

    # --- a 500 is a defect, not a shrug ------------------------------------
    #
    # The branch used to record every 5xx as SKIP with "requires an ES inference
    # endpoint, not deployed here" - a conclusion it never checked. It now asks
    # Elasticsearch, so a transient 500 on a cluster that HAS the endpoint is
    # reported as the failure it is.

    def _mode_check(self, mode_name, extra_env):
        env = dict(self.env, FAKE_MODE="healthy", **extra_env)
        result = subprocess.run(["bash", str(SCRIPT), "--json"], capture_output=True,
                                text=True, env=env, timeout=120)
        payload = json.loads(result.stdout)
        for check in payload["checks"]:
            if check["name"] == f"POST /api/{mode_name}":
                return check
        return None

    def test_500_without_the_inference_service_skips_and_names_the_licence(self):
        """rerank/hybrid need inference; ES is on a free licence that lacks it.

        The SKIP is earned: the check asked Elasticsearch what services exist
        before concluding anything, so the reason in the line is measured.
        """
        check = self._mode_check("rerank/search", {"FAKE_SEARCH_CODE": "500"})
        self.assertEqual(check["status"], "SKIP", check)
        self.assertIn("rerank", check["evidence"])
        self.assertIn("licence", check["evidence"])

    def test_500_on_a_cluster_that_has_the_service_is_a_real_failure(self):
        """Otherwise the SKIP could hide a fault on a deployment that has inference."""
        check = self._mode_check("rerank/search",
                                 {"FAKE_SEARCH_CODE": "500", "FAKE_INFER": "rerank"})
        self.assertEqual(check["status"], "FAIL", check)
        self.assertIn("real fault", check["evidence"])

    def test_a_working_semantic_endpoint_still_passes(self):
        check = self._mode_check("semantic/search", {"FAKE_SEARCH_CODE": "200"})
        self.assertEqual(check["status"], "PASS", check)

    # --- the EKS ingress skip must be REACHABLE ----------------------------
    #
    # Section 6 skips the host-answer check on EKS, because an internal-scheme
    # ALB is unreachable from the host. The guard was
    # `[[ -z "${INGRESS_URL:-}" ]]`, tested ~280 lines after
    # INGRESS_URL="${INGRESS_URL:-http://elastiflix.local/}" had already filled
    # it in - so it was never true, the skip never fired, and an EKS run of a
    # correct cluster still reported "port 80 is answered by IIS".
    #
    # No test caught it, because none asserted the skip could fire at all. A
    # dead branch and a working branch produce identical output when the test
    # only ever exercises the other one. These two tests assert both directions.

    def _ingress_status(self, context, ingress_url_env):
        env = dict(self.env, FAKE_MODE="healthy", FAKE_CONTEXT=context)
        if ingress_url_env is None:
            env.pop("INGRESS_URL", None)   # operator chose nothing
        else:
            env["INGRESS_URL"] = ingress_url_env
        result = subprocess.run(["bash", str(SCRIPT), "--json"], capture_output=True,
                                text=True, env=env, timeout=120)
        payload = json.loads(result.stdout)
        for check in payload["checks"]:
            if "answers on the host" in check["name"]:
                return check
        return None

    def test_eks_with_no_ingress_url_skips_the_host_check(self):
        check = self._ingress_status("arn:aws:eks:us-east-2:123456789012:cluster/x", None)
        self.assertIsNotNone(check)
        self.assertEqual(check["status"], "SKIP", check)
        self.assertIn("EKS", check["evidence"])

    def test_eks_with_an_explicit_ingress_url_is_still_checked(self):
        """Choosing a URL is a deliberate act - refusing to test it would be worse."""
        check = self._ingress_status("arn:aws:eks:us-east-2:123456789012:cluster/x",
                                     "http://elastiflix.local:60166/")
        self.assertIsNotNone(check)
        self.assertNotEqual(check["status"], "SKIP", check)


if __name__ == "__main__":
    unittest.main()
