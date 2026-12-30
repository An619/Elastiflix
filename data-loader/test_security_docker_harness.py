"""Offline checks of the security drill helpers. No Docker or network calls."""
import importlib.util
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("security_drill", ROOT / "data-loader/integration-security-docker.py")
drill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)


class SecurityDrillTests(unittest.TestCase):
    def test_identifier_rejects_ambiguous_cleanup_targets(self):
        self.assertEqual(drill.identifier("a" * 64), "a" * 64)
        for value in ("", "a" * 12, "g" * 64, "a" * 64 + "\n", "../../../other"):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                drill.identifier(value)

    def test_docker_errors_do_not_echo_command_or_secret(self):
        with patch.object(drill.subprocess, "run", side_effect=subprocess.CalledProcessError(1, ["synthetic-secret"])):
            with self.assertRaises(RuntimeError) as raised:
                drill.docker(["create", "--env", "PASSWORD=synthetic-secret"])
        self.assertNotIn("synthetic-secret", str(raised.exception))

    def test_remote_docker_refused_before_any_resources(self):
        with patch.object(drill.local, "require_local_docker", side_effect=RuntimeError("remote refused")), \
             patch.object(drill, "docker") as docker:
            with self.assertRaisesRegex(RuntimeError, "remote refused"):
                drill.main()
            docker.assert_not_called()

    def test_unexpected_status_fails_closed(self):
        drill.expect_status(401, 401, "anonymous")
        with self.assertRaisesRegex(RuntimeError, "expected HTTP 401"):
            drill.expect_status(200, 401, "anonymous")


if __name__ == "__main__":
    unittest.main()
