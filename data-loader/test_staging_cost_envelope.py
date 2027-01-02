"""Arithmetic and input guards; this is not a pricing or billing test."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts/staging-cost-envelope.py'
spec = importlib.util.spec_from_file_location('staging_cost', SCRIPT)
cost = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cost)


def estimate():
    return {'currency': 'USD', 'budget_target': '50', 'contingency': '2',
            'categories': {name: '0' for name in cost.CATEGORIES}}


class CostEnvelopeTests(unittest.TestCase):
    def test_complete_arithmetic_and_upward_rounding(self):
        data = estimate()
        data['categories']['existing_account_charges'] = '20.001'
        data['categories']['compute'] = '4.135'
        total, budget, _, _ = cost.calculate(data)
        self.assertEqual(total, Decimal('26.14'))
        self.assertEqual(budget, Decimal('50'))

    def test_template_and_missing_categories_fail(self):
        data = json.loads((ROOT / 'docs/examples/staging-cost-envelope.template.json').read_text())
        with self.assertRaises(ValueError): cost.calculate(data)
        data = estimate()
        del data['categories']['kms_and_secrets']
        with self.assertRaises(ValueError): cost.calculate(data)
        data['categories']['made_up'] = '0'
        with self.assertRaises(ValueError): cost.calculate(data)

    def test_reject_invalid_and_unbounded_amounts(self):
        for value in (None, 0, True, '-1', 'NaN', 'Infinity', '1e4', '0.0000001', '1000000.01', '', ' 1'):
            with self.subTest(value=value), self.assertRaises(ValueError): cost.money(value)

    def test_cli_does_not_expose_file_contents_and_detects_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'estimate.json'
            path.write_text('{"currency":"USD","currency":"secret-value"}', encoding='utf-8')
            result = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn('secret-value', result.stdout + result.stderr)
            data = estimate()
            data['categories']['eks'] = '49'
            path.write_text(json.dumps(data), encoding='utf-8')
            result = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertIn('ABOVE target', result.stdout)
            self.assertIn('not approval', result.stdout)


if __name__ == '__main__': unittest.main()
