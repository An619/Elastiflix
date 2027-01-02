"""Grouped preflight tests with fake responses; no AWS calls."""
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('grouped_preflight', ROOT / 'scripts/grouped-staging-read-only.py')
group = importlib.util.module_from_spec(spec)
spec.loader.exec_module(group)


def product(instance, amount='0.1', unit='Hrs', end='Inf'):
    return json.dumps({'product': {'attributes': group.price_attributes(instance)},
                       'terms': {'OnDemand': {'x': {'priceDimensions': {'p': {
                           'unit': unit, 'beginRange': '0', 'endRange': end,
                           'pricePerUnit': {'USD': amount}}}}}}})


class GroupedPreflightTests(unittest.TestCase):
    def test_pricing_must_be_unambiguous_and_match_all_attributes(self):
        name = 'm7i-flex.large'
        self.assertEqual(group.hourly_price({'PriceList':[product(name)]}, name), Decimal('0.1'))
        for response in ({}, {'PriceList':[]}, {'PriceList':[product(name),product(name,'0.2')]},
                         {'PriceList':[product(name,unit='GB-Mo')]}, {'PriceList':[product(name,end='10')]},
                         {'PriceList':[product(name,amount='NaN')]}, {'PriceList':[product('t4g.nano')]},
                         {'PriceList':['not-json']}):
            with self.subTest(response=response): self.assertIsNone(group.hourly_price(response, name))
        self.assertEqual(group.pricing_args(name)[:4], ['pricing','get-products','--service-code','AmazonEC2'])

    def test_account_rejection_never_loads_or_runs_resource_queries(self):
        class FakeCosts:
            def query(self, args):
                self.calls = getattr(self, 'calls', []) + [args]
                return {'Account':'123456789012'}
        class FakeInventory: pass
        costs = FakeCosts(); inventory = FakeInventory(); lines=[]
        with patch.object(group, 'load', side_effect=[inventory, costs]):
            self.assertEqual(group.run(ask=lambda _: 'NO', output=lines.append), 2)
        self.assertEqual(costs.calls, [['sts','get-caller-identity']])
        self.assertIn('Stopped before inventory.', lines)

    def test_existing_helpers_confirm_account_again_and_group_outputs(self):
        class Inventory:
            class subprocess: run = None
            def query(self, args, expression, region, runner=None): return '123456789012'
            def run_inventory(self, ask, output):
                self.checked = self.query(('sts','get-caller-identity'), 'Account', 'us-east-2')
                output('AWS account: 123456789012 (shown locally for confirmation)')
                output('  EKS clusters: 0')
                return 0
        class Costs:
            REGION='us-east-2'
            class subprocess: run = None
            def query(self, args, region='us-east-2', runner=None):
                if args[:2] == ['sts','get-caller-identity']: return {'Account':'123456789012'}
                name='m7i-flex.large' if any('m7i-flex.large' in x for x in args) else 't4g.nano'
                return {'PriceList':[product(name)]}
            def run(self, ask, output):
                self.checked = self.query(['sts','get-caller-identity'])
                output('Account (confirm locally): 123456789012')
                output('Existing $1 budget: synthetic')
                return 0
        inv=Inventory(); costs=Costs(); output=[]; prompts=[]
        with patch.object(group,'load',side_effect=[inv,costs]):
            self.assertEqual(group.run(ask=lambda prompt: prompts.append(prompt) or 'YES',output=output.append),0)
        self.assertEqual(len(prompts),1)
        self.assertEqual(inv.checked,'123456789012')
        self.assertEqual(costs.checked['Account'],'123456789012')
        self.assertEqual(sum('123456789012' in line for line in output),1)
        self.assertTrue(any('EC2 only' in line for line in output))
        self.assertTrue(any('not a bill' in line for line in output))

    def test_account_change_stops_remaining_checks(self):
        class Inventory:
            class subprocess: run=None
            def query(self, args, expression, region, runner=None): return '999999999999'
            def run_inventory(self, ask, output):
                return 0 if self.query(('sts','get-caller-identity'),'Account','us-east-2') else 2
        class Costs:
            REGION='us-east-2'
            class subprocess: run=None
            calls=0
            def query(self,args,region='us-east-2',runner=None):
                self.calls+=1
                return {'Account':'123456789012'}
            def run(self,ask,output): raise AssertionError('must stop')
        costs=Costs()
        with patch.object(group,'load',side_effect=[Inventory(),costs]):
            self.assertEqual(group.run(ask=lambda _:'YES',output=lambda _:None),2)
        self.assertEqual(costs.calls,1)


if __name__ == '__main__': unittest.main()
