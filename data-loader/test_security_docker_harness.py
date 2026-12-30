"""Offline checks of the security drill helpers. No Docker or network calls."""
import contextlib
import importlib.util
import io
import tempfile
from types import SimpleNamespace
import subprocess
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("security_drill", ROOT / "data-loader/integration-security-docker.py")
drill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)
client_spec = importlib.util.spec_from_file_location("client_drill", ROOT / "data-loader/security_client_drill.py")
clients = importlib.util.module_from_spec(client_spec)
client_spec.loader.exec_module(clients)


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

    def test_bodyless_post_sends_no_json_document(self):
        fake_response = MagicMock()
        fake_response.status = 200
        fake_response.read.return_value = b'{"created":true}'
        fake_response.__enter__.return_value = fake_response
        opener = MagicMock()
        opener.open.return_value = fake_response
        with patch.object(drill.urllib.request, "build_opener", return_value=opener):
            status, body = drill.request("https://127.0.0.1:12345/_security/service/elastic/kibana/credential/token/test", None, "POST", None, "synthetic-auth")
        self.assertEqual(status, 200)
        self.assertTrue(body["created"])
        sent = opener.open.call_args.args[0]
        self.assertEqual(sent.get_method(), "POST")
        self.assertIsNone(sent.data)

    def test_remote_docker_refused_before_any_resources(self):
        with patch.object(drill.local, "require_local_docker", side_effect=RuntimeError("remote refused")), \
             patch.object(drill, "docker") as docker:
            with self.assertRaisesRegex(RuntimeError, "remote refused"):
                drill.main()
            docker.assert_not_called()

    def test_client_pipeline_uses_real_movie_input_filter_with_isolated_tls_output(self):
        source = (ROOT / "elk/logstash/pipeline/movies.conf").read_text(encoding="utf-8")
        pipeline = clients.build_movie_pipeline(source)
        self.assertIn('path            => "/tmp/security-pipeline/movies.ndjson"', pipeline)
        self.assertIn("event.set('user_score'", pipeline)
        self.assertIn('ssl_verification_mode => "full"', pipeline)
        self.assertIn('ssl_certificate_authorities => [ "/tmp/security-pipeline/ca.crt" ]', pipeline)
        self.assertIn('api_key => "${ES_TEST_API_KEY}"', pipeline)
        self.assertIn('index => "synthetic-ingestion"', pipeline)
        self.assertNotIn("ssl_enabled => false", pipeline)
        self.assertNotIn('index       => "elastiflix-movies"', pipeline)
        with self.assertRaises(RuntimeError):
            clients.build_movie_pipeline(source.replace("\noutput {", "\noutput_changed {"))

    def test_kibana_only_accepts_real_login_redirect_or_401_as_denial(self):
        self.assertTrue(clients.protected_status(401, None))
        self.assertTrue(clients.protected_status(302, "/login?next=x"))
        for status, location in ((200, None), (404, None), (302, "https://example.com/login"),
                                 (302, "//example.com/login"), (302, "/other"), (500, None)):
            with self.subTest(status=status, location=location):
                self.assertFalse(clients.protected_status(status, location))

    def test_kibana_endpoint_rejects_non_loopback_targets_without_network(self):
        for port, path in ((0, "/"), (65536, "/"), ("1", "/"), (5601, "//example.com"), (5601, "http://example.com")):
            with self.subTest(port=port, path=path), self.assertRaises(RuntimeError):
                clients.kibana_request(port, path)

    def test_synthetic_client_flow_and_cleanup_without_docker_or_network(self):
        seen = []
        kibana_id, logstash_id = "a" * 64, "b" * 64
        def docker(args, timeout=60):
            seen.append(list(args))
            if args[0] == "create":
                return kibana_id if any("kibana:9.1.0" in x for x in args) else logstash_id
            if args[0] == "inspect" and "--format" not in args:
                return '[{"NetworkSettings":{"Ports":{"5601/tcp":[{"HostIp":"127.0.0.1","HostPort":"12345"}]}}}]'
            if args[0] == "inspect": return "true"
            return ""
        def request(url, context, method="GET", payload=None, authorization=None):
            if "/_security/service/" in url:
                # ES 9.1 rejects even an empty JSON object for this endpoint.
                self.assertEqual(method, "POST")
                self.assertIsNone(payload)
                return 200, {"token": {"value": "synthetic-token"}}
            if url.endswith("/_security/api_key"): return 200, {"id": "test-id", "api_key": "test-secret", "encoded": "test-encoded"}
            if url.endswith("/_security/user"): return 403, None
            if url.endswith("/synthetic-ingestion") and method == "PUT": return 200, {"acknowledged": True}
            if url.endswith("/_doc/synthetic-1"): return 200, {"_source": {"title": "Synthetic Logstash Movie", "user_score": 7.5}}
            raise AssertionError("Unexpected synthetic URL")
        adapter = SimpleNamespace(docker=docker, identifier=drill.identifier, local=drill.local, request=request, expect_status=drill.expect_status)
        def kibana(port, path, auth=None):
            if path == "/api/status": return 200, None, b'{"status":{"overall":{"level":"available"}}}'
            return (200, None, b"{}") if auth else (401, None, b"")
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, patch.object(clients, "kibana_request", side_effect=kibana), \
             patch.object(clients.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as cleanup, \
             contextlib.redirect_stdout(output):
            clients.run(adapter, Path(folder), b"synthetic-cert", "test-network", "unique", "label=test", "https://test", None, "synthetic-auth")
            self.assertFalse((Path(folder) / "security-ca/http.key").exists())
            self.assertNotIn("test-secret", (Path(folder) / "security-pipeline/movies.conf").read_text(encoding="utf-8"))
        self.assertIn("PASS: Kibana", output.getvalue())
        self.assertIn("PASS: synthetic movie", output.getvalue())
        self.assertNotIn("synthetic-token", output.getvalue())
        self.assertNotIn("test-secret", output.getvalue())
        self.assertTrue(any(args[:3] == ["rm", "-f", kibana_id] for args in seen))
        cleanup.assert_called_once()
        self.assertEqual(cleanup.call_args.args[0], ["docker", "rm", "-f", logstash_id])

    def test_unexpected_status_fails_closed(self):
        drill.expect_status(401, 401, "anonymous")
        with self.assertRaisesRegex(RuntimeError, "expected HTTP 401"):
            drill.expect_status(200, 401, "anonymous")


if __name__ == "__main__":
    unittest.main()
