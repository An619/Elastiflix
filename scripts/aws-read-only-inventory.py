#!/usr/bin/env python3
"""Selected Ohio AWS resource counts only. Read the runbook before using.

Uses local AWS CLI credentials without reading or writing credential files.
No resources are created, modified or deleted. Results are intentionally
partial and no command exports resource IDs, secret values or state contents.
"""
import json
import re
import subprocess
import sys

BOOTSTRAP_REGION = "us-east-2"
REGIONAL = (
    ("EKS clusters", ("eks", "list-clusters"), "length(clusters)"),
    ("EC2 instances", ("ec2", "describe-instances", "--filters", "Name=instance-state-name,Values=pending,running,stopping,stopped"), "length(Reservations[].Instances[])"),
    ("NAT gateways", ("ec2", "describe-nat-gateways", "--filter", "Name=state,Values=pending,available,deleting"), "length(NatGateways)"),
    ("ELBv2 load balancers", ("elbv2", "describe-load-balancers"), "length(LoadBalancers)"),
    ("Classic load balancers", ("elb", "describe-load-balancers"), "length(LoadBalancerDescriptions)"),
    ("EBS volumes", ("ec2", "describe-volumes"), "length(Volumes)"),
    ("Elastic IPs", ("ec2", "describe-addresses"), "length(Addresses)"),
    ("Owned EBS snapshots", ("ec2", "describe-snapshots", "--owner-ids", "self"), "length(Snapshots)"),
    ("Secrets Manager secrets", ("secretsmanager", "list-secrets"), "length(SecretList)"),
    ("CloudWatch log groups", ("logs", "describe-log-groups"), "length(logGroups)"),
)


def query(args, expression, region, runner=subprocess.run):
    command = ["aws", *args, "--region", region, "--query", expression,
               "--output", "json", "--no-cli-pager", "--cli-connect-timeout", "5", "--cli-read-timeout", "20"]
    try:
        result = runner(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        text=True, encoding="utf-8", timeout=90, check=False)
        if result.returncode != 0:
            return None
        return json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def count(value):
    return str(value) if type(value) is int and value >= 0 else "UNKNOWN"


def run_inventory(ask=input, output=print, runner=subprocess.run):
    account = query(("sts", "get-caller-identity"), "Account", BOOTSTRAP_REGION, runner)
    if not isinstance(account, str) or not re.fullmatch(r"\d{12}", account):
        output("Unable to verify AWS account; stopping without inventory.")
        return 2
    output(f"AWS account: {account} (shown locally for confirmation)")
    if ask("Is this the intended account? Type YES to continue: ").strip() != "YES":
        output("Stopped; no inventory performed.")
        return 2
    # The owner requested Ohio only; do not enumerate or scan other regions.
    region = BOOTSTRAP_REGION
    unknown = False
    output(f"\n{region} (Ohio only)")
    for label, args, expression in REGIONAL:
        value = count(query(args, expression, region, runner))
        unknown |= value == "UNKNOWN"
        output(f"  {label}: {value}")
    output("\nPartial inventory only; UNKNOWN is not zero. Billing, account-wide services, other regions, ownership, retention and recovery are not verified.")
    return 1 if unknown else 0


if __name__ == "__main__":
    try:
        sys.exit(run_inventory())
    except (EOFError, KeyboardInterrupt):
        print("\nStopped; inventory may be incomplete.", file=sys.stderr)
        sys.exit(2)
