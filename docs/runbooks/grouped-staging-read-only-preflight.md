# Grouped staging read-only preflight

One run collects selected Ohio inventory, the existing $1 budget/forecast and SNS notification readiness, Compute Optimizer enrollment, and two public Ohio EC2 On-Demand price rows. It confirms the account once locally and rechecks it before the two inventory helper groups. It does not create, change or delete AWS resources, initialize Terraform, read secret values or state, enumerate other regions, enable Compute Optimizer or invoke Lambda. It uses the AWS CLI and current local AWS identity; AWS API access and Price List access must be allowed. The account ID is shown **only for local confirmation**—remove that line before sharing output. Stop if the account is wrong. Do not share credentials, secrets, state, account IDs or ARNs.

From Git Bash at the repository root:

```bash
git pull --ff-only &&
"$HOME/elastiflix-readiness-venv/Scripts/python.exe" scripts/grouped-staging-read-only.py
```

`UNKNOWN` means an API error, missing permission, unavailable price or ambiguous/malformed response, not zero. The price lookup uses the AWS Price List API endpoint in `us-east-1` for **Ohio** products; it does not inventory that region. The EC2 example assumes five billable hours, two `m7i-flex.large` Linux shared instances and one `t4g.nano` Linux shared instance, no Free Tier allowance. Verify actual availability, launch capacity and eligibility independently. It excludes EKS, NAT, public IPv4, EBS, S3, KMS, load balancers, traffic, logs, taxes, existing account spending, retained resources and retests. It is not an account forecast or a $50 cap. A $1 budget is not the $50 target, and notifications are not proof that email delivery works. IAM account confirmation is point-in-time; profiles or credentials may change between requests.

This batch supplies some **inputs** to the single staging review. It does not resolve state recovery, secure TLS origin, application credentials, broker/S3 integration, public ingress, actual AWS IAM, scaling, alert delivery, backup or 30-day retention. Afterward, reconcile missing costs and gates into the [staging approval package](staging-approval-package.md), review a fresh isolated-state plan only when state protection is ready, and obtain explicit approval of exact changes/costs before any apply. Production remains a separate review. All previously owned secrets, state, snapshots, buckets and data remain protected.
