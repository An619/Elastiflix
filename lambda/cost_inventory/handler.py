"""Ohio-only, read-only resource inventory notification. Never changes resources.

A count is not a bill, proof of waste, or permission to delete. Failures must
raise so CloudWatch can report an error; do not report partial results as zero.
"""
import os

REGION = "us-east-2"


def list_field(value, key):
    if not isinstance(value, dict) or not isinstance(value.get(key), list):
        raise ValueError("Malformed AWS response")
    return value[key]


def count_items(client, operation, collection, **kwargs):
    return sum(len(list_field(page, collection)) for page in client.get_paginator(operation).paginate(**kwargs))


def inventory(eks, ec2, elbv2):
    clusters = count_items(eks, "list_clusters", "clusters")
    nats = count_items(ec2, "describe_nat_gateways", "NatGateways",
                       Filter=[{"Name": "state", "Values": ["pending", "available", "deleting"]}])
    load_balancers = count_items(elbv2, "describe_load_balancers", "LoadBalancers")
    available_volumes = count_items(ec2, "describe_volumes", "Volumes",
                                   Filters=[{"Name": "status", "Values": ["available"]}])
    reservations = ec2.get_paginator("describe_instances").paginate(
        Filters=[{"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}])
    instances = sum(len(list_field(reservation, "Instances")) for page in reservations
                    for reservation in list_field(page, "Reservations"))
    addresses = list_field(ec2.describe_addresses(), "Addresses")
    if any(not isinstance(address, dict) for address in addresses):
        raise ValueError("Malformed AWS response")
    unattached_ips = sum(1 for address in addresses if not address.get("AssociationId"))
    return {"eks_clusters": clusters, "nat_gateways": nats, "load_balancers": load_balancers,
            "ec2_instances": instances, "unattached_elastic_ips": unattached_ips,
            "available_ebs_volumes": available_volumes}


def lambda_handler(event, context):
    # Runtime-provided SDK; never accept account, region, topic or commands from
    # the event payload. The execution role and SNS topic are configured by IaC.
    import boto3
    expected = os.environ.get("EXPECTED_ACCOUNT_ID", "")
    topic = os.environ.get("NOTIFICATION_TOPIC_ARN", "")
    if len(expected) != 12 or not expected.isascii() or not expected.isdigit() or not topic.startswith(
            f"arn:aws:sns:{REGION}:{expected}:"):
        raise RuntimeError("Invalid inventory configuration")
    try:
        sts = boto3.client("sts", region_name=REGION)
        if sts.get_caller_identity().get("Account") != expected:
            raise RuntimeError("Unexpected account")
        counts = inventory(boto3.client("eks", region_name=REGION), boto3.client("ec2", region_name=REGION),
                           boto3.client("elbv2", region_name=REGION))
        message = ("Ohio resource inventory for cost review (counts only):\n" +
                   "\n".join(f"{name}: {value}" for name, value in counts.items()) +
                   "\nCounts are not a bill or proof resources are idle. Check ownership, backups and live "
                   "costs before any action. This notice does not stop or delete resources.")
        boto3.client("sns", region_name=REGION).publish(TopicArn=topic, Subject="Elastiflix Ohio cost review", Message=message)
        return {"status": "sent", "region": REGION}
    except Exception:
        # Never include SDK errors, account details, identifiers or event data.
        raise RuntimeError("Cost inventory failed; inspect authorized AWS monitoring") from None
