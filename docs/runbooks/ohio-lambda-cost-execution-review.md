# Ohio Lambda cost-auditor execution review — planning only

## Owner-reported checks

At checkout `eed6580`, the owner reported 13 cost-inventory/optimizer tests and 3 readiness tests passed. The cost-inventory module was initialized with backend disabled and Terraform validated with AWS provider 5.100.0; Terraform CLI version was not shown in this run. The read-only account-confirmed Ohio check reported **Compute Optimizer Inactive**, zero EC2 instances and EBS volumes, and zero SNS topics and confirmed email subscriptions. The existing `$1` monthly budget reported actual `$0.0` and forecast `$1.062`; its values can lag and are not a complete current bill or a hard limit. The earlier $50 account-wide budget was approved as a target but its existence/configuration and email delivery are unverified; preserve the $1 budget. The current state bucket and all existing resources, secrets and state must remain untouched.

These are owner-reported results, not independent AWS audit. No Lambda, SNS, role, subscription or enrollment was created by the checks. Empty Project-tag matches reflect the absence of EC2/EBS in the selected count, not evidence that future node, root volume or PVC tagging will be correct. The module remains unwired and its event schedule and optimizer opt-in both default off.

## Proposed scope after review — no action yet

- One **new**, uniquely named Ohio SNS standard topic and confirmed email subscription. No Ohio topic was reported by the owner, and the existing Lambda module requires a separately supplied topic ARN; it does not create a topic. Select the recipient privately, do not post it or commit it, and confirm the subscription and actual delivery. SNS messages in optimizer mode include resource IDs, not ARNs, so review recipient confidentiality. Review SSE choice and required KMS permissions before configuration.
- One new Lambda with its dedicated IAM role/policy; the current candidate uses Python 3.12, **x86_64 default**, 128 MiB, timeout 60 seconds, one reserved concurrency and no VPC attachment. IAM limits discovery to Ohio, SNS publication to the reviewed topic, and allows Compute Optimizer read APIs only when explicitly enabled. API responses and effective policies still require live verification. It does not resize, stop, delete or enroll resources.
- One 14-day log group, disabled-by-default EventBridge scheduled rule/target and Lambda invocation permission, plus one CloudWatch standard metric alarm. Inspect exact generated IAM policies, trust and source ARN. Alarm observes errors but cannot detect all missed schedules or failed email delivery. Do not rely on absence of alerts as success; add and validate delivery/schedule monitoring in a later reviewed change.
- A separate **account-only** Compute Optimizer opt-in would be a mutating account change and can create an AWS service-linked role. Review existing organization/account settings and explicitly exclude member-account enrollment or Compute Optimizer automation. No paid enhanced infrastructure metrics preference should be enabled without separate review. See [AWS service-linked-role documentation](https://docs.aws.amazon.com/compute-optimizer/latest/ug/using-service-linked-roles.html). Recommendation availability is not guaranteed: AWS documents at least 30 hours of EC2 metric data and 30 consecutive attached-running hours for EBS, so a short-lived demo may yield nothing. [AWS requirements](https://docs.aws.amazon.com/compute-optimizer/latest/ug/requirements.html).
- Deployment needs a reviewed isolated root/state and backend recovery first; neither the new empty state bucket nor existing state may be used until its open IAM, backup and recovery gates are satisfied. Review a fresh saved plan including topic, subscription, Lambda, IAM, log group, rule, target, permission and alarm. Existing IAM, state, SNS, budgets, secrets, logs and resources must not be imported, altered or deleted by accident. Prepare source/ZIP hash, identities, exact tags, safe rollback, billing and notification tests in the same change review. The owner can enter an approved email locally; never request credentials or paste state.

## Illustrative incremental monthly cost, not a quote or cap

Assume 30 Lambda invocations, each 60 seconds at 128 MiB x86, one 64-KiB-or-smaller SNS publication and one email per invocation, one standard metric alarm for a full month, 0.001 GB logs ingested and 0.001 GB-month stored. Assume no credits or free tier, no retries, no other messages or charges. A disabled schedule produces no scheduled invokes, but an existing alarm/log group can still cost money. These quantities are examples, not observed usage.

| Item | Calculation | USD |
|---|---:|---:|
| Lambda compute | 30 × 60 s × 0.125 GiB × $0.0000166667/GB-s | 0.003750 |
| Lambda requests | 30 × $0.20/1,000,000 | 0.000006 |
| SNS publishes | 30 × $0.50/1,000,000 | 0.000015 |
| SNS email deliveries | 30 × $2/100,000 | 0.000600 |
| One standard alarm | 1 × assumed $0.10/month | 0.100000 |
| Log ingestion | 0.001 GB × $0.50/GB | 0.000500 |
| Log storage | 0.001 GB-month × $0.03/GB-month | 0.000030 |
| **Named-row subtotal** | | **0.104901** |

The published Ohio Lambda and SNS rates and CloudWatch log rates are on [Lambda pricing](https://aws.amazon.com/lambda/pricing/), [SNS pricing](https://aws.amazon.com/sns/pricing/) and [CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/). The $0.10 alarm assumption is illustrative from AWS's US East standard-alarm example; verify the current Ohio rate and billing terms. Compute Optimizer's 14-/32-day preferences are documented with no additional charge; enhanced 93-day metrics are paid. [Rightsizing preferences](https://docs.aws.amazon.com/compute-optimizer/latest/ug/rightsizing-preferences.html). Account eligibility and existing allowance consumption are unknown; no free allowance was subtracted.

**Excluded from subtotal:** actual or additional account spending, extra Lambda invocations/initialization/retries, EventBridge schedule delivery/retries, SNS subscription confirmation, alarm notifications, other SNS requests, KMS key/request charges if topic encryption uses KMS, CloudWatch queries and extra logs, paid Compute Optimizer preferences, deployment and IAM/API requests, state storage/backup, transfers, tax and support. Reconfirm actual Ohio pricing and usage before changes. This subtotal is neither a forecast nor proof that the **account-wide** $50 budget can be met. Alerts do not stop charges.

## Gates before any live change

1. Approve an isolated state/independent recovery solution and retain the existing state, empty primary bucket and backups. No state upload or backend initialization until that gate is satisfied.
2. Check current charges, $1 budget notifications, account eligibility and the proposed $50 budget/recipient. Decide whether to add a separate budget without replacing the existing one; test delivery. Do not claim alerts are spending caps.
3. Review account-only Optimizer enrollment, expected AWS-managed role, resource and metrics eligibility, disabled paid options and privacy. Do not enable automation or alter resources.
4. Build the reviewed Lambda package and isolated root with a new SNS topic, private recipient and disabled schedule; validate provider versions, analyze exact plan/cost and IAM, then obtain grouped authorization for the specific changes. The current candidate has not been planned or applied in AWS.
5. If separately authorized and provisioned, confirm the SNS subscription and test only a controlled invocation and notification; verify IAM denied out-of-scope/destructive actions, no data leakage, failure alarm, delivery and costs. Optimizer can legitimately report inactive/insufficient data. Review before enabling schedule. No step here authorizes changes to EKS, EBS, backups or secrets.

### Encrypted topic and alarm delivery caveat

The optional Lambda identity-side KMS policy now has a same-account Ohio key restriction and SNS topic encryption-context condition. It is an **unvalidated candidate**, not a key policy or topic setup, and does not establish effective authorization. CloudWatch's alarm action is a distinct service publisher: its SNS topic and KMS key policies must independently allow delivery. For an encrypted topic, AWS-managed SNS key policy cannot be edited; review whether a customer-managed key and a service-specific key policy are required, including added cost and key retention. Test success and failure for both Lambda publishing and CloudWatch alarm delivery before treating email alerts as operational. No key, topic, policy or alarm was created or modified.
