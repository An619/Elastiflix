# Combined local checks — no AWS deployment

After the implementation candidate has been reviewed and committed, run the local checks together from a checkout of the exact branch commit. The batch runs backend tests, frontend tests/build, the Python unit suite, generated-config consistency checks, and a backend-free Terraform init/validate of **temporary copies** of the cost-inventory and cluster-autoscaler identity modules and the EKS root. It does not call Terraform plan/apply or access an AWS backend. Terraform init may download a provider and needs network access; validation does not establish effective IAM or AWS compatibility. The frontend build writes ignored build output; tests may use local sockets and temporary files. Existing mocks and skipped tests do not become live service tests.

Install the repository's `scripts/requirements.txt` in a Python environment, run `npm ci` in both `backend` and `frontend`, and install Terraform before the batch. npm installation runs package scripts unless you elect to use `--ignore-scripts`; review dependencies and use your organization's normal controls. These preparation steps download dependencies and are not AWS changes. Use the same Python environment when invoking the batch:

```powershell
python scripts/local-readiness-batch.py
```

The command reports each result and exits nonzero for a missing prerequisite or failed check. The Python suite prints each test and has a 30-minute limit on native Windows (10 minutes on other platforms): the Git Bash verifier harness can take many minutes. A timeout is not a pass. `--skip-terraform` deliberately returns nonzero even if all other checks pass, because the batch is incomplete. The Python suite has tests requiring clean tracked backend build inputs; run from a clean checkout at the intended commit. Unrelated untracked deliverables need not be removed. Record the exact commit, tool versions, pass/fail summary and skipped tests; do not post secrets, environment variables, AWS account details, state or credential files. Do not share raw output without reviewing it first.

This batch does **not** exercise real Docker service integration, kubectl/Kubernetes, an AWS account, state recovery, SNS delivery, CloudFront, certificates, node autoscaling, 30-day retention, load, end-to-end search or AWS cost. Those require separately reviewed, correctly ordered tests and isolated resources. A local PASS is not authorization to deploy, merge main or assert production readiness.
