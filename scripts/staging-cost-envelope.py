#!/usr/bin/env python3
"""Offline, operator-supplied monthly cost envelope; not a quote or spending cap."""
import argparse
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import json
import re
from pathlib import Path
import sys

# Every category must be explicitly estimated, including zero estimates.
CATEGORIES = (
    'existing_account_charges', 'eks', 'compute', 'ebs_and_snapshots',
    'nat_and_public_ipv4', 'load_balancers', 'transfer_and_requests',
    's3_and_versions', 'kms_and_secrets', 'logging_metrics_and_alerts',
    'cloudfront_and_waf', 'other_services_taxes_support',
)
CENT = Decimal('0.01')


def money(value):
    # Decimal strings avoid binary rounding; limit arithmetic and reject nonfinite values.
    if not isinstance(value, str) or len(value) > 24 or not re.fullmatch(r'[0-9]+(?:\.[0-9]{1,6})?', value):
        raise ValueError('amounts must be decimal strings')
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError('invalid decimal amount') from None
    if not amount.is_finite() or amount < 0 or amount > Decimal('1000000'):
        raise ValueError('amount outside supported range')
    if amount.as_tuple().exponent < -6:
        raise ValueError('at most six decimal places are supported')
    return amount


def calculate(document):
    if not isinstance(document, dict) or set(document) != {'currency', 'budget_target', 'contingency', 'categories'}:
        raise ValueError('expected currency, budget_target, contingency and categories')
    if document['currency'] != 'USD':
        raise ValueError('only USD estimates are supported')
    categories = document['categories']
    if not isinstance(categories, dict) or set(categories) != set(CATEGORIES):
        raise ValueError('all and only the required categories must be provided')
    amounts = {name: money(categories[name]) for name in CATEGORIES}
    budget = money(document['budget_target'])
    contingency = money(document['contingency'])
    total = sum(amounts.values(), Decimal(0)) + contingency
    # Round cost upward, never down, for a conservative displayed comparison.
    displayed = total.quantize(CENT, rounding=ROUND_CEILING)
    return displayed, budget, amounts, contingency


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('estimate', type=Path, help='JSON file with operator-reviewed monthly USD estimates')
    args = parser.parse_args()
    try:
        with args.estimate.open(encoding='utf-8') as stream:
            document = json.load(stream, object_pairs_hook=unique_object,
                                 parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite value')))
        total, target, amounts, contingency = calculate(document)
    except (OSError, ValueError, TypeError, RecursionError):
        print('Invalid or unreadable estimate; no calculation performed.', file=sys.stderr)
        return 2
    for category, amount in amounts.items():
        print(f'{category}: ${amount}')
    print(f'contingency: ${contingency}')
    print(f'Estimated monthly total (rounded up): ${total:.2f}')
    print(f'Operator-entered monthly target: ${target}')
    print('Comparison: ' + ('ABOVE target' if total > target else 'at or below target'))
    print('Arithmetic only: estimates, completeness and account charges are not verified; this is not approval, a price quote or a spend cap.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
