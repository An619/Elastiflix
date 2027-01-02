# Grouped disposable production-image checks

This local Docker drill builds **both** production Dockerfiles from temporary copies of clean, Git-tracked backend/frontend inputs. It adds only synthetic probe files, then checks that each image builds, runs as its intended non-root user, and does not contain the selected synthetic private-key probe; the backend also imports production dependencies and the frontend contains its built index. Containers run with networking disabled and do not start the actual application or contact Elasticsearch/AWS. This is a functional image-build check, not a security scan, proof that all secrets are excluded, image provenance, Kubernetes compatibility, ingress or release approval.

Start Docker Desktop with a **local** context and Engine 28+. The drill refuses a remote context or `DOCKER_HOST`, creates unique image tags/labels and container names, and removes only containers it created and tags whose labels still match. It checks the actual container exit status. It does not touch existing volumes, clusters, AWS resources or real credentials. The build can download base images, npm dependencies and OS packages and may take several minutes and consume disk/bandwidth; Docker build cache and downloaded base images can remain. The images are not published. Tracked build inputs must match HEAD; unrelated untracked workspace files are not copied, although the checked-in source itself still needs review. No real secret should be placed in source or build arguments.

Run from the repository root in Git Bash:

```bash
git pull --ff-only &&
"$HOME/elastiflix-readiness-venv/Scripts/python.exe" data-loader/integration-production-images-docker.py
```

Share the two PASS lines or the sanitized FAIL line. The script prints its unique tags and names; if a build or cleanup is interrupted or ambiguous, inspect **only** those printed names and their labels before any manual cleanup. Never run bulk prune or delete unrelated images/containers. Raw Docker errors are suppressed; failures may need a reviewed diagnostic update. A PASS only covers the exact built local inputs and two synthetic probes. Final release digests, dependency/SBOM review, actual application startup and Kubernetes, TLS, S3, AWS and cost tests remain separate gates.

**Owner-reported result:** after the request to pull `a9d4f3b`, the owner reported both production images built and passed their non-root and selected synthetic private-file exclusion checks; the backend dependency import and frontend index checks are included in those PASS lines. The script reported removal of its confirmed disposable containers and image tags. The supplied output did not show the checkout hash, Docker version or image digests. The sandbox itself did not run Docker. This does not establish image provenance, exhaustive secret exclusion, actual application startup, Kubernetes, AWS or deployment readiness.
