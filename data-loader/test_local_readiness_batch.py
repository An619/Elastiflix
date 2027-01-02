"""Isolated orchestration tests: no commands, AWS or Terraform are executed."""
import importlib.util
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('local_readiness_batch', ROOT / 'scripts/local-readiness-batch.py')
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)


class BatchTests(unittest.TestCase):
    def setUp(self):
        # The runner deliberately prints failed and skipped fake checks. Keep
        # those fixtures out of real batch output to avoid false summaries.
        for stream in ('stdout', 'stderr'):
            patcher = patch.object(batch.sys, stream, new=io.StringIO())
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_root_copy_excludes_state_and_unreviewed_files(self):
        with tempfile.TemporaryDirectory() as source, tempfile.TemporaryDirectory() as target:
            root = Path(source)
            (root / 'modules/bastion').mkdir(parents=True)
            (root / 'modules/cluster-autoscaler-identity').mkdir(parents=True)
            (root / 'policies').mkdir()
            for name in ('main.tf', 'modules/bastion/main.tf',
                         'modules/cluster-autoscaler-identity/main.tf', 'policies/allowed.json',
                         'terraform.tfstate', 'secret.tfvars', '.terraform.lock.hcl'):
                (root / name).write_text('synthetic', encoding='utf-8')
            batch.copy_terraform_root(root, target)
            copied = {str(p.relative_to(target)).replace('\\', '/') for p in Path(target).rglob('*') if p.is_file()}
            self.assertEqual(copied, {'main.tf', 'modules/bastion/main.tf',
                                     'modules/cluster-autoscaler-identity/main.tf', 'policies/allowed.json'})

    def test_execute_handles_failure_timeout_and_os_error(self):
        with patch.object(batch.subprocess, 'run', return_value=subprocess.CompletedProcess(['x'], 0)):
            self.assertTrue(batch.execute('x', ['x'], ROOT, 1))
        with patch.object(batch.subprocess, 'run', return_value=subprocess.CompletedProcess(['x'], 1)):
            self.assertFalse(batch.execute('x', ['x'], ROOT, 1))
        with patch.object(batch.subprocess, 'run', side_effect=subprocess.TimeoutExpired(['x'], 1)):
            self.assertFalse(batch.execute('x', ['x'], ROOT, 1))
        with patch.object(batch.subprocess, 'run', side_effect=OSError('private')):
            self.assertFalse(batch.execute('x', ['x'], ROOT, 1))

    def test_missing_prerequisites_stop_before_any_check(self):
        with patch.object(batch.shutil, 'which', return_value=None), patch.object(batch, 'execute') as execute, \
             patch.object(batch.sys, 'argv', ['batch']):
            self.assertEqual(batch.main(), 2)
        execute.assert_not_called()

    def test_skip_terraform_is_always_partial(self):
        with patch.object(batch.shutil, 'which', return_value='/mock/npm'), \
             patch.object(batch.importlib.util, 'find_spec', return_value=object()), \
             patch.object(Path, 'is_dir', return_value=True), \
             patch.object(batch, 'execute', return_value=True) as execute, \
             patch.object(batch.sys, 'argv', ['batch', '--skip-terraform']):
            self.assertEqual(batch.main(), 1)
        self.assertEqual(execute.call_count, 7)
        self.assertFalse(any('terraform' in str(call).lower() for call in execute.call_args_list))

    def test_full_run_covers_all_disposable_terraform_candidates(self):
        calls = []
        def fake_execute(label, command, cwd, timeout):
            calls.append((label, command))
            if 'init (backend disabled)' in label:
                self.assertIn('-backend=false', command)
                self.assertNotEqual(Path(cwd), ROOT / 'terraform')
                self.assertTrue((Path(cwd) / 'main.tf').exists())
                self.assertFalse((Path(cwd) / 'terraform.tfstate').exists())
            return True
        with patch.object(batch.shutil, 'which', return_value='/mock/tool'), \
             patch.object(batch.importlib.util, 'find_spec', return_value=object()), \
             patch.object(Path, 'is_dir', return_value=True), \
             patch.object(batch, 'execute', side_effect=fake_execute), \
             patch.object(batch.sys, 'argv', ['batch']):
            self.assertEqual(batch.main(), 0)
        labels = [label for label, _ in calls]
        self.assertIn('Terraform root input guards (provider-free)', labels)
        for candidate in ('cost-inventory', 'cluster-autoscaler-identity', 'event-archive',
                          'event-archive-identity', 'movie-snapshot-repository', 'snapshot-irsa',
                          'staging-state-recovery', 'finops root', 'staging-state-bootstrap root', 'EKS root'):
            self.assertIn(f'Terraform {candidate} init (backend disabled)', labels)
            self.assertIn(f'Terraform {candidate} validate', labels)

if __name__ == '__main__': unittest.main()
