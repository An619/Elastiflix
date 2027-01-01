#!/usr/bin/env python3
"""Read-only Ohio and account budget checks for the Lambda candidate.

Prints counts and status only, never ARNs, email addresses or secret values.
Does not opt in, invoke Lambda, send email, or change AWS resources.
"""
import json
import re
import subprocess
import sys

REGION = 'us-east-2'
TAG = 'elastiflix-staging'


def query(args, region=REGION, runner=subprocess.run):
    command = ['aws', *args, '--region', region, '--output', 'json', '--no-cli-pager',
               '--cli-connect-timeout', '5', '--cli-read-timeout', '30']
    try:
        result = runner(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        encoding='utf-8', text=True, timeout=120, check=False)
        if result.returncode:
            return None
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def items(obj, key):
    if not isinstance(obj, dict) or not isinstance(obj.get(key), list):
        raise ValueError('invalid AWS response')
    return obj[key]


def tagged(resource):
    tags = resource.get('Tags', [])
    if not isinstance(tags, list):
        raise ValueError('invalid tags')
    return any(isinstance(t, dict) and t.get('Key') == 'Project' and t.get('Value') == TAG for t in tags)


def run(ask=input, output=print, runner=subprocess.run):
    identity = query(['sts', 'get-caller-identity'], runner=runner)
    account = identity.get('Account') if isinstance(identity, dict) else None
    if not isinstance(account, str) or not re.fullmatch(r'[0-9]{12}', account):
        output('Unable to verify account. Stopped without additional checks.')
        return 2
    output(f'Account (confirm locally): {account}')
    if ask('Is this the intended account? Type YES: ').strip() != 'YES':
        output('Stopped without additional checks.')
        return 2
    failures = []

    status = query(['compute-optimizer', 'get-enrollment-status'], runner=runner)
    if isinstance(status, dict) and status.get('status') in ('Active', 'Inactive', 'Pending', 'Failed'):
        output(f"Compute Optimizer enrollment: {status['status']}")
    else:
        output('Compute Optimizer enrollment: UNKNOWN (permission, availability or API error)')
        failures.append('optimizer')

    instances = query(['ec2', 'describe-instances', '--filters',
                       'Name=instance-state-name,Values=pending,running,stopping,stopped'], runner=runner)
    volumes = query(['ec2', 'describe-volumes'], runner=runner)
    for name, response, key in [('EC2 instances', instances, 'Reservations'), ('EBS volumes', volumes, 'Volumes')]:
        try:
            resources = items(response, key)
            if key == 'Reservations':
                resources = [item for reservation in resources for item in items(reservation, 'Instances')]
            if any(not isinstance(resource, dict) for resource in resources):
                raise ValueError('invalid resource')
            matches = sum(tagged(resource) for resource in resources)
            output(f'{name}: {len(resources)} total; {matches} match exact Project={TAG}')
        except (ValueError, TypeError):
            output(f'{name}: UNKNOWN (permission or API error)')
            failures.append(name)

    topics = query(['sns', 'list-topics'], runner=runner)
    subscriptions = query(['sns', 'list-subscriptions'], runner=runner)
    try:
        topic_count = len(items(topics, 'Topics'))
        subs = items(subscriptions, 'Subscriptions')
        # Confirmed SNS email subscriptions have an ARN; pending ones do not.
        # This is an account/region count, not evidence for a particular topic.
        if any(not isinstance(s, dict) for s in subs):
            raise ValueError('invalid subscription')
        confirmed = sum(s.get('Protocol') in ('email', 'email-json') and
                        isinstance(s.get('SubscriptionArn'), str) and
                        s['SubscriptionArn'].startswith(f'arn:aws:sns:{REGION}:{account}:')
                        for s in subs)
        output(f'Ohio SNS topics: {topic_count}; confirmed email subscriptions: {confirmed} (not topic-specific)')
    except (ValueError, TypeError):
        output('Ohio SNS topics/subscriptions: UNKNOWN (permission or API error)')
        failures.append('sns')

    budgets = query(['budgets', 'describe-budgets', '--account-id', account], region='us-east-1', runner=runner)
    try:
        entries = items(budgets, 'Budgets')
        relevant = [x for x in entries if isinstance(x, dict) and x.get('BudgetName') == 'Monthly-$1-budget']
        if len(relevant) != 1:
            output('Existing $1 budget: not found or ambiguous; review in AWS')
            failures.append('budget')
        else:
            entry = relevant[0]
            limit = entry.get('BudgetLimit', {})
            spending = entry.get('CalculatedSpend', {})
            actual = spending.get('ActualSpend', {})
            forecast = spending.get('ForecastedSpend', {})
            output(f"Existing $1 budget limit: {limit.get('Amount', 'UNKNOWN')} {limit.get('Unit', '')}; "
                   f"actual: {actual.get('Amount', 'UNKNOWN')}; forecast: {forecast.get('Amount', 'UNKNOWN')}")
    except (ValueError, TypeError, AttributeError):
        output('Budget: UNKNOWN (permission or API error)')
        failures.append('budget')

    output('Counts are partial and not proof of permissions, delivery, resource waste, current bill, eligibility or zero cost.')
    output('SNS subscription counts do not identify or authorize a topic. No Lambda was invoked or AWS resource changed.')
    if failures:
        output('One or more checks are UNKNOWN; do not treat as zero or proceed without review.')
        return 1
    return 0


if __name__ == '__main__':
    try:
        sys.exit(run())
    except (EOFError, KeyboardInterrupt):
        print('\nStopped.')
        sys.exit(2)
