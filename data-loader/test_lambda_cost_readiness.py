"""Fake AWS CLI calls; no network or live AWS operations."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

path = Path(__file__).resolve().parents[1] / 'scripts/lambda-cost-readiness.py'
spec = importlib.util.spec_from_file_location('lambda_cost_readiness', path)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

class Tests(unittest.TestCase):
    def runner(self, fail=None):
        self.calls = []
        def run(cmd, **kw):
            op = tuple(cmd[1:3]); self.calls.append(op)
            outputs = {
                ('sts', 'get-caller-identity'): {'Account': '123456789012'},
                ('compute-optimizer', 'get-enrollment-status'): {'status': 'Inactive'},
                ('ec2', 'describe-instances'): {'Reservations': [{'Instances': [{'Tags': [{'Key': 'Project', 'Value': m.TAG}]}]}]},
                ('ec2', 'describe-volumes'): {'Volumes': [{}, {'Tags': [{'Key': 'Project', 'Value': m.TAG}]}]},
                ('sns', 'list-topics'): {'Topics': [{'TopicArn': 'private'}]},
                ('sns', 'list-subscriptions'): {'Subscriptions': [{'Protocol': 'email', 'SubscriptionArn': 'PendingConfirmation', 'Endpoint': 'private@example.com'}, {'Protocol': 'email', 'SubscriptionArn': 'arn:aws:sns:us-east-2:123456789012:topic:id', 'Endpoint': 'private@example.com'}]},
                ('budgets', 'describe-budgets'): {'Budgets': [{'BudgetName': 'Monthly-$1-budget', 'BudgetLimit': {'Amount': '1', 'Unit': 'USD'}, 'CalculatedSpend': {'ActualSpend': {'Amount': '0'}, 'ForecastedSpend': {'Amount': '0.03'}}}]}}
            return SimpleNamespace(returncode=1 if op == fail else 0, stdout=json.dumps(outputs.get(op, {})))
        return run

    def test_success_no_sensitive_details_and_correct_counts(self):
        output = []; rc = m.run(ask=lambda _: 'YES', output=output.append, runner=self.runner())
        self.assertEqual(rc, 0); text = '\n'.join(output)
        self.assertIn('enrollment: Inactive', text); self.assertIn('1 match exact', text)
        self.assertIn('confirmed email subscriptions: 1', text)
        self.assertNotIn('private@example.com', text); self.assertNotIn('arn:aws', text)
        self.assertTrue(all(x[0] not in ('lambda',) for x in self.calls))

    def test_denial_stops_after_identity(self):
        output=[]; rc=m.run(ask=lambda _: 'no', output=output.append, runner=self.runner())
        self.assertEqual(rc,2); self.assertEqual(self.calls,[('sts','get-caller-identity')])

    def test_error_is_unknown_not_zero(self):
        output=[]; rc=m.run(ask=lambda _: 'YES', output=output.append, runner=self.runner(('ec2','describe-volumes')))
        self.assertEqual(rc,1); self.assertIn('EBS volumes: UNKNOWN', '\n'.join(output))

if __name__ == '__main__': unittest.main()
