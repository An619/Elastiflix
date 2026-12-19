# PR #105 evidence review

This is a review of [PR #105](https://github.com/An619/Elastiflix/pull/105)
at head `f14add537c3bde7f6a3aaebf10e36791d3d7afbb`. The PR remains open;
this document does not merge, close, copy, or modify it. If the PR head changes,
review the changes again. GitHub reporting a clean merge or passing checks does
not validate the screenshots, captions, privacy, or historical claims.

The images were visually inspected against the PR filenames. They are snapshots,
not evidence of current AWS state. Terminal screenshots include a personal
username and local path; review them and all other identifying information,
including AWS account identifiers, before sharing or copying an image. This
review is not a certification that an image has no sensitive content.

| PR image | What is visible | Boundary / action before reuse |
|---|---|---|
| `01-nodes-ready.png` | Two Ready nodes; node version `v1.35.11-eks` | Records node state, not the EKS cluster detail page or current state. |
| `02-pods-all.png` | `kube-system` pods shown Running with zero restarts | Only this early view; not evidence that application pods are running. |
| `03-namespaces-before-gitops.png` | Four Kubernetes system namespaces; no application namespace visible | An early snapshot alone cannot establish which actor later created a namespace. |
| `04-capacity-and-metrics-api-absent.png` | Two nodes' allocatable CPU/memory and `Metrics API not available` | Failure snapshot; it is not proof of current metrics-server behavior or future capacity sufficiency. |
| `05-storageclasses-gp3-default.png` | `gp3` default with the EBS CSI provisioner, plus `gp2` | Historical StorageClass state, not proof PVCs are bound by itself. |
| `06-pvc-all-bound-gp3.png` | Elasticsearch, RabbitMQ and Redis PVCs shown Bound to `gp3` | A snapshot of the listed claims, not a restore test or proof of current storage. |
| `07-argocd-applications-5-healthy-1-degraded.png` | Six Synced applications: five Healthy, monitoring Degraded | Do not caption as six Healthy or as a current state. |
| `08-ingress-internal-alb-address.png` | An `nginx`-class application Ingress with a private address | Does not establish an ALB exists, what owns the address, or end-to-end ALB routing. Correct the filename/caption if reused. |
| `09-after-metrics-api-working.png` | `kubectl top nodes` with CPU and memory for two nodes | Shows metrics at capture time; the PR describes a manual intervention, not proof that bootstrap installed it in that run. |
| `10-kibana-search-overview.png` | Search dashboard with a time series, zero-result panel N/A, and median result count | Localhost browser context does not independently establish EKS attribution or relevance. |
| `11-kibana-movie-catalogue.png` | Movie catalog dashboard displaying 6,959 | Localhost context does not independently establish EKS attribution. The image alone does not resolve differences between Elasticsearch counting methods. |
| `12-grafana-k8s-dashboard.png` | Kubernetes resource dashboard with numeric metrics and two nodes | Localhost context does not independently establish EKS attribution or current health. |
| `13-prometheus-targets-up.png` | Visible scrape pools report `UP`, including the backend | Localhost context does not independently establish EKS attribution. The screenshot is a viewport, not proof about targets outside it or current availability. |

## Stale or unsupported PR claims

- PR text says the EKS bootstrap does not install metrics-server. The current
  `scripts/bootstrap-eks.sh` includes an installation and readiness check. Preserve
  the earlier failure as historical and verify the current bootstrap on a new run;
  do not duplicate the existing fix.
- The PR describes the private address in image 08 as an internal ALB address.
  The visible output identifies an NGINX-class Ingress but not its AWS owner.
  Establish ownership separately before making an ALB claim.
- A before/after namespace pair alone cannot prove that Argo CD, rather than
  another actor, created a namespace; retain controller events or other
  attribution evidence if making that claim.
- The Kibana screenshot alone cannot prove the explanation given for the
  discrepancy between catalog and Elasticsearch document counts. Verify the
  query and counting semantics independently.

## HTML and documentation review

The PR's two text files were reviewed at the pinned head. This is a review of
claims and obvious identifiers, not an exhaustive security or fact-check audit.

### Priority: identifier in the proposed HTML

`docs/decks/eks-story.html` includes a complete AWS account identifier in an
IAM role ARN (slide 4). It must not be copied into a deck or replacement PR
without redaction. The account number is an identifier, not an access key, and
its presence alone does not establish a credential compromise. It is already
present in the PR branch: closing the PR or redacting a later copy does **not**
remove existing commits or copies. If the owner wants past exposure removed,
review repository visibility and GitHub's sensitive-data removal process; history
rewriting or support intervention can have consequences and requires a separate
owner decision. Do not repeat the identifier in review notes.

### `docs/decks/eks-story.html`

- Slides 3 and 10 claim `79 created` and complete cleanup. The available apply
  capture does not show the 79-created completion; the destroy count does not
  prove every artifact was removed. Slide 10 also acknowledges surviving state
  storage and a key, contradicting its “Nothing left behind” headline. The cost
  and resource-specific cleanup figures require their own source evidence.
- Slide 4 treats role annotations as proof of an STS trust path; slide 11 calls
  that proof of AWS API authorization from a pod. An annotation alone proves
  neither successful role assumption nor authorization. Keep only claims backed
  by suitable in-cluster call results.
- Slide 11 treats Running frontend pods as proof the frontend serves. Readiness
  and an actual request are different observations. Similarly, do not infer that
  an application works, search is relevant, or alert delivery succeeded from
  platform components being present.
- Slides 6, 9, 11 and 13 discuss an earlier StorageClass failure as though it
  describes every subsequent build. Image 06 shows bound claims in a later
  snapshot. Label each build and its date; don't generalize either state.
- Slide 2's SealedSecrets, networking, storage and Terraform comparisons are
  broader than the demonstrated evidence. Verify the local configuration and
  describe cloud-specific differences without suggesting the two systems are
  interchangeable.
- The HTML contains manually written terminal-looking blocks, not embedded raw
  transcripts. Label reconstructed examples as illustrations and do not present
  them as captured command output without independent source logs.

### `docs/decks/README.md` in the PR

- The inherited file map misidentifies several existing screenshots, including
  the supposed EKS Active image. Use this branch's audited screenshot map rather
  than merging the old table unchanged.
- It asserts that metrics-server is absent from bootstrap; that was a historical
  finding and is no longer true of the current `main` bootstrap.
- It states that before/after namespaces establish who created them and explains
  the 6,959 versus 60,596 counts conclusively. Neither conclusion follows from
  the cited screenshots alone.
- The correction from three to two desired nodes agrees with the current
  `terraform/main.tf`. Keep it as a configuration fact, not a guarantee that a
  future cluster has exactly two Ready nodes.

The HTML has a useful narrative structure and the PR has potentially useful
historical captures; neither should be merged wholesale without corrections.
The PR HTML and its images should be privacy-reviewed together before reuse.

## Safe disposition checklist

1. Leave #105 open while deciding how to handle the exposed identifier and
   reviewing the privacy of material intended for reuse.
2. On the current working branch, select only useful, properly attributed
   material. Correct captions, redact sensitive identifiers in image copies,
   and retain historical context. Do not overwrite source evidence silently.
3. Collect any missing evidence in a fresh EKS session, including verifier logs
   with cluster context and teardown checks. A fresh run cannot retroactively
   identify the cluster shown in an older localhost screenshot.
4. Review and merge the replacement work first. Then decide whether #105 should
   be closed as superseded or handled another way; do not assume that a clean
   Git merge or CI success establishes factual correctness.

Missing apply-completion (`79 created`) and EKS Active/version 1.35 console
screenshots remain evidence needed. Do not manufacture those results or assume a
future run will produce the same values. One apply does not prove
reproducibility; 79 Terraform deletions do not prove all account-level artifacts
were removed; HTTP 200 does not prove search relevance.
