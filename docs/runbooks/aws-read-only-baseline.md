# Read-only AWS baseline for Elastiflix

Run this only in the intended AWS account after reviewing each command. It inventories resources; it does not create, modify or delete them. It can nevertheless generate normal API/CloudTrail activity and some services may bill for API activity. The user owns the account and should use their existing AWS CLI authentication locally. Never share credentials, token values, secret contents, Terraform state contents or private keys. Do not paste raw command output into a public issue. The user asked that screenshots hide ARNs, not other account details.

## Before starting

1. Ensure AWS CLI v2 is installed and authenticated by your usual method. Do not copy credentials into the repository or chat.
2. In Git Bash, set the region you actually use (the Terraform example is `us-east-2`, but this is not proof of deployment):

   ```sh
   export AWS_REGION=us-east-2
   aws sts get-caller-identity --query '{Account:Account}' --output table
   aws configure get region
   ```

   Confirm the account displayed is the intended one and correct `AWS_REGION` if needed. `aws configure get region` may be empty or a profile default different from `AWS_REGION`; the inventory commands below explicitly specify the region. Do not continue if the identity or region is wrong. If using an SSO or named profile, authenticate by your usual secure method and set the profile yourself; do not send its credentials.

## Regional counts

Run each command separately; **AccessDenied, missing permissions, a wrong region, or any other error means unknown, not zero**. Counts include non-Elastiflix resources in this account/region. Do not delete anything based on these outputs.

```sh
aws eks list-clusters --region "$AWS_REGION" --query 'length(clusters)' --output text
aws ec2 describe-vpcs --region "$AWS_REGION" --query 'length(Vpcs)' --output text
aws ec2 describe-nat-gateways --region "$AWS_REGION" --filter Name=state,Values=pending,available,deleting --query 'length(NatGateways)' --output text
aws ec2 describe-instances --region "$AWS_REGION" --filters Name=instance-state-name,Values=pending,running,stopping,stopped --query 'length(Reservations[].Instances[])' --output text
aws elbv2 describe-load-balancers --region "$AWS_REGION" --query 'length(LoadBalancers)' --output text
aws ec2 describe-addresses --region "$AWS_REGION" --query 'length(Addresses)' --output text
aws ec2 describe-volumes --region "$AWS_REGION" --query 'length(Volumes)' --output text
aws ec2 describe-snapshots --region "$AWS_REGION" --owner-ids self --query 'length(Snapshots)' --output text
aws cloudwatch describe-alarms --region "$AWS_REGION" --query 'length(MetricAlarms)' --output text
```

Account-wide bucket count (bucket existence alone does not establish state or event retention):

```sh
aws s3api list-buckets --query 'length(Buckets)' --output text
```

If the region or account has other projects, use the AWS console or permitted read-only descriptions to identify ownership and billable lifetime. Counts do not prove which resources belong to Elastiflix. Review Cost Explorer and Budgets in the console for all regions and retained resources; budget alerts do not cap charges. Do not send billing account data or resource details unless comfortable doing so.

## Still needed for a complete baseline

The owner or authorized operator must separately identify staging/production clusters, exact versions and add-ons; roles and access boundaries; state backend and versioning/locking without exposing state contents; backup status and restore evidence; secrets/key identifiers without exposing values; S3 retention and versioning; budgets, spend and notification delivery; DNS, certificates, logs and alerts. Record resource ownership, region, collection date, limitations and evidence in a secure location. Inspect more than one region if resources may exist elsewhere. All commands above are listings; they do not test permissions, recovery, availability, event retention or security controls and are not a Terraform plan. No apply, teardown, migration or paid deployment is authorized by this runbook.

## Optional: one-batch selected counts on Windows

The separate `scripts/aws-read-only-inventory.py` uses AWS CLI v2 and the locally authenticated account. It prints the account number locally and requires typing `YES` before scanning; stop if the account is wrong. With AWS CLI v2 and Python 3 installed, from the repository root run:

```powershell
py -3 scripts/aws-read-only-inventory.py
```

It queries selected resource **counts in Ohio only** (`us-east-2`); it does not enumerate or query other regions or account-wide services. It prints no resource IDs, secrets, contents, or ARNs. It makes read-only API calls which may be logged and can incur API-related charges; check the account before running. It may take a few minutes and can be stopped with Ctrl+C. It never changes or deletes resources, never runs Terraform, and does not read state object contents. Do not send credentials, token values or state contents. The account ID is printed for local confirmation; sharing it is optional.

`UNKNOWN`, an error or an interrupted run is not zero. This remains **partial**: it omits some billable services and resource types, disabled or inaccessible regions, ownership, actual charges, credits, data contents, security settings and recovery evidence. Continue to review Billing separately. Successful resource counts do not authorize teardown or prove a complete inventory. Existing Terraform state and backups must not be modified.
