"""Offline safety checks for the opt-in Docker integration harness; no Docker required."""
import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

recovery_spec = importlib.util.spec_from_file_location("recovery_candidate", Path(__file__).with_name("recovery_candidate.py"))
recovery = importlib.util.module_from_spec(recovery_spec)
recovery_spec.loader.exec_module(recovery)
spec = importlib.util.spec_from_file_location("loader_integration", Path(__file__).with_name("integration-loader-docker.py"))
harness = importlib.util.module_from_spec(spec)
with mock.patch.dict(sys.modules, {"recovery_candidate": recovery}):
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

    def test_recovery_drill_validates_documents_and_never_moves_alias(self):
        base = "http://127.0.0.1:12345"
        hits = [{"_index": "recovery-candidate-test", "_id": "1", "_source":
                 {"id": "1", "title": "Synthetic One", "vote_average": 7.5, "user_score": 7.5}},
                {"_index": "recovery-candidate-test", "_id": "2", "_source":
                 {"id": "2", "title": "Synthetic Two", "vote_average": 8.0, "user_score": 8.0}}]
        response = {"timed_out": False, "_shards": {"total": 1, "successful": 1, "failed": 0},
                    "hits": {"total": {"value": 2, "relation": "eq"}, "hits": hits}}
        single_result = {**response, "hits": {"total": {"value": 1, "relation": "eq"}, "hits": hits[:1]}}
        with mock.patch.object(harness, "http_json", side_effect=[{}, {"safe-loader-test": {}},
                               {}, response, single_result, {"safe-loader-test": {}}]) as http, \
             mock.patch("builtins.print"):
            loader = mock.Mock(return_value=subprocess.CompletedProcess([], 0, stderr=""))
            harness.validate_synthetic_recovery(base, loader)
        loader.assert_called_once_with("recovery-candidate-test")
        alias_mutations = [call for call in http.call_args_list if call.kwargs.get("method") == "PUT"]
        self.assertEqual(len(alias_mutations), 1)
        self.assertTrue(alias_mutations[0].args[0].endswith("/safe-loader-test/_alias/synthetic-live"))
        self.assertNotIn("_aliases", str(http.call_args_list))

    def test_refuses_an_unexpected_elasticsearch_cluster(self):
        with mock.patch.object(harness, "http_json", return_value={"cluster_name": "not-ours"}):
            with self.assertRaisesRegex(RuntimeError, "identity mismatch"):
                harness.wait_ready("http://127.0.0.1:1", "our-unique-cluster")


if __name__ == "__main__":
    unittest.main()
