"""Offline checks of the security drill helpers. No Docker or network calls."""
import contextlib
import importlib.util
import io
import tempfile
from types import SimpleNamespace
import subprocess
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("security_drill", ROOT / "data-loader/integration-security-docker.py")
drill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)
client_spec = importlib.util.spec_from_file_location("client_drill", ROOT / "data-loader/security_client_drill.py")
clients = importlib.util.module_from_spec(client_spec)
client_spec.loader.exec_module(clients)
negative_spec = importlib.util.spec_from_file_location("negative_drill", ROOT / "data-loader/security_negative_clients.py")
negative = importlib.util.module_from_spec(negative_spec)
negative_spec.loader.exec_module(negative)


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

    def test_negative_client_classifier_requires_specific_denial_evidence(self):
        positive_cases = [
            ("kibana", "ca", "Unable to retrieve version information from Elasticsearch nodes. self-signed certificate"),
            ("kibana", "credential", "Unable to retrieve version information from Elasticsearch nodes. security_exception: unable to authenticate service account"),
            ("kibana", "credential", "Unable to retrieve version information from Elasticsearch nodes. security_exception: failed to authenticate service account [elastic/kibana] with token name [synthetic-revoked]"),
            ("logstash", "ca", "Elasticsearch output: PKIX path building failed"),
            ("logstash", "credential", "Elasticsearch output got response code 401"),
        ]
        for client, reason, logs in positive_cases:
            with self.subTest(client=client, reason=reason):
                self.assertTrue(negative.failure_observed(client, reason, logs))
                self.assertFalse(negative.failure_observed(client, reason, "container stopped"))
        self.assertFalse(negative.failure_observed("kibana", "ca", "self-signed certificate"))
        self.assertFalse(negative.failure_observed("kibana", "credential", "failed to authenticate service account"))
        self.assertFalse(negative.failure_observed("logstash", "credential", "HTTP 401 from unrelated service"))
        self.assertFalse(negative.failure_observed("logstash", "ca", "Elasticsearch authentication failed"))

    def test_negative_diagnostic_flags_never_echo_log_content(self):
        flags = negative.diagnostic_flags("SECRET-TOKEN security_exception HTTP 401: failed to authenticate")
        self.assertIn("auth_word=yes", flags)
        self.assertIn("status_401=yes", flags)
        self.assertIn("status_403=no", flags)
        self.assertNotIn("SECRET-TOKEN", flags)
        self.assertNotIn("security_exception", flags)

    def test_negative_clients_refuse_to_run_without_positive_clients(self):
        with patch.object(drill.local, "require_local_docker") as docker_check:
            with self.assertRaisesRegex(RuntimeError, "require the positive client"):
                drill.main(with_clients=False, negative_clients=True)
            docker_check.assert_not_called()

    def test_negative_client_sequence_is_local_synthetic_and_redacted(self):
        seen, checks = [], []
        identifiers = iter(["a" * 64, "b" * 64, "c" * 64, "d" * 64, "e" * 64])
        def docker(args, timeout=60):
            seen.append(list(args))
            if args[0] == "create": return next(identifiers)
            if args[0] == "cp" and args[1].endswith(":/tmp/wrong-ca.zip"):
                with zipfile.ZipFile(args[2], "w") as archive:
                    archive.writestr("untrusted/untrusted.crt", b"different-synthetic-cert")
            return ""
        auth_checks = {}
        def request(url, context, method="GET", payload=None, authorization=None):
            if url.endswith("/_security/_authenticate"):
                auth_checks[authorization] = auth_checks.get(authorization, 0) + 1
                return (200, {}) if auth_checks[authorization] == 1 else (401, None)
            if "/_security/service/" in url:
                if method == "POST":
                    self.assertIsNone(payload)
                    return 200, {"token": {"value": "revoked-synthetic-token"}}
                if method == "DELETE": return 200, {"found": True}
            if url.endswith("/_security/api_key"):
                if method == "POST": return 200, {"id": "revoked-id", "api_key": "revoked-synthetic-key", "encoded": "revoked-encoded"}
                if method == "DELETE":
                    self.assertEqual(payload, {"ids": ["revoked-id"]})
                    return 200, {"invalidated_api_keys": ["revoked-id"]}
            if "/synthetic-ingestion/_doc/" in url: return 404, None
            raise AssertionError("Unexpected synthetic URL")
        adapter = SimpleNamespace(docker=docker, identifier=drill.identifier, request=request, expect_status=drill.expect_status)
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(negative, "wait_for_denial", side_effect=lambda d, i, c, r: checks.append((c, r))), \
             patch.object(negative.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as cleanup, \
             contextlib.redirect_stdout(output):
            negative.run(adapter, Path(folder), b"trusted-synthetic-cert", "test-network", "unique", "label=test", "https://test", None,
                         "synthetic-admin", "valid-synthetic-token", {"id": "valid-id", "api_key": "valid-synthetic-key"})
            for key in ("logstash-ca", "logstash-auth"):
                pipeline = (Path(folder) / ("pipeline-" + key) / "security-pipeline/movies.conf").read_text(encoding="utf-8")
                self.assertNotIn("synthetic-key", pipeline)
        self.assertEqual(checks, [("kibana", "ca"), ("kibana", "credential"), ("logstash", "ca"), ("logstash", "credential")])
        self.assertEqual(output.getvalue().count("PASS:"), 4)
        self.assertNotIn("synthetic-token", output.getvalue())
        self.assertNotIn("synthetic-key", output.getvalue())
        self.assertTrue(any(args[:3] == ["rm", "-f", "b" * 64] for args in seen))
        cleanup.assert_called_once()
        self.assertEqual(cleanup.call_args.args[0], ["docker", "rm", "-f", "a" * 64])

    def test_unexpected_status_fails_closed(self):
        drill.expect_status(401, 401, "anonymous")
        with self.assertRaisesRegex(RuntimeError, "expected HTTP 401"):
            drill.expect_status(200, 401, "anonymous")


if __name__ == "__main__":
    unittest.main()
