# Before interview practice — start here

Reminder list to run through **before** we rehearse the interview. Not part of the
demo itself; this is the setup check so practice time is spent on the story, not
on a broken cluster.

---

## 1. The port-80 check (the one you asked me to remember)

**Do not run `net stop was /y` by reflex.** Check whether anything owns port 80
first, because the service may already be stopped — or may never have been the
obstacle.

```powershell
netstat -ano | findstr "LISTENING" | findstr ":80 "
```

| Result | Do this |
| --- | --- |
| Nothing listed | Skip `net stop`. Just run `minikube tunnel`. |
| A PID is listed | `tasklist /FI "PID eq <pid>"` to identify it. Stop it only if it is `w3wp.exe` / IIS (`net stop was /y`). |

Why this matters: on 2026-12-08 the tunnel was suspected of being blocked by
W3SVC, but the actual measured cause was that nothing was listening on port 80 at
all — `curl` returned `000` and `netstat` showed no listener. Restarting the
tunnel after the service was already a `LoadBalancer` fixed it. **`net stop` was
never proven necessary.**

If `minikube tunnel` fails with a bind or route error naming no cause, *that* is
the evidence for `net stop was /y` — not a guess beforehand.

## 2. Ingress must answer, not just have an address

```bash
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: elastiflix.local" http://127.0.0.1/
```

Expect `200`. An ingress with `ADDRESS 192.168.49.2` and a resolving hosts entry
can still be completely unreachable — that combination passed every check in
`verify-deployment.sh` section 6 while the browser said "site cannot be reached".

## 3. Full verifier, before any rehearsal

```bash
./scripts/verify-deployment.sh
```

Expect **43 passed, 0 failed, 2 skipped**. The two skips are rerank and hybrid,
which need an ES inference endpoint that is not deployed by design.

If section 7 reports `requests/5m = 0`, that is an idle window, not a fault.

## 4. Have the numbers to hand

| Number | Value |
| --- | --- |
| Catalogue documents | 6,959 |
| SLO measured | 97.49% against a 99.5% objective |
| Verifier | 43 passed, 0 failed, 2 skipped |
| PRs merged this session | #74–#83 |

## 5. Before starting practice, remind the user:

- Which cluster state is running (`minikube` up? tunnel up? port 80 answering?)
- Whether this session is **practising the story** or **fixing something live**
  — they are different exercises and mixing them wastes the time
