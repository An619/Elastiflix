"""Isolated orchestration tests: no commands, AWS or Terraform are executed."""
import importlib.util
import io
from pathlib import Path
import subprocess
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
        self.assertEqual(execute.call_count, 6)
        self.assertFalse(any('terraform' in str(call).lower() for call in execute.call_args_list))

if __name__ == '__main__': unittest.main()
