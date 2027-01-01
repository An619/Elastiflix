"""Test orchestration only; real Terraform assertions run separately when available."""
import importlib.util
import io
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('tf_root_checks', ROOT / 'scripts/test-terraform-root-variables.py')
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


class TerraformRootVariableCheckTests(unittest.TestCase):
    def test_cases_use_disposable_provider_free_module_and_clean_environment(self):
        calls = []
        def fake_run(args, *, cwd, env, **kwargs):
            directory = Path(cwd)
            self.assertNotEqual(directory, ROOT / 'terraform')
            self.assertEqual({p.name for p in directory.iterdir()}, {'variables.tf'})
            self.assertEqual((directory / 'variables.tf').read_bytes(), (ROOT / 'terraform/variables.tf').read_bytes())
            self.assertNotIn('AWS_SECRET_ACCESS_KEY', env)
            self.assertNotIn('TF_VAR_environment', env)
            calls.append(args)
            if args[1] == 'init':
                self.assertIn('-backend=false', args)
                return subprocess.CompletedProcess(args, 0, '', '')
            self.assertEqual(args[1], 'plan')
            self.assertIn('-refresh=false', args)
            error = checks.CASES[len(calls) - 2][2]
            return subprocess.CompletedProcess(args, 1 if error else 0, '', error or '')
        with patch.object(checks.shutil, 'which', return_value='/test/terraform'), \
             patch.object(checks.subprocess, 'run', side_effect=fake_run), \
             patch.object(checks.sys, 'stdout', new=io.StringIO()), \
             patch.dict(checks.os.environ, {'AWS_SECRET_ACCESS_KEY': 'synthetic', 'TF_VAR_environment': 'production'}):
            self.assertEqual(checks.main(), 0)
        self.assertEqual(len(calls), len(checks.CASES) + 1)

    def test_unexpected_failure_cannot_pass_a_rejection_case(self):
        def fake_run(args, **kwargs):
            if args[1] == 'init' or 'cluster_endpoint_public_access_cidrs' not in ' '.join(args):
                return subprocess.CompletedProcess(args, 0, '', '')
            return subprocess.CompletedProcess(args, 1, '', 'unrelated error')
        with patch.object(checks.shutil, 'which', return_value='/test/terraform'), \
             patch.object(checks.subprocess, 'run', side_effect=fake_run), \
             patch.object(checks.sys, 'stdout', new=io.StringIO()), \
             patch.object(checks.sys, 'stderr', new=io.StringIO()):
            self.assertEqual(checks.main(), 1)

    def test_missing_terraform_is_not_a_pass(self):
        with patch.object(checks.shutil, 'which', return_value=None), \
             patch.object(checks.sys, 'stderr', new=io.StringIO()):
            self.assertEqual(checks.main(), 2)


if __name__ == '__main__':
    unittest.main()
