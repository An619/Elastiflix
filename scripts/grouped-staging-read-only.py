#!/usr/bin/env python3
"""Grouped, partial AWS staging preflight: read-only, Ohio inventory and account-wide budget.

Requires AWS CLI. One account confirmation applies only to this read-only run.
No Terraform, secret values, state contents, writes or other-region inventory.
"""
from decimal import Decimal, InvalidOperation
import importlib.util
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def hourly_price(response, instance_type):
    """Return one unambiguous, untiered USD hourly rate, otherwise None."""
    try:
        items = response['PriceList']
        if not isinstance(items, list) or not items:
            return None
        prices = set()
        for raw in items:
            obj = json.loads(raw)
            attributes = obj['product']['attributes']
            expected = price_attributes(instance_type)
            if not isinstance(attributes, dict) or any(attributes.get(key) != value for key, value in expected.items()):
                return None
            terms = obj['terms']['OnDemand']
            if not isinstance(terms, dict) or not terms:
                return None
            for term in terms.values():
                dimensions = term['priceDimensions']
                if not isinstance(dimensions, dict) or len(dimensions) != 1:
                    return None
                row = next(iter(dimensions.values()))
                if row.get('unit') != 'Hrs' or row.get('beginRange') != '0' or row.get('endRange') != 'Inf':
                    return None
                value = Decimal(row['pricePerUnit']['USD'])
                if not value.is_finite() or value <= 0 or value > 1000:
                    return None
                prices.add(value)
        return next(iter(prices)) if len(prices) == 1 else None
    except (AttributeError, KeyError, TypeError, ValueError, InvalidOperation):
        return None


def price_attributes(instance_type):
    return {'location':'US East (Ohio)', 'instanceType':instance_type, 'operatingSystem':'Linux',
            'tenancy':'Shared', 'capacitystatus':'Used', 'preInstalledSw':'NA'}


def pricing_args(instance_type):
    filters = price_attributes(instance_type)
    result = ['pricing', 'get-products', '--service-code', 'AmazonEC2', '--filters']
    result.extend(f'Type=TERM_MATCH,Field={key},Value={value}' for key, value in filters.items())
    return result


def run(ask=input, output=print):
    inventory = load('grouped_inventory', 'aws-read-only-inventory.py')
    costs = load('grouped_lambda_readiness', 'lambda-cost-readiness.py')
    identity = costs.query(['sts', 'get-caller-identity'])
    account = identity.get('Account') if isinstance(identity, dict) else None
    if not isinstance(account, str) or not re.fullmatch(r'[0-9]{12}', account):
        output('Unable to verify AWS account; stopped before inventory.')
        return 2
    output(f'AWS account (confirm locally; do not share): {account}')
    if ask('Is this the intended account? Type YES: ').strip() != 'YES':
        output('Stopped before inventory.')
        return 2

    # Each helper rechecks STS. Refuse to continue a helper if its account differs
    # from the one explicitly confirmed; do not log account IDs a second time.
    inventory_query = inventory.query
    def guarded_inventory(args, expression, region, runner=inventory.subprocess.run):
        result = inventory_query(args, expression, region, runner)
        if tuple(args[:2]) == ('sts', 'get-caller-identity') and result != account:
            return None
        return result
    inventory.query = guarded_inventory
    costs_query = costs.query
    def guarded_costs(args, region=costs.REGION, runner=costs.subprocess.run):
        result = costs_query(args, region, runner)
        if tuple(args[:2]) == ('sts', 'get-caller-identity') and (not isinstance(result, dict) or result.get('Account') != account):
            return None
        return result
    costs.query = guarded_costs
    def filtered(line):
        if line.startswith('AWS account:') or line.startswith('Account (confirm locally):'):
            return
        output(line)
    output('\n=== Ohio resource inventory ===')
    first = inventory.run_inventory(ask=lambda _: 'YES', output=filtered)
    if first == 2:
        output('Account confirmation changed or failed; stopped before further checks.')
        return 2
    output('\n=== Budget and notification readiness ===')
    second = costs.run(ask=lambda _: 'YES', output=filtered)
    if second == 2:
        output('Account confirmation changed or failed; stopped before further checks.')
        return 2
    output('\n=== Selected Ohio on-demand rates (partial) ===')
    prices = {}
    for instance in ('m7i-flex.large', 't4g.nano'):
        price = hourly_price(costs.query(pricing_args(instance), region='us-east-1'), instance)
        prices[instance] = price
        output(f'{instance} Linux shared hourly: ' + (f'${price} USD' if price is not None else 'UNKNOWN'))
    if all(price is not None for price in prices.values()):
        subtotal = Decimal(5) * (Decimal(2) * prices['m7i-flex.large'] + prices['t4g.nano'])
        output(f'Five-hour illustration, two workers plus one bastion: ${subtotal:.6f} USD (EC2 only)')
    output('Partial read-only data, not a bill, complete forecast, Free Tier determination, permission review, approval or spending cap.')
    output('EKS, NAT, IPs, EBS, S3, KMS, load balancers, transfer, logs, taxes, retained resources, other account charges and retests are excluded from the illustration.')
    if first or second or any(price is None for price in prices.values()):
        output('Result: INCOMPLETE; UNKNOWN is not zero. No AWS changes made.')
        return 1
    output('Result: selected checks completed; substantial staging and cost gates remain open. No AWS changes made.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(run())
    except (EOFError, KeyboardInterrupt):
        print('\nStopped; results may be incomplete.', file=sys.stderr)
        sys.exit(2)
