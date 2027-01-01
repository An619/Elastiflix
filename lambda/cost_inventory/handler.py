"""Ohio-only, read-only resource inventory notification. Never changes resources.

A count is not a bill, proof of waste, or permission to delete. Failures must
raise so CloudWatch can report an error; do not report partial results as zero.
"""
import os
import re
import math


REGION = "us-east-2"


def list_field(value, key):
    if not isinstance(value, dict) or not isinstance(value.get(key), list):
        raise ValueError("Malformed AWS response")
    return value[key]


def count_items(client, operation, collection, **kwargs):
    return sum(len(list_field(page, collection)) for page in client.get_paginator(operation).paginate(**kwargs))


def inventory(eks, ec2, elbv2, classic_elb):
    clusters = count_items(eks, "list_clusters", "clusters")
    nats = count_items(ec2, "describe_nat_gateways", "NatGateways",
                       Filter=[{"Name": "state", "Values": ["pending", "available", "deleting"]}])
    load_balancers = count_items(elbv2, "describe_load_balancers", "LoadBalancers")
    classic_load_balancers = count_items(classic_elb, "describe_load_balancers", "LoadBalancerDescriptions")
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
            "classic_load_balancers": classic_load_balancers, "ec2_instances": instances, "unattached_elastic_ips": unattached_ips,
            "available_ebs_volumes": available_volumes}


def optimizer_pages(operation, account, project):
    """Manually follow Compute Optimizer nextToken; fail on partial/error pages."""
    args = {"accountIds": [account], "filters": [{"name": "tag:Project", "values": [project]}]}
    seen = set()
    for _ in range(100):
        page = operation(**args)
        if not isinstance(page, dict) or page.get("errors"):
            raise ValueError("Optimizer returned an incomplete page")
        yield page
        token = page.get("nextToken")
        if token is None:
            return
        if not isinstance(token, str) or not token or token in seen:
            raise ValueError("Invalid optimizer pagination token")
        seen.add(token)
        args["nextToken"] = token
    raise ValueError("Optimizer page limit exceeded")


def _resource_id(value, account, kind):
    if not isinstance(value, str):
        raise ValueError("Missing resource identity")
    pattern = (rf"arn:aws:ec2:{REGION}:{account}:{kind}/" +
               (r"(i-[0-9a-f]{8}(?:[0-9a-f]{9})?)" if kind == "instance" else
                r"(vol-[0-9a-f]{8}(?:[0-9a-f]{9})?)"))
    match = re.fullmatch(pattern, value)
    if not match:
        raise ValueError("Unexpected resource account or region")
    return match.group(1)


def _instance_type(value):
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9.-]{1,32}", value):
        return value
    return "unavailable"


def _estimated_savings(option):
    opportunity = option.get("savingsOpportunity") or {}
    estimate = opportunity.get("estimatedMonthlySavings") or {}
    value = estimate.get("value")
    currency = estimate.get("currency")
    if (isinstance(value, (int, float)) and not isinstance(value, bool) and
            math.isfinite(value) and value >= 0 and currency == "USD"):
        return f"; indicative savings ${value:.2f}/month"
    return "; savings unavailable"


def _volume_configuration(config):
    if not isinstance(config, dict):
        return "unavailable"
    typ = _instance_type(config.get("volumeType"))
    def num(key):
        n = config.get(key)
        return str(n) if type(n) is int and 0 <= n <= 1000000000 else "unknown"
    return (f"{typ}, {num('volumeSize')} GiB, "
            f"{num('volumeBaselineIOPS')} baseline IOPS, "
            f"{num('volumeBaselineThroughput')} baseline throughput")


def optimizer_report(client, account, project):
    """Read-only project-tagged recommendations; does not infer missing findings."""
    status = client.get_enrollment_status().get("status")
    if status != "Active":
        # Missing/unknown enrollment is not a clean audit or a cost estimate.
        if status not in ("Inactive", "Pending", "Failed"):
            raise ValueError("Unexpected optimizer enrollment status")
        return [f"Compute Optimizer unavailable: enrollment {status}; recommendations unknown."]
    lines = []
    total = 0
    for page in optimizer_pages(client.get_ec2_instance_recommendations, account, project):
        for item in list_field(page, "instanceRecommendations"):
            if not isinstance(item, dict):
                raise ValueError("Malformed instance recommendation")
            finding = item.get("finding")
            if finding not in ("Overprovisioned", "Underprovisioned"):
                continue
            rid = _resource_id(item.get("instanceArn"), account, "instance")
            options = item.get("recommendationOptions") or []
            if not isinstance(options, list):
                raise ValueError("Malformed instance options")
            option = options[0] if options and isinstance(options[0], dict) else {}
            line = (f"EC2 {rid}: {finding}; {_instance_type(item.get('currentInstanceType'))} -> "
                    f"{_instance_type(option.get('instanceType'))}{_estimated_savings(option)}")
            total += 1
            if len(lines) < 50:
                lines.append(line)
    for page in optimizer_pages(client.get_ebs_volume_recommendations, account, project):
        for item in list_field(page, "volumeRecommendations"):
            if not isinstance(item, dict):
                raise ValueError("Malformed volume recommendation")
            if item.get("finding") != "NotOptimized":
                continue
            rid = _resource_id(item.get("volumeArn"), account, "volume")
            # NotOptimized can indicate cost or performance; savings do not
            # establish undersizing and no volume is ever treated as disposable.
            total += 1
            options = item.get("volumeRecommendationOptions") or []
            if not isinstance(options, list):
                raise ValueError("Malformed volume options")
            option = options[0] if options and isinstance(options[0], dict) else {}
            if len(lines) < 50:
                lines.append(f"EBS {rid}: NotOptimized; {_volume_configuration(item.get('currentConfiguration'))} -> "
                             f"{_volume_configuration(option.get('configuration'))}{_estimated_savings(option)}; "
                             "review performance and data before any change.")
    if not total:
        return ["No matching EC2/EBS findings returned; insufficient data, absent tags or unsupported resources are possible. This is not proof of right-sizing."]
    if total > len(lines):
        lines.append(f"Additional findings not shown: {total - len(lines)}; review in AWS console.")
    return lines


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
                           boto3.client("elbv2", region_name=REGION), boto3.client("elb", region_name=REGION))
        enabled = os.environ.get("OPTIMIZER_ENABLED", "false")
        project = os.environ.get("OPTIMIZER_PROJECT_TAG", "")
        if enabled not in ("true", "false"):
            raise ValueError("Invalid optimizer setting")
        if enabled == "true":
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", project):
                raise ValueError("Invalid optimizer project tag")
            sizing = optimizer_report(boto3.client("compute-optimizer", region_name=REGION), expected, project)
        else:
            sizing = ["Compute Optimizer recommendations disabled; right-sizing unknown."]
        message = ("Ohio resource inventory for cost review (counts only):\n" +
                   "\n".join(f"{name}: {value}" for name, value in counts.items()) +
                   "\nCounts are not a bill or proof resources are idle. Check ownership, backups and live "
                   "costs before any action. This notice does not stop or delete resources.\n\n" +
                   "Right-sizing recommendations (Project tag only; not a bill):\n" + "\n".join(sizing))
        boto3.client("sns", region_name=REGION).publish(TopicArn=topic, Subject="Elastiflix Ohio cost review", Message=message)
        return {"status": "sent", "region": REGION}
    except Exception:
        # Never include SDK errors, account details, identifiers or event data.
        raise RuntimeError("Cost inventory failed; inspect authorized AWS monitoring") from None
