"""Offline Compute Optimizer adapter tests; no live AWS calls."""
import importlib.util
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('cost_inventory_optimizer', ROOT / 'lambda/cost_inventory/handler.py')
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
ACCOUNT = '123456789012'


def ec2(finding='Overprovisioned'):
    return {'instanceArn': f'arn:aws:ec2:us-east-2:{ACCOUNT}:instance/i-12345678',
            'finding': finding, 'currentInstanceType': 'm7i-flex.large',
            'recommendationOptions': [{'instanceType': 'm7i-flex.xlarge',
                'savingsOpportunity': {'estimatedMonthlySavings': {'value': 1.25, 'currency': 'USD'}}}]}


def volume():
    return {'volumeArn': f'arn:aws:ec2:us-east-2:{ACCOUNT}:volume/vol-12345678', 'finding': 'NotOptimized',
            'currentConfiguration': {'volumeType': 'gp3', 'volumeSize': 20, 'volumeBaselineIOPS': 3000},
            'volumeRecommendationOptions': [{'configuration': {'volumeType': 'gp3', 'volumeSize': 20,
                'volumeBaselineIOPS': 4000, 'volumeBaselineThroughput': 125}}]}


class Optimizer:
    def __init__(self, state='Active'):
        self.state = state; self.calls = []
    def get_enrollment_status(self): return {'status': self.state}
    def get_ec2_instance_recommendations(self, **kw):
        self.calls.append(('ec2', kw.copy()))
        if 'nextToken' not in kw: return {'instanceRecommendations': [ec2()], 'nextToken': 'page2'}
        return {'instanceRecommendations': [ec2('Underprovisioned')]}
    def get_ebs_volume_recommendations(self, **kw):
        self.calls.append(('ebs', kw.copy()))
        return {'volumeRecommendations': [volume()]}


class OptimizerTests(unittest.TestCase):
    def test_scoped_pagination_and_real_findings(self):
        client = Optimizer(); lines = h.optimizer_report(client, ACCOUNT, 'elastiflix-staging')
        self.assertEqual(len(lines), 3)
        self.assertIn('Overprovisioned', lines[0]); self.assertIn('$1.25/month', lines[0])
        self.assertIn('Underprovisioned', lines[1]); self.assertIn('NotOptimized', lines[2])
        self.assertIn('4000 baseline IOPS', lines[2]); self.assertIn('savings unavailable', lines[2])
        self.assertNotIn('undersized', lines[2]); self.assertNotIn('arn:', '\n'.join(lines))
        for _, kwargs in client.calls:
            self.assertEqual(kwargs['accountIds'], [ACCOUNT])
            self.assertEqual(kwargs['filters'], [{'name': 'tag:Project', 'values': ['elastiflix-staging']}])
        self.assertEqual(client.calls[1][1]['nextToken'], 'page2')

    def test_no_enrollment_is_unknown_not_empty_success(self):
        for state in ('Inactive', 'Pending', 'Failed'):
            c = Optimizer(state); result = h.optimizer_report(c, ACCOUNT, 'p')
            self.assertIn('unavailable', result[0]); self.assertFalse(c.calls)
        with self.assertRaises(ValueError): h.optimizer_report(Optimizer('unexpected'), ACCOUNT, 'p')

    def test_empty_and_unknown_savings_not_false_zero(self):
        c = Optimizer(); c.get_ec2_instance_recommendations = lambda **k: {'instanceRecommendations': []}
        c.get_ebs_volume_recommendations = lambda **k: {'volumeRecommendations': []}
        self.assertIn('not proof', h.optimizer_report(c, ACCOUNT, 'p')[0])
        self.assertEqual(h._estimated_savings({}), '; savings unavailable')
        self.assertEqual(h._estimated_savings({'savingsOpportunity': {'estimatedMonthlySavings': {'value': 0}}}), '; savings unavailable')

    def test_partial_error_repeated_token_and_other_account_fail_closed(self):
        c = Optimizer(); c.get_ec2_instance_recommendations = lambda **k: {'instanceRecommendations': [], 'errors': [{'code': 'x'}]}
        with self.assertRaises(ValueError): h.optimizer_report(c, ACCOUNT, 'p')
        c.get_ec2_instance_recommendations = lambda **k: {'instanceRecommendations': [], 'nextToken': 'same'}
        with self.assertRaises(ValueError): h.optimizer_report(c, ACCOUNT, 'p')
        wrong = ec2(); wrong['instanceArn'] = wrong['instanceArn'].replace(ACCOUNT, '999999999999')
        c.get_ec2_instance_recommendations = lambda **k: {'instanceRecommendations': [wrong]}
        with self.assertRaises(ValueError): h.optimizer_report(c, ACCOUNT, 'p')

    def test_report_limit_discloses_omissions(self):
        c = Optimizer()
        c.get_ec2_instance_recommendations = lambda **k: {'instanceRecommendations': [ec2()] * 53}
        c.get_ebs_volume_recommendations = lambda **k: {'volumeRecommendations': []}
        lines = h.optimizer_report(c, ACCOUNT, 'p')
        self.assertEqual(len(lines), 51)
        self.assertIn('Additional findings not shown: 3', lines[-1])

    def test_arn_from_another_region_rejected(self):
        bad = ec2(); bad['instanceArn'] = bad['instanceArn'].replace('us-east-2', 'us-west-2')
        c = Optimizer(); c.get_ec2_instance_recommendations = lambda **k: {'instanceRecommendations': [bad]}
        with self.assertRaises(ValueError): h.optimizer_report(c, ACCOUNT, 'p')

    def test_opt_in_disabled_by_default_and_policy_read_only(self):
        tf = (ROOT / 'terraform/modules/cost-inventory/main.tf').read_text()
        v = (ROOT / 'terraform/modules/cost-inventory/variables.tf').read_text()
        self.assertIn('for_each = var.enable_optimizer ? [1] : []', tf)
        self.assertIn('variable "enable_optimizer"', v)
        self.assertIn('default     = false', v)
        self.assertNotIn('compute-optimizer:UpdateEnrollmentStatus', tf)
        self.assertNotIn('ec2:ModifyVolume', tf)

    def test_enabled_handler_sends_scoped_report_without_event_or_arn(self):
        optimizer = Optimizer()
        sent = []
        class SNS:
            def publish(self, **kwargs):
                sent.append(kwargs)
                return {'MessageId': 'fake'}
        class Boto:
            def client(self, name, region_name):
                self_region = region_name
                if self_region != 'us-east-2': raise ValueError('wrong region')
                if name == 'sts': return SimpleNamespace(get_caller_identity=lambda: {'Account': ACCOUNT})
                if name == 'compute-optimizer': return optimizer
                if name == 'sns': return SNS()
                return object()
        env = {'EXPECTED_ACCOUNT_ID': ACCOUNT, 'NOTIFICATION_TOPIC_ARN': f'arn:aws:sns:us-east-2:{ACCOUNT}:test',
               'OPTIMIZER_ENABLED': 'true', 'OPTIMIZER_PROJECT_TAG': 'elastiflix-staging'}
        with patch.dict(os.environ, env, clear=True), patch.dict(sys.modules, {'boto3': Boto()}), patch.object(h, 'inventory', return_value={'eks_clusters': 0}):
            result = h.lambda_handler({'private': 'must-not-appear'}, None)
        self.assertEqual(result['status'], 'sent')
        self.assertEqual(len(sent), 1)
        message = sent[0]['Message']
        self.assertIn('Overprovisioned', message)
        self.assertIn('Underprovisioned', message)
        self.assertIn('NotOptimized', message)
        self.assertNotIn('arn:aws', message)
        self.assertNotIn('must-not-appear', message)

    def test_failed_sns_publish_raises_sanitized_alarm_error(self):
        class Boto:
            def client(self, name, region_name):
                if name == 'sts': return SimpleNamespace(get_caller_identity=lambda: {'Account': ACCOUNT})
                if name == 'sns': return SimpleNamespace(publish=lambda **kw: (_ for _ in ()).throw(ValueError('private-email')))
                return object()
        env = {'EXPECTED_ACCOUNT_ID': ACCOUNT, 'NOTIFICATION_TOPIC_ARN': f'arn:aws:sns:us-east-2:{ACCOUNT}:test'}
        with patch.dict(os.environ, env, clear=True), patch.dict(sys.modules, {'boto3': Boto()}), patch.object(h, 'inventory', return_value={}):
            with self.assertRaisesRegex(RuntimeError, 'Cost inventory failed') as caught:
                h.lambda_handler({}, None)
        self.assertNotIn('private-email', str(caught.exception))

    def test_handler_does_not_send_partial_on_optimizer_error(self):
        class Boto:
            def client(self, name, region_name):
                if name == 'sts': return SimpleNamespace(get_caller_identity=lambda: {'Account': ACCOUNT})
                if name == 'compute-optimizer': return SimpleNamespace(get_enrollment_status=lambda: (_ for _ in ()).throw(ValueError('private')))
                return object()
        env = {'EXPECTED_ACCOUNT_ID': ACCOUNT, 'NOTIFICATION_TOPIC_ARN': f'arn:aws:sns:us-east-2:{ACCOUNT}:test',
               'OPTIMIZER_ENABLED': 'true', 'OPTIMIZER_PROJECT_TAG': 'elastiflix-staging'}
        with patch.dict(os.environ, env, clear=True), patch.dict(sys.modules, {'boto3': Boto()}), patch.object(h, 'inventory', return_value={}):
            with self.assertRaisesRegex(RuntimeError, 'Cost inventory failed') as caught: h.lambda_handler({}, None)
        self.assertNotIn('private', str(caught.exception))


if __name__ == '__main__': unittest.main()
