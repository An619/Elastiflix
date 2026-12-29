"""Fake AWS CLI only; no network or AWS calls."""
import importlib.util
import json
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/aws-read-only-inventory.py"
spec = importlib.util.spec_from_file_location("aws_inventory", SCRIPT)
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)


class FakeRunner:
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        if self.fail and self.fail in command:
            return SimpleNamespace(returncode=1, stdout="")
        if command[1:3] == ["sts", "get-caller-identity"]:
            value = "123456789012"
        elif command[1:3] == ["ec2", "describe-regions"]:
            value = ["us-east-2", "us-west-2"]
        else:
            value = 0
        return SimpleNamespace(returncode=0, stdout=json.dumps(value))


class InventoryTests(unittest.TestCase):
    def test_counts_only_after_confirmation_and_uses_read_only_calls(self):
        fake, lines = FakeRunner(), []
        self.assertEqual(inventory.run_inventory(lambda _: "YES", lines.append, fake), 0)
        self.assertEqual(len(fake.calls), 1 + len(inventory.REGIONAL))
        self.assertTrue(any("us-east-2 (Ohio only)" in line for line in lines))
        self.assertTrue(all("us-west-2" not in call for call in fake.calls))
        self.assertTrue(any("Partial inventory only" in line for line in lines))
        for command in fake.calls:
            self.assertIn(command[2].split("-")[0], {"get", "describe", "list"})
            self.assertNotIn("--no-paginate", command)

    def test_refusal_stops_before_inventory(self):
        fake = FakeRunner()
        self.assertEqual(inventory.run_inventory(lambda _: "NO", lambda _: None, fake), 2)
        self.assertEqual(len(fake.calls), 1)

    def test_denied_is_unknown_not_zero(self):
        fake, lines = FakeRunner("describe-volumes"), []
        self.assertEqual(inventory.run_inventory(lambda _: "YES", lines.append, fake), 1)
        self.assertTrue(any("EBS volumes: UNKNOWN" in line for line in lines))

    def test_ambiguous_json_or_timeout_fails_closed(self):
        def timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired("aws", 90)
        self.assertIsNone(inventory.query(("ec2", "describe-regions"), "x", "us-east-2", timeout))
        self.assertEqual(inventory.count(False), "UNKNOWN")
        self.assertEqual(inventory.count(-1), "UNKNOWN")
        self.assertEqual(inventory.count(0), "0")


if __name__ == "__main__":
    unittest.main()
