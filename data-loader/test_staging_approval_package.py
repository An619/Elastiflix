"""Offline checks for the draft package and intentionally incomplete backend examples."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parent.parent


class StagingApprovalPackageTests(unittest.TestCase):
    def test_backend_examples_do_not_select_existing_state(self):
        for name in ('dev', 'production'):
            with self.subTest(name=name):
                text = (ROOT / f'terraform/environments/{name}.backend.hcl.example').read_text(encoding='utf-8')
                self.assertRegex(text, r'(?m)^bucket\s*=\s*""\s*$')
                self.assertRegex(text, r'(?m)^key\s*=\s*""\s*$')
                self.assertRegex(text, r'(?m)^use_lockfile\s*=\s*true\s*$')
                self.assertRegex(text, r'(?m)^encrypt\s*=\s*true\s*$')
                self.assertIn('Do not initialize', text)

    def test_package_links_resolve_and_status_remains_blocked(self):
        path = ROOT / 'docs/runbooks/staging-approval-package.md'
        text = path.read_text(encoding='utf-8')
        self.assertIn('not ready for an apply or public demo', text)
        self.assertIn('actual 30-day event retention remains unverified', text)
        for target in re.findall(r'\]\(([^)#]+)(?:#[^)]*)?\)', text):
            with self.subTest(target=target):
                self.assertTrue((path.parent / target).is_file())


if __name__ == '__main__':
    unittest.main()
