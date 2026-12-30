# Phase 1 — isolated staging execution proposal (not approved for execution)

This proposal is for review, not authorization to provision, expose, change or delete anything. The owner has authorized progressing Phase 1, but the standing requirement remains a **separately reviewed, explicitly approved cloud plan** before AWS deployment or spending. Protect existing state, both Ohio Elastiflix secrets, existing buckets, backups, PVCs and all real data. Use `us-east-2` only. Never merge main as part of this phase.

## Before requesting approval

1. Complete the coordinated configuration and offline/local Docker tests for every active Elasticsearch client and probe. Inventory active workloads rather than assuming the repository is complete. Verify public search remains anonymous; administrative interfaces remain private. Confirm event loss and search fail-open semantics honestly.
2. Define a staging-only isolated resource inventory, exact names/tags, IAM principals, account and region, entry/exit criteria, resource quotas, maximum session duration and accountable operator. No production data, existing PVCs, existing secrets or existing Terraform state may be modified. Explicitly identify which pre-existing resources, if any, are read-only dependencies; do not assume use of a shared resource is safe.
3. Prepare an itemized current-price estimate covering EKS control plane, compute, storage, NAT, IP addresses, load balancers, logging, secrets, data transfer, monitoring and retained charges, plus actual account-wide spending and committed usage. The $50/month target is a target, not a verified budget or hard cap. Monthly run count and eligibility/credits remain unknown. Establish a conservative session and monthly forecast, margin and stop threshold; verify alert/email delivery separately. Do not treat a forecast as a guarantee.
4. Produce a reviewed certificate and identity plan: CA custody, names/SANs, file and Secret lifecycle, separate least-privilege identities, startup/probes, break-glass controls, expiry monitoring, CA/key overlap and rollback. Never put real keys or tokens in Git, chat, container build contexts or command-line arguments.
5. Define explicit ordered setup, verification, stop and cleanup steps, preserving and verifying the resources above. Specify who approves deletion of each **newly created** test resource; identify snapshots or diagnostic artifacts and their retention/cost. Reconcile costs and verify actual cleanup without bulk deletion. Do not remove anything not listed and positively identified as belonging to the approved test.

## Tests required before exit

- Trusted authenticated ES, actual backend search/autocomplete and active ingestion, monitoring, Kibana and backup flows; scoped credentials denied outside their permissions. Real semantic/rerank queries need their own privileges and tests.
- Invalid/revoked/absent credentials; wrong CA, hostname and expired certificate; HTTP rejection; actual probe behavior. Practice certificate and credential overlap, rolling restart and rollback for every active client. Single-node restarts are not evidence of zero downtime or multi-node transport security.
- Positive and negative network probes for the effective CNI, ingress paths and administrative isolation; public HTTPS and tested abuse limits with a trustworthy client-IP/proxy model. Inspect effective RBAC/IAM and public exposure, not YAML alone.
- Availability under an initially connected broker's failure and recovery, and expected event loss; privacy checks for logs/events including historical and third-party logging without deleting historical data. Run the agreed workload/load scenario with safety stop conditions and cost monitoring.
- Review and reconcile all findings, evidence and limitations. Obtain independent security review or a specific owner-approved exception. The owner decides any residual-risk acceptance; no blanket acceptance is presumed.

## Approval boundary

Request explicit approval only after the above plan includes specific resources, cost estimates, stop criteria, tests, rollback and narrowly scoped cleanup. A local Docker drill is a separate activity, not cloud approval. Current status: **not ready for staging approval or Phase 1 sign-off**.
