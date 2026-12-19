# Selected historical evidence from PR #105

These are **edited copies** of the 13 images from [PR #105](https://github.com/An619/Elastiflix/pull/105)
at head `f14add537c3bde7f6a3aaebf10e36791d3d7afbb`. The PR describes an EKS
rebuild dated 14 Dec 2026. Most captures do not independently establish their
date or cluster context; the EKS attribution is the PR's reported context,
not proof of current AWS state. This is not a complete replacement for the PR.

The terminal copies were cropped to remove username/path prompts; two also have
subsequent prompts covered. The dashboard images were cropped to remove browser
chrome and desktop taskbar, including the localhost addresses and desktop clock
visible in the originals. The underlying service or cluster cannot be identified
from the cropped images alone. Image metadata was stripped. No output rows were
intentionally altered. Private addresses, node names and PVC identifiers remain
visible. The unedited originals remain in PR #105; these edits do not remove
information from the PR or its history. Review images and target audience before
sharing. The PR's HTML contains an AWS account identifier and was **not** copied
here. See [the full review](pr-105-evidence-review.md).

## 1. EKS storage configuration — historical snapshot

![Historical StorageClass output](screenshots/pr-105-reviewed/05-storageclasses-gp3-default.png)

The output shows `gp3` as the default StorageClass with the EBS CSI provisioner.
It establishes neither current storage status nor that any particular claim was
bound.

## 2. Three Bound claims — historical snapshot

![Historical PVC output](screenshots/pr-105-reviewed/06-pvc-all-bound-gp3.png)

The listed Elasticsearch, RabbitMQ and Redis PVCs show `Bound` using `gp3`. This
is not a backup restore test or proof of the current state of the volumes.

## 3. Argo CD: five Healthy, one Degraded — historical snapshot

![Historical Argo CD output](screenshots/pr-105-reviewed/07-argocd-applications-5-healthy-1-degraded.png)

All six listed applications show `Synced`; five show `Healthy` and monitoring
shows `Degraded`. Do not caption this as six Healthy applications.

## 4. Metrics API unavailable — historical failure snapshot

![Historical metrics API failure](screenshots/pr-105-reviewed/04-capacity-and-metrics-api-absent.png)

The output shows an error from `kubectl top nodes`. The PR attributes this to an
older bootstrap that lacked metrics-server. The current `main` bootstrap already
contains the installation and readiness check; a new run is needed to verify it.

## 5. Metrics API responding — later historical snapshot

![Historical node metrics output](screenshots/pr-105-reviewed/09-after-metrics-api-working.png)

`kubectl top nodes` returned CPU and memory values for two nodes. The PR reports
that metrics-server was applied manually during that run. The capture does not
prove that a later automated bootstrap succeeds, nor current metrics health.

## 6. Two Ready nodes — historical snapshot

![Historical node output](screenshots/pr-105-reviewed/01-nodes-ready.png)

The listed nodes report Ready and node version `v1.35.11-eks`. This is not an
EKS console cluster-status screenshot and does not establish current state.

## 7. System pods — early snapshot

![Historical system pod output](screenshots/pr-105-reviewed/02-pods-all.png)

The listed `kube-system` pods are Running with zero restarts. The image is an
early view, not evidence that the application workloads were running.

## 8. Namespaces before application bootstrap — historical snapshot

![Historical namespace output](screenshots/pr-105-reviewed/03-namespaces-before-gitops.png)

Only four system namespaces are listed. This alone does not establish who later
created any additional namespace.

## 9. NGINX Ingress — historical snapshot

![Historical NGINX Ingress output](screenshots/pr-105-reviewed/08-nginx-ingress-private-address.png)

The Ingress reports class `nginx` and a private address. The original PR filename
called the address an internal ALB; the output does not establish its owner or
prove end-to-end ALB routing. The edited copy is renamed to avoid that claim.

## 10. Kibana search overview — historical dashboard

![Historical Kibana search overview](screenshots/pr-105-reviewed/10-kibana-search-overview.png)

The visible panel shows search activity and `N/A` for zero-result searches.
The original browser address was localhost; EKS attribution and search-result
relevance are not established by this image.

## 11. Kibana catalog — historical dashboard

![Historical Kibana movie catalog](screenshots/pr-105-reviewed/11-kibana-movie-catalogue.png)

The panel displays 6,959. Its counting method and relationship to other reported
Elasticsearch counts require separate verification; the image does not establish
EKS attribution.

## 12. Grafana dashboard — historical snapshot

![Historical Grafana dashboard](screenshots/pr-105-reviewed/12-grafana-k8s-dashboard.png)

The dashboard shows numeric resource metrics and two nodes. The original browser
address was localhost; cluster attribution and current health are unverified.

## 13. Prometheus targets — historical snapshot

![Historical Prometheus targets](screenshots/pr-105-reviewed/13-prometheus-targets-up.png)

The scrape pools visible in the viewport report `UP`. This does not establish the
status of targets outside the viewport, EKS attribution or current availability.
The original browser address was localhost.

## Not yet established

The preserved images do not show the requested completed Terraform apply with
79 created, the EKS console showing Active / version 1.35, an end-to-end ALB
request, search relevance, alert delivery, or a restore. A future run may have
different counts and versions. The historical destroy count does not establish
that every account-level artifact was removed.

## Original-file integrity

These SHA-256 values identify the unedited files fetched from the pinned PR head,
not the edited copies above. They allow the source captures to be identified
without embedding them again.

| Original PR filename | SHA-256 |
|---|---|
| `01-nodes-ready.png` | `e9bdd6a0a582b06772f60fda973ffea6790406130383c735f289a7678fb4ae5d` |
| `02-pods-all.png` | `856397e28628253c53a275d6c54ef5e6280e291c080e8d5600738aaf60f88bad` |
| `03-namespaces-before-gitops.png` | `ada59f4e651cb3ba86bdb95679fb46e6e864d230e85b535b2e3b0ec5d1da49f9` |
| `08-ingress-internal-alb-address.png` | `5b816f1fbe3612f2a2c4866b1ec1df5cef880f27068b059526d985dae405e918` |
| `10-kibana-search-overview.png` | `14c5edaf475283dc1f1a2d6ab20f3217fbbc7d534fb051e39765c3064db06d84` |
| `11-kibana-movie-catalogue.png` | `d24b1579961c70a5960949f52d8071ff942f2663a59f23ea24107cb9f898fd1c` |
| `12-grafana-k8s-dashboard.png` | `547212fb5a063310486869cde5b6a9977c410c4209d629281a32c1645858895f` |
| `13-prometheus-targets-up.png` | `946b5f5d4be0a84dcd4f1bbb65422649c1dab2e9bb5c26d45c4a0d47c21aa0c7` |
| `04-capacity-and-metrics-api-absent.png` | `50d5a526a5323ccae66960bfaf3570cfda6bbb0e37b316e527fae8acd5096310` |
| `05-storageclasses-gp3-default.png` | `70354c744caf255e412f6e40ffb14065fb7b5bba4501c8fe766c74208b92d70b` |
| `06-pvc-all-bound-gp3.png` | `a0c809beda510e8f57937e44dfb4695ca8ae048364b4be3f05575b45345a9b51` |
| `07-argocd-applications-5-healthy-1-degraded.png` | `b341bf917e1df396fe77129ba775d21e290b7e3aebd6bba9954ac2c26553e9d8` |
| `09-after-metrics-api-working.png` | `6e80899caa0a3fdafdeec041965735c6629a945c5d1fe5dc9188e7260953c385` |
