"""Offline safety checks for the opt-in Docker integration harness; no Docker required."""
import importlib.util
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("loader_integration", Path(__file__).with_name("integration-loader-docker.py"))
harness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(harness)


class DockerSafetyTests(unittest.TestCase):
    def test_refuses_docker_host_override_without_running_docker(self):
        with mock.patch.dict(os.environ, {"DOCKER_HOST": "tcp://example.invalid:2375"}), \
             mock.patch.object(harness, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "Unset DOCKER_HOST"):
                harness.require_local_docker()
            run.assert_not_called()

    def test_refuses_remote_docker_context(self):
        result = subprocess.CompletedProcess([], 0, stdout='[{"Endpoints":{"docker":{"Host":"ssh://example.invalid"}}}]')
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(harness, "run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "Only local"):
                harness.require_local_docker()

    def test_test_network_is_dedicated_bridge_not_internal(self):
        command = harness.test_network_command("abc123", "elastiflix-loader-test-abc123")
        self.assertEqual(command[:5], ["docker", "network", "create", "--driver", "bridge"])
        self.assertNotIn("--internal", command)
        self.assertEqual(command[-1], "elastiflix-loader-test-abc123")
        self.assertIn("elastiflix.disposable-loader-test=abc123", command)

    def test_requires_one_valid_ipv4_loopback_binding(self):
        self.assertEqual(harness.loopback_port([{"HostIp": "127.0.0.1", "HostPort": "49152"}]), 49152)
        for bindings in (None, [], [{"HostIp": "0.0.0.0", "HostPort": "49152"}],
                         [{"HostIp": "127.0.0.1", "HostPort": "0"}],
                         [{"HostIp": "127.0.0.1", "HostPort": "oops"}],
                         [{"HostIp": "127.0.0.1", "HostPort": "49152"},
                          {"HostIp": "::", "HostPort": "49152"}]):
            with self.subTest(bindings=bindings), self.assertRaisesRegex(RuntimeError, "bindings"):
                harness.loopback_port(bindings)

    def test_refuses_an_unexpected_elasticsearch_cluster(self):
        with mock.patch.object(harness, "http_json", return_value={"cluster_name": "not-ours"}):
            with self.assertRaisesRegex(RuntimeError, "identity mismatch"):
                harness.wait_ready("http://127.0.0.1:1", "our-unique-cluster")


if __name__ == "__main__":
    unittest.main()
