"""Ensure local provider downloads are not accidentally committed."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent.parent

class TerraformModuleArtifacts(unittest.TestCase):
    def test_nested_module_providers_and_standalone_lock_are_ignored(self):
        paths = ["terraform/modules/event-archive/.terraform/providers/example/plugin",
                 "terraform/modules/event-archive/.terraform.lock.hcl"]
        # NUL-delimited binary I/O avoids Windows text-mode CRLF conversion,
        # which Git would otherwise interpret as part of a filename.
        result = subprocess.run(["git", "check-ignore", "-z", "--stdin"],
                                input=("\0".join(paths) + "\0").encode("utf-8"),
                                capture_output=True, cwd=ROOT, check=True)
        self.assertEqual(set(result.stdout.decode("utf-8").rstrip("\0").split("\0")), set(paths))

if __name__ == "__main__": unittest.main()
