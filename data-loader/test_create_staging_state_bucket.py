"""Fake AWS calls only; no live resources created."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PATH = Path(__file__).resolve().parents[1] / 'scripts/create-staging-state-bucket.py'
spec = importlib.util.spec_from_file_location('state_bucket', PATH)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
ACCOUNT = '123456789012'
BUCKET = 'elastiflix-staging-state-' + 'a' * 24


def fake_responses(args):
    op = args[1]
    if op == 'get-caller-identity': return {'Account': ACCOUNT}
    if op == 'get-bucket-location': return {'LocationConstraint': 'us-east-2'}
    if op == 'get-public-access-block': return {'PublicAccessBlockConfiguration': {'BlockPublicAcls': True, 'IgnorePublicAcls': True, 'BlockPublicPolicy': True, 'RestrictPublicBuckets': True}}
    if op == 'get-bucket-ownership-controls': return {'OwnershipControls': {'Rules': [{'ObjectOwnership': 'BucketOwnerEnforced'}]}}
    if op == 'get-bucket-encryption': return {'ServerSideEncryptionConfiguration': {'Rules': [{'ApplyServerSideEncryptionByDefault': {'SSEAlgorithm': 'AES256'}}]}}
    if op == 'get-bucket-versioning': return {'Status': 'Enabled'}
    if op == 'get-bucket-policy': return {'Policy': json.dumps(m.policy_for(BUCKET))}
    return {}


class CreateBucketTest(unittest.TestCase):
    def test_preview_has_no_aws_calls(self):
        result = subprocess.run([sys.executable, str(PATH)], capture_output=True, text=True, check=True)
        self.assertIn('no AWS calls', result.stdout)

    def test_order_owner_guards_and_no_deletes(self):
        calls = []
        def invoke(args):
            calls.append(args)
            return fake_responses(args)
        m.create(ACCOUNT, BUCKET, invoke)
        self.assertEqual(calls[0][1], 'get-caller-identity')
        self.assertEqual(calls[1][1], 'create-bucket')
        self.assertTrue(all('--expected-bucket-owner' in c for c in calls[2:]))
        self.assertFalse(any('delete' in c[1] for c in calls))
        self.assertFalse(any(c[1] in ('put-object', 'copy-object') for c in calls))

    def test_failed_create_never_configures_or_retries(self):
        calls = []
        def invoke(args):
            calls.append(args)
            if args[1] == 'create-bucket': raise m.Stop('ambiguous')
            return fake_responses(args)
        with self.assertRaises(m.Stop): m.create(ACCOUNT, BUCKET, invoke)
        self.assertEqual([x[1] for x in calls], ['get-caller-identity', 'create-bucket'])

    def test_changed_account_and_bad_verification_stop(self):
        calls = []
        def changed(args):
            calls.append(args); return {'Account': '000000000000'}
        with self.assertRaises(m.Stop): m.create(ACCOUNT, BUCKET, changed)
        self.assertEqual(len(calls), 1)
        def broken(args):
            return {'Status': 'Suspended'} if args[1] == 'get-bucket-versioning' else fake_responses(args)
        with self.assertRaises(m.Stop): m.create(ACCOUNT, BUCKET, broken)

    def test_record_exclusive(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'record.json'
            m.record(p, ACCOUNT, BUCKET)
            with self.assertRaises(FileExistsError): m.record(p, ACCOUNT, BUCKET)
            self.assertEqual(json.loads(p.read_text())['bucket'], BUCKET)

    def test_invalid_input_stops_before_call(self):
        with self.assertRaises(m.Stop): m.create(ACCOUNT, 'existing-bucket', lambda _: self.fail('AWS called'))


if __name__ == '__main__': unittest.main()
