"""Mocked local recovery-drill orchestration; Terraform and AWS are not called."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('state_drill', ROOT / 'scripts/synthetic-state-recovery-drill.py')
drill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)


class SyntheticStateRecoveryTests(unittest.TestCase):
    def test_hash_guard_rejects_corruption_and_unbounded_state(self):
        value = b'synthetic state'
        checksum = drill.digest(value)
        self.assertEqual(drill.verified_copy(value, checksum), value)
        for invalid in (b'', value + b'!', b'x' * (drill.MAX_STATE + 1)):
            with self.subTest(length=len(invalid)), self.assertRaises(drill.DrillError):
                drill.verified_copy(invalid, checksum)

    def exercise(self, wrong_resource=False, fail_apply=False):
        calls = []
        def runner(args, **kwargs):
            calls.append(args[1:])
            env = kwargs['env']
            self.assertNotIn('AWS_SECRET_ACCESS_KEY', env)
            self.assertNotIn('TF_CLI_ARGS_apply', env)
            self.assertNotIn('TF_WORKSPACE', env)
            self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
            cwd = Path(kwargs['cwd'])
            if args[1] == 'apply':
                if fail_apply:
                    return subprocess.CompletedProcess(args, 1, b'', b'sensitive fake error')
                (cwd / 'terraform.tfstate').write_text(json.dumps({'lineage': 'synthetic-lineage', 'serial': 1}))
            if args[1] == 'show':
                restored = json.loads((cwd / 'terraform.tfstate').read_text())
                self.assertEqual(restored['lineage'], 'synthetic-lineage')
                address = 'wrong.resource' if wrong_resource else 'terraform_data.synthetic'
                output = {'values': {'root_module': {'resources': [
                    {'address': address, 'values': {'input': drill.MARKER}}]}}}
                return subprocess.CompletedProcess(args, 0, json.dumps(output).encode(), b'')
            return subprocess.CompletedProcess(args, 0, b'', b'')
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
                'AWS_SECRET_ACCESS_KEY': 'fake-secret', 'TF_CLI_ARGS_apply': '-destroy', 'TF_WORKSPACE': 'unsafe'}):
            if wrong_resource or fail_apply:
                with self.assertRaises(drill.DrillError):
                    drill.run_drill('terraform', directory, runner=runner)
            else:
                drill.run_drill('terraform', directory, runner=runner)
                self.assertEqual([item[0] for item in calls], ['init', 'apply', 'init', 'show'])
                for args in calls:
                    self.assertNotIn('-destroy', args)
                self.assertEqual((Path(directory) / 'source/main.tf').read_text(), drill.CONFIG)
                self.assertEqual((Path(directory) / 'restore/main.tf').read_text(), drill.CONFIG)

    def test_isolated_workflow_and_clean_environment(self): self.exercise()
    def test_interpretation_mismatch_fails(self): self.exercise(wrong_resource=True)
    def test_terraform_failure_stops_and_suppresses_details(self): self.exercise(fail_apply=True)


if __name__ == '__main__': unittest.main()
