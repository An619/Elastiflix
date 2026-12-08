# Before interview practice — start here

Run these **in order**, before we rehearse. About five minutes. If a step fails,
stop there — practising on a half-broken cluster wastes the session.

Expected output is given for each step so you can tell "works" from "looks fine".

> **What is measured and what is not.** Steps 4–6 were run on this machine on
> 2026-12-08 and their output is quoted exactly. Steps 1–3 are standard Minikube
> and Windows commands whose output is documented, not measured here — I have no
> cluster in my sandbox. If one of them prints something different, that is worth
> telling me rather than adjusting your machine to match the file.

---

## Step 0 — Open two terminals

| Terminal | Shell | Runs |
| --- | --- | --- |
| **A** | Git Bash (normal) | `minikube`, `kubectl`, the verifier |
| **B** | PowerShell **as Administrator** | `minikube tunnel` only |

Terminal B must stay open for the whole session. Closing it kills the tunnel.

---

## Step 1 — Is the cluster up?

```bash
minikube status
```

**Expect** `host: Running`, `kubelet: Running`, `apiserver: Running`, `kubeconfig: Configured`.

If `host: Stopped`:

```bash
minikube start
```

Then wait until all six Applications report:

```bash
kubectl -n argocd get applications
```

**Expect** six rows, all `Synced` and `Healthy`. `Synced` alone is not enough.

---

## Step 2 — Is anything holding port 80?

**Terminal B (Administrator).** Do not skip to `net stop` — check first.

```powershell
netstat -ano | findstr "LISTENING" | findstr ":80 "
```

| Result | What it means | Do this |
| --- | --- | --- |
| **Nothing printed** | port 80 is free | skip `net stop`, go to Step 3 |
| A line ending in a PID | something owns port 80 | identify it (below) |

If a PID appeared:

```powershell
tasklist /FI "PID eq <PID>"
```

- `w3wp.exe` or `System` → IIS is holding it; `net stop was /y` releases it
- anything else → **do not stop it**; use the NodePort alternative in Step 3b

> **Why this step exists.** On 2026-12-08 the tunnel was blamed on IIS, but the
> measured cause was that *nothing* was listening on port 80 — `curl` returned
> `000` and `netstat` showed no listener at all. Restarting the tunnel fixed it.
> `net stop was /y` was never proven necessary. **Do not run it on reflex.**

---

## Step 3 — Start the tunnel

**Terminal B (Administrator):**

```powershell
minikube tunnel
```

**Expect** `✅ Tunnel successfully started`, then a `🔗 Starting tunnel for service`
line for `app-ingress`, `argocd-ingress`, `kibana-ingress`, `grafana-ingress`.

Leave it running. It asks for no password once services are already
`LoadBalancer`.

**If it fails with a bind or route error that names no cause**, *that* is the
evidence for IIS being in the way:

```powershell
net stop was /y
minikube tunnel
```

### Step 3b — Only if you cannot stop the port-80 owner

```bash
minikube service ingress-nginx-controller -n ingress-nginx --url
```

It prints `http://127.0.0.1:<port>`. Use `http://elastiflix.local:<port>` in the
browser — nginx routes on the `Host` header and ignores the port. Then pass the
same URL to the verifier in Step 5.

---

## Step 4 — Does the ingress actually answer?

**Terminal A.** An address is not a working ingress.

```bash
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: elastiflix.local" http://127.0.0.1/
```

**Expect** `200`.

| Result | Meaning | Fix |
| --- | --- | --- |
| `200` | working | go to Step 5 |
| `000` | nothing on port 80 | tunnel not running, or restart it |
| `404` | reached nginx, no rule matched | `kubectl -n elastiflix get ingress app-ingress` |
| `503` | no healthy backend | `kubectl -n elastiflix get pods` |

If `000`, also confirm the service type:

```bash
kubectl -n ingress-nginx get svc ingress-nginx-controller
```

**Expect** `TYPE` = `LoadBalancer` and `EXTERNAL-IP` = `127.0.0.1`.
If it says `NodePort`, the tunnel cannot forward it:

```bash
kubectl -n ingress-nginx patch svc ingress-nginx-controller -p '{"spec":{"type":"LoadBalancer"}}'
```

then restart the tunnel in Terminal B.

---

## Step 5 — Full verifier

```bash
./scripts/verify-deployment.sh
```

**Expect** the last lines:

```
Result: 43 passed, 0 failed, 2 skipped (of 45)
Deployment is WORKING — 2 check(s) skipped, see above.
```

Section 6 must include:

```
PASS  elastiflix.local answers on the host           HTTP 200 from http://elastiflix.local/
```

The two skips are `rerank` and `hybrid`, which need an ES inference endpoint
that is not deployed by design. A skip is not a pass — it means the check could
not be evaluated here.

If section 7 says `requests/5m = 0`, that is an **idle window, not a fault**.

Other flags, if useful:

```bash
./scripts/verify-deployment.sh --quick     # skip the slow index checks
./scripts/verify-deployment.sh --json      # machine-readable summary
```

---

## Step 6 — Drift check

```bash
./scripts/check-application-drift.sh --verbose
```

**Expect:**

```
PASS  monitoring  live spec matches argocd-monitoring.yaml
```

Exit code `0` = no drift, `1` = drift, `2` = could not evaluate. Five
Applications carry no Helm values and are reported as `skip` — that is correct,
not a gap.

---

## Step 7 — Browser, by hand

Open **http://elastiflix.local** (plain, no port if Step 3 worked).

Type `matrix` and search. **Expect** movie results.

This is the only step a script cannot do for you, and it is the one that caught
the unreachable-but-passing ingress.

---

## Step 8 — Start the session

Tell me which of these we are doing:

| Mode | What happens |
| --- | --- |
| **Practise the story** | I ask questions, you answer; nothing gets changed |
| **Fix something live** | we change the cluster and re-verify |

Mixing them wastes the time: one interrupts the other.

---

## Numbers to have ready

| Number | Value |
| --- | --- |
| Catalogue documents | 6,959 |
| SLO measured | 97.49% against a 99.5% objective |
| Verifier | 43 passed, 0 failed, 2 skipped |
| PRs merged this session | #74–#83 |

---

## If everything fails

The four known blockers for a fresh cluster are in
`docs/runbooks/minikube-app-bringup.md`: image tag, catalogue download, backend
upstream, frontend upstream. A fully broken cluster needs `./bootstrap.sh`, which
destroys and rebuilds — and it destroys AnalysisRun evidence, so do that **before**
practising, never during.
