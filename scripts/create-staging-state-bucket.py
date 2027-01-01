#!/usr/bin/env python3
"""Candidate for one empty Ohio state bucket; never handles or uploads Terraform state.

Without --create this performs no AWS calls. See the runbook before any use.
"""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

REGION = "us-east-2"


class Stop(Exception):
    pass


def call(args, runner=subprocess.run):
    cmd = ["aws", *args, "--region", REGION, "--output", "json", "--no-cli-pager"]
    try:
        result = runner(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, text=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Stop("AWS call failed or timed out; outcome may be ambiguous. Do not retry automatically.") from exc
    if result.returncode:
        raise Stop("AWS call failed; outcome may be ambiguous. Do not retry automatically.")
    try:
        return json.loads(result.stdout) if result.stdout.strip() else {}
    except ValueError as exc:
        raise Stop("Unexpected AWS response; stop and investigate without retrying.") from exc


def policy_for(bucket):
    return {"Version": "2012-10-17", "Statement": [{"Sid": "DenyInsecureTransport", "Effect": "Deny",
        "Principal": "*", "Action": "s3:*", "Resource": [f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"],
        "Condition": {"Bool": {"aws:SecureTransport": "false"}}}]}


def record(path, account, bucket):
    # Persist the intended name before the create call, including on ambiguous
    # failures. Exclusive creation prevents silently replacing another record.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"account": account, "region": REGION, "bucket": bucket,
                   "note": "Creation may be incomplete or ambiguous. Never assume ownership; do not retry blindly."}, f)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())


def create(account, bucket, invoke=call):
    """Only call after the operator confirmed identity and the name was recorded."""
    if not re.fullmatch(r"[0-9]{12}", account) or not re.fullmatch(r"elastiflix-staging-state-[a-f0-9]{24}", bucket):
        raise Stop("Invalid account or generated bucket name.")
    if invoke(["sts", "get-caller-identity"]).get("Account") != account:
        raise Stop("AWS account changed; no bucket create attempted.")
    # Never continue after any nonzero/ambiguous create result. In particular,
    # do not adopt or configure an existing bucket, even if owned by the account.
    invoke(["s3api", "create-bucket", "--bucket", bucket, "--create-bucket-configuration", f"LocationConstraint={REGION}"])
    owner = ["--bucket", bucket, "--expected-bucket-owner", account]
    public = {"BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True}
    ownership = {"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]}
    encryption = {"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]}
    invoke(["s3api", "put-public-access-block", *owner, "--public-access-block-configuration", json.dumps(public)])
    invoke(["s3api", "put-bucket-ownership-controls", *owner, "--ownership-controls", json.dumps(ownership)])
    invoke(["s3api", "put-bucket-encryption", *owner, "--server-side-encryption-configuration", json.dumps(encryption)])
    invoke(["s3api", "put-bucket-versioning", *owner, "--versioning-configuration", json.dumps({"Status": "Enabled"})])
    invoke(["s3api", "put-bucket-policy", *owner, "--policy", json.dumps(policy_for(bucket))])
    if invoke(["s3api", "get-bucket-location", *owner]).get("LocationConstraint") != REGION:
        raise Stop("Bucket region verification failed; do not use the bucket.")
    if invoke(["s3api", "get-public-access-block", *owner]).get("PublicAccessBlockConfiguration") != public:
        raise Stop("Public access block verification failed; do not use the bucket.")
    if invoke(["s3api", "get-bucket-ownership-controls", *owner]).get("OwnershipControls") != ownership:
        raise Stop("Bucket ownership verification failed; do not use the bucket.")
    rules = invoke(["s3api", "get-bucket-encryption", *owner]).get("ServerSideEncryptionConfiguration", {}).get("Rules", [])
    if not rules or rules[0].get("ApplyServerSideEncryptionByDefault", {}).get("SSEAlgorithm") != "AES256":
        raise Stop("Encryption verification failed; do not use the bucket.")
    if invoke(["s3api", "get-bucket-versioning", *owner]).get("Status") != "Enabled":
        raise Stop("Versioning verification failed; do not use the bucket.")
    response = invoke(["s3api", "get-bucket-policy", *owner]).get("Policy", "")
    try:
        verified_policy = json.loads(response)
    except (TypeError, ValueError):
        raise Stop("Bucket policy verification failed; do not use the bucket.")
    if verified_policy != policy_for(bucket):
        raise Stop("Bucket policy verification failed; do not use the bucket.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create", action="store_true", help="create one new empty bucket after explicit confirmation")
    args = parser.parse_args()
    if not args.create:
        print("Preview only: no AWS calls. --create requires account and change confirmation; read the runbook first.")
        return 0
    try:
        account = call(["sts", "get-caller-identity"]).get("Account")
        if not isinstance(account, str) or not re.fullmatch(r"[0-9]{12}", account):
            raise Stop("Could not verify AWS account.")
        print(f"AWS account: {account}; region: {REGION}.")
        if input("Is this the intended account? Type YES: ").strip() != "YES":
            raise Stop("Stopped before creation.")
        print("This creates ONE new S3 bucket and configures public access, ownership, encryption, versioning and TLS policy.")
        print("Requests and retained objects can incur charges. No state or application data will be uploaded.")
        if input("Type CREATE EMPTY OHIO STATE BUCKET to proceed: ").strip() != "CREATE EMPTY OHIO STATE BUCKET":
            raise Stop("Stopped before creation.")
        bucket = "elastiflix-staging-state-" + secrets.token_hex(12)
        folder = Path(".secrets")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = folder / (bucket + "-creation.json")
        record(path, account, bucket)
        print(f"Creation record: {path}. If interrupted, do not rerun; inspect this exact name first.", flush=True)
        create(account, bucket)
        print("Empty bucket settings verified. Do not use for state yet: IAM, independent backup, recovery and cost gates remain open.")
        print("Allow for S3 versioning propagation before any future writes; verify again before use.")
        return 0
    except (Stop, OSError, EOFError, KeyboardInterrupt) as exc:
        print(f"STOP: {exc or 'Interrupted'}. Preserve any resources and the creation record; no automatic cleanup.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
