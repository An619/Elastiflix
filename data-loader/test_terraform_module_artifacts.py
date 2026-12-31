"""Ensure local provider downloads are not accidentally committed."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent.parent

class TerraformModuleArtifacts(unittest.TestCase):
    def test_nested_module_providers_and_standalone_lock_are_ignored(self):
        paths = ["terraform/modules/event-archive/.terraform/providers/example/plugin",
                 "terraform/modules/event-archive/.terraform.lock.hcl"]
        result = subprocess.run(["git", "check-ignore", "--stdin"], input="\n".join(paths) + "\n",
                                text=True, capture_output=True, cwd=ROOT, check=True)
        self.assertEqual(set(result.stdout.splitlines()), set(paths))

if __name__ == "__main__": unittest.main()
