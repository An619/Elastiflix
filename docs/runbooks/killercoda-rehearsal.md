# Rehearsing the canary on Killercoda

A free, disposable kubeadm cluster. **20 minutes, no AWS, no cost.**

## Why this and not EKS first

The canary is the part of the demo that can fail in front of an audience, and it
is **the only part that needs no Elasticsearch**. A `Rollout` routes between two
ReplicaSets; it never queries a catalogue.

Killercoda gives you 4 GB on one kubeadm node. The full stack needs 7.5 GB
(`bootstrap.sh`, `minikube start --memory=7500`), so Elasticsearch, Kibana,
Logstash, Prometheus and Falco **do not fit and are not attempted here**. What
does fit is the controller, the Rollout, the Services and `kubectl` — which is
what you are rehearsing.

**This is kubeadm, not EKS.** Nothing here teaches IAM, IRSA or the ALB
controller. Those are the EKS runbook's job.

---

## 0. Start the environment

1. Go to **https://killercoda.com/playgrounds/course/kubernetes-playgrounds/one-node-4GB**
   — "an empty Kubeadm cluster with one 4GB node".
   The plain `kubernetes` playground is **two 2 GB nodes**, which will not fit
   two replicas plus a surge pod, so do not use it here.
2. **Start** — takes about 60 seconds
3. You land in a terminal with `kubectl` already pointed at the cluster

**Check what you got.** Everything below assumes these numbers:

```bash
kubectl get nodes -o wide
kubectl describe node | grep -A6 "Allocatable"
```

**Expected:** one node, `Ready`, around `4Gi` allocatable memory. If it says
`2Gi`, you are in the wrong playground — go back to step 0.

---

## 1. Install Argo Rollouts (pinned)

```bash
kubectl create namespace argo-rollouts
kubectl apply -n argo-rollouts \
  -f https://github.com/argoproj/argo-rollouts/releases/download/v1.10.2/install.yaml
kubectl -n argo-rollouts rollout status deployment/argo-rollouts --timeout=180s
```

**Expected:** `deployment "argo-rollouts" successfully rolled out` — or, on
newer kubectl, `deployment/argo-rollouts condition met`.

**Why v1.10.2 and not `latest`:** `bootstrap.sh` pins
`ARGO_ROLLOUTS_VERSION=v1.10.2`. Rehearsing a different version rehearses a
different program.

## 2. Install the kubectl plugin

The `kubectl argo rollouts` command is a **separate binary**, not part of
kubectl. Without it every command below fails with
`error: unknown command "argo"`.

```bash
curl -sSLo /tmp/kubectl-argo-rollouts \
  https://github.com/argoproj/argo-rollouts/releases/download/v1.10.2/kubectl-argo-rollouts-linux-amd64
sudo install -m 0755 /tmp/kubectl-argo-rollouts /usr/local/bin/kubectl-argo-rollouts
kubectl argo rollouts version
```

**Expected:** `kubectl-argo-rollouts: v1.10.2`

---

## 3. Create the namespace and the Rollout

```bash
kubectl create namespace elastiflix
```

Save this as **`rehearsal.yaml`**. It is the repository's
`kubernetes/application/frontend/deployment.yaml` and `service.yaml`, reduced to
what the canary needs:

- the **AnalysisRun steps are removed** — they query Prometheus, which is not
  installed on a 4 GB node, and an Analysis that finds no data **fails closed**,
  which would abort every rollout and teach you nothing
- the **real image is kept**, so you see the pods start
- the digest is **not** pinned, so you can change the tag and trigger a rollout

```bash
cat > rehearsal.yaml <<'YAML'
apiVersion: v1
kind: Service
metadata:
  name: frontend
  namespace: elastiflix
spec:
  selector:
    app: frontend
  ports:
    - name: http
      port: 80
      targetPort: http
---
apiVersion: v1
kind: Service
metadata:
  name: frontend-canary
  namespace: elastiflix
spec:
  selector:
    app: frontend
  ports:
    - name: http
      port: 80
      targetPort: http
---
apiVersion: argoproj.io/v1alpha1
kind: Rollout
metadata:
  name: frontend
  namespace: elastiflix
spec:
  replicas: 2
  progressDeadlineSeconds: 600
  strategy:
    canary:
      stableService: frontend
      canaryService: frontend-canary
      maxSurge: 1
      maxUnavailable: 0
      steps:
        - setWeight: 10
        - pause: { duration: 30s }
        - setWeight: 25
        - pause: { duration: 30s }
        - setWeight: 50
        - pause: { duration: 30s }
        - setWeight: 100
  selector:
    matchLabels:
      app: frontend
  template:
    metadata:
      labels:
        app: frontend
    spec:
      securityContext:
        runAsNonRoot: true
        runAsUser: 101
        runAsGroup: 101
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: frontend
          image: an619/elastiflix-frontend:v1-rehearsal
          ports:
            - name: http
              containerPort: 8080
          resources:
            requests:
              cpu: 50m
              memory: 64Mi
            limits:
              memory: 256Mi
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: false
            capabilities:
              drop: ["ALL"]
          readinessProbe:
            httpGet:
              path: /
              port: http
            initialDelaySeconds: 10
            periodSeconds: 5
            timeoutSeconds: 3
YAML

kubectl apply -f rehearsal.yaml
```

**The image tag `v1-rehearsal` does not exist yet.** That is deliberate: it gives
you a broken first rollout, which is the most useful thing to rehearse. If you
would rather skip straight to the happy path, replace it with the published tag
first:

```bash
sed -i 's|an619/elastiflix-frontend:v1-rehearsal|an619/elastiflix-frontend:latest|' rehearsal.yaml
```

## 4. Watch the failure

```bash
kubectl argo rollouts get rollout frontend -n elastiflix --watch
```

**Expected, within about 60 seconds:**

```
Status:          ✖ Degraded
Strategy:        Canary
  Step:          0/5
Images:          an619/elastiflix-frontend:v1-rehearsal (canary)
ReplicaSets:
  frontend-6d8f9c7b5   (canary)  0   0   0
Conditions:
  ✖ ReplicaSetUpdated=false
  ✖ Progressing=False (ReplicaSet "frontend-6d8f9c7b5" has timed out progressing)
```

**Ctrl-C** to stop watching. The interesting line is **`Progressing=False`** —
the rollout is stuck, not crashed.

```bash
kubectl -n elastiflix get pods
kubectl -n elastiflix describe pod -l app=frontend | tail -12
```

**Expected:** `ErrImagePull` / `ImagePullBackOff`, and `Events` naming the tag
that could not be resolved.

**Say this out loud, because it is the interview answer:** a bad image tag never
reaches the stable ReplicaSet. `maxUnavailable: 0` means the old pods keep
serving while the new ones fail to pull — the rollout is degraded, the site is
not down.

## 5. Reset to a working image

```bash
kubectl argo rollouts abort frontend -n elastiflix

sed -i 's|an619/elastiflix-frontend:v1-rehearsal|an619/elastiflix-frontend:latest|' rehearsal.yaml
kubectl apply -f rehearsal.yaml
kubectl argo rollouts get rollout frontend -n elastiflix --watch
```

**Expected:** `Status: ✔ Healthy`, `Step: 5/5`, two pods `Running`.

**Ctrl-C** once it is `Healthy`. If it stays `Progressing`, the pull is slow —
give it another minute before suspecting anything.

## 6. The actual rehearsal — a canary that steps and pauses

This is the demo move. You are watching the weights move, not the status.

```bash
# Trigger a new revision by changing the pod template. An annotation is the
# least invasive field that still counts as a template change.
kubectl -n elastiflix patch rollout frontend --type merge \
  -p '{"spec":{"template":{"metadata":{"annotations":{"rehearsal":"v1"}}}}}'

# Watch the steps advance: 10% -> 25% -> 50% -> 100%
kubectl argo rollouts get rollout frontend -n elastiflix --watch
```

**Expected, in order:**

| Shown as | Then |
|---|---|
| `Step: 1/5  setWeight: 10` | 30-second pause |
| `Step: 3/5  setWeight: 25` | 30-second pause |
| `Step: 5/5  setWeight: 50` | 30-second pause |
| `Step: 5/5  setWeight: 100`, `✔ Healthy` | done |

**The pause is the point.** Argo Rollouts is holding a revision at partial
weight. In the real cluster the AnalysisRun also runs here and can abort; here
you are watching the same mechanism without the metrics.

## 7. Abort mid-flight — the demo you actually want

Restart the rollout and kill it while it is paused at 25%:

```bash
kubectl -n elastiflix patch rollout frontend --type merge \
  -p '{"spec":{"template":{"metadata":{"annotations":{"rehearsal":"v2"}}}}}'
kubectl argo rollouts get rollout frontend -n elastiflix --watch
```

When the status line reads **`Step: 3/5`** or **`Step: 5/5` with weight below
100**, press **Ctrl-C**, then:

```bash
kubectl argo rollouts abort frontend -n elastiflix
kubectl argo rollouts get rollout frontend -n elastiflix
```

**Expected:**

```
Status:          ✖ Degraded
Message:         RolloutAborted: Rollout aborted update to revision 3
```

```bash
kubectl -n elastiflix get rs
```

**Expected:** the canary ReplicaSet is scaled to `0`, the stable one is back to
`2`. **Traffic returned to the last known-good version.** That is the rollback
mechanism, and it is the sentence to say in an interview.

## 8. Recover

```bash
kubectl argo rollouts retry rollout frontend -n elastiflix
kubectl argo rollouts get rollout frontend -n elastiflix --watch
```

**Expected:** back to `✔ Healthy`.

`retry` is the correct verb after `abort`. `promote` will not work — an aborted
rollout has to be retried, not resumed. If you run `promote` here you will see
it succeed and do nothing, which is a trap worth meeting once.

---

## What to be able to say afterwards

> "I rehearse the canary on a free 4 GB kubeadm node, because the canary only
> needs two ReplicaSets — not Elasticsearch. A broken image tag leaves the
> rollout degraded while the stable ReplicaSet keeps serving, because
> `maxUnavailable: 0`. Aborting scales the canary to zero and returns traffic to
> the last good revision."

**Three things this cannot teach you, and only EKS can:** IRSA, the VPC CNI's
network-policy enforcement, and the AWS Load Balancer Controller. Say those
plainly rather than implying the rehearsal covered them.

## Things that will go wrong here

| Symptom | Cause |
|---|---|
| `error: unknown command "argo"` | plugin not installed — step 2 |
| `Node ... 2Gi` | wrong playground — step 0 |
| Rollout stuck at `Step: 0/5` | image tag does not exist — this is step 4 on purpose |
| AnalysisRun fails immediately | you kept the `analysis:` steps; remove them (they need Prometheus) |
| Pods `Pending` | `maxSurge: 1` with `replicas: 2` needs memory for three pods |
