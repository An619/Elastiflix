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
rotation_spec = importlib.util.spec_from_file_location("rotation_drill", ROOT / "data-loader/security_rotation_drill.py")
rotation = importlib.util.module_from_spec(rotation_spec)
rotation_spec.loader.exec_module(rotation)
backend_spec = importlib.util.spec_from_file_location("backend_drill", ROOT / "data-loader/security_backend_drill.py")
backend = importlib.util.module_from_spec(backend_spec)
backend_spec.loader.exec_module(backend)
loader_spec = importlib.util.spec_from_file_location("loader_drill", ROOT / "data-loader/security_loader_drill.py")
loader = importlib.util.module_from_spec(loader_spec)
loader_spec.loader.exec_module(loader)
probe_spec = importlib.util.spec_from_file_location("probe_drill", ROOT / "data-loader/security_probe_drill.py")
probe = importlib.util.module_from_spec(probe_spec)
probe_spec.loader.exec_module(probe)


class SecurityDrillTests(unittest.TestCase):
    def test_loader_drill_synthetic_sequence_and_scoped_cleanup(self):
        suffix = "1" * 32
        commands, state = [], {"case": ""}
        ids = iter(["a" * 64, "b" * 64, "c" * 64, "d" * 64])
        def docker(args, timeout=60):
            commands.append(args)
            if args[0] == "create":
                name = args[args.index("--name") + 1]
                state["case"] = next(part for part in ("cert", "good", "revoked", "wrong-ca") if "loader-" + part + "-" in name)
                return next(ids)
            if args[0] == "cp" and args[1].endswith(":/tmp/wrong.zip"):
                with zipfile.ZipFile(args[2], "w") as archive:
                    archive.writestr("wrong-ca/wrong-ca.crt", b"wrong-cert")
            if args[0] == "wait": return "0" if state["case"] == "good" else "1"
            return ""
        def request(url, context, method="GET", payload=None, authorization=None):
            if url.endswith("/_security/api_key"): return 200, {"encoded": "synthetic-key"}
            if url.endswith("/synthetic-movies/_doc/forbidden") or url.endswith("/_security/user"): return 403, None
            if url.endswith("/synthetic-loader-good/_doc/1"): return 200, {"_source": {"title": "Synthetic Loader Movie"}}
            if url.endswith("/synthetic-loader-revoked") or url.endswith("/synthetic-loader-wrong-ca"): return 404, None
            raise AssertionError("unexpected synthetic request")
        def process(args, **kwargs):
            if args[0] == "git": return SimpleNamespace(returncode=0)
            if args[1] == "logs":
                text = {"good": "All tasks completed successfully.", "revoked": "AuthenticationException", "wrong-ca": "TlsError"}[state["case"]]
                return SimpleNamespace(returncode=0, stdout=text, stderr="")
            raise AssertionError("unexpected cleanup")
        adapter = SimpleNamespace(docker=docker, identifier=drill.identifier, request=request, expect_status=drill.expect_status)
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, patch.object(loader.subprocess, "run", side_effect=process), contextlib.redirect_stdout(out):
            loader.run(adapter, Path(folder), b"trusted-cert", "network", suffix,
                       "elastiflix.disposable-security-test=" + suffix, "https://test", None, "auth", "revoked-key")
        self.assertEqual(out.getvalue().count("PASS:"), 3)
        self.assertNotIn("synthetic-key", out.getvalue())
        self.assertEqual(sum(c[0] == "create" for c in commands), 4)
        self.assertEqual(sum(c[:2] == ["rm", "-f"] for c in commands), 4)
        for cmd in [c for c in commands if c[0] == "create"]:
            self.assertIn("--label", cmd)
            self.assertIn("elastiflix.disposable-security-test=" + suffix, cmd)
            self.assertNotIn("synthetic-key", " ".join(cmd))

    def test_loader_drill_rejects_unreviewed_input_before_creating_resources(self):
        adapter = SimpleNamespace(docker=MagicMock())
        with tempfile.TemporaryDirectory() as folder, patch.object(loader.subprocess, "run", return_value=SimpleNamespace(returncode=1)), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "differ from HEAD"):
                loader.run(adapter, Path(folder), b"cert", "network", "1" * 32,
                           "elastiflix.disposable-security-test=" + "1" * 32, "https://test", None, "auth", "revoked")
        adapter.docker.assert_not_called()

    def test_probe_diagnostic_only_outputs_safe_classification(self):
        cases = [
            (SimpleNamespace(returncode=0, stdout='{"status":"green","timed_out":false}\n200', stderr="secret"), "expected_fields=yes, healthy=yes"),
            (SimpleNamespace(returncode=60, stdout="synthetic-secret\n000", stderr="synthetic-secret"), "expected_fields=no, healthy=no"),
            (SimpleNamespace(returncode=1, stdout="synthetic-secret", stderr="synthetic-secret"), "http=unknown"),
        ]
        for response, expected in cases:
            output = io.StringIO()
            with self.subTest(expected=expected), patch.object(probe.subprocess, "run", return_value=response), contextlib.redirect_stdout(output):
                probe.diagnostic("synthetic-container")
            self.assertIn(expected, output.getvalue())
            self.assertNotIn("synthetic-secret", output.getvalue())
            self.assertNotIn("Authorization", output.getvalue())

    def test_probe_drill_requires_label_and_tests_synthetic_denials(self):
        suffix = "1" * 32
        commands, outcomes = [], iter([0, 1, 0, 1])
        def docker(args, timeout=60):
            commands.append(args)
            if args[0] == "inspect": return suffix
            if args[0] == "create": return "a" * 64
            if args[0] == "cp" and args[1].endswith(":/tmp/wrong.zip"):
                with zipfile.ZipFile(args[2], "w") as archive:
                    archive.writestr("wrong-ca/wrong-ca.crt", b"wrong-ca")
            elif args[0] == "cp":
                source = Path(args[1])
                if source.is_dir():
                    self.assertEqual((source / "authorization").read_bytes(), b"Authorization: ApiKey good-synthetic\n")
                    self.assertNotIn(b"\r", (source / "check.sh").read_bytes())
                elif source.name == "authorization":
                    self.assertIn(source.read_bytes(), (b"Authorization: ApiKey good-synthetic\n", b"Authorization: ApiKey old-synthetic\n"))
            return ""
        keys = iter([{"id": "good-id", "encoded": "good-synthetic"}, {"id": "old-id", "encoded": "old-synthetic"}])
        def request(url, context, method="GET", payload=None, authorization=None):
            if url.endswith("/_security/api_key") and method == "POST": return 200, next(keys)
            if url.endswith("/_security/api_key") and method == "DELETE": return 200, {"invalidated_api_keys": ["old-id"]}
            if url.endswith("/_cluster/health"): return 401, None
            return 403, None
        def process(args, **kwargs):
            if args[0] == "git": return SimpleNamespace(returncode=0)
            if args[:2] == ["docker", "exec"]: return SimpleNamespace(returncode=next(outcomes), stdout="", stderr="")
            raise AssertionError("unexpected subprocess")
        adapter = SimpleNamespace(docker=docker, identifier=drill.identifier, request=request,
                                  expect_status=drill.expect_status, expect_tls_failure=MagicMock())
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, patch.object(probe.subprocess, "run", side_effect=process), \
             patch.object(Path, "write_text", side_effect=AssertionError("probe files must use binary mode")), \
             patch.object(probe.ssl, "create_default_context", return_value=object()), contextlib.redirect_stdout(output):
            probe.run(adapter, Path(folder), b"trusted-ca", "b" * 64, suffix,
                      "elastiflix.disposable-security-test=" + suffix, "https://test", None, "auth")
        self.assertEqual(output.getvalue().count("PASS:"), 2)
        self.assertNotIn("good-synthetic", output.getvalue())
        self.assertEqual(sum(c[:2] == ["rm", "-f"] for c in commands), 1)
        self.assertEqual(adapter.expect_tls_failure.call_count, 1)
        adapter.docker = MagicMock(return_value="wrong-label")
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(RuntimeError, "unlabeled"):
            probe.run(adapter, Path(folder), b"trusted-ca", "b" * 64, suffix,
                      "elastiflix.disposable-security-test=" + suffix, "https://test", None, "auth")
        adapter.docker.assert_called_once()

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

    def test_rotation_refuses_unlabeled_container_before_stop(self):
        seen = []
        def docker(args, timeout=60):
            seen.append(args)
            return "wrong-label"
        adapter = SimpleNamespace(docker=docker, identifier=drill.identifier)
        with self.assertRaisesRegex(RuntimeError, "not labeled"):
            rotation.swap_certificates(adapter, "a" * 64, "1" * 32, "/synthetic")
        self.assertTrue(all(args[0] != "stop" for args in seen))
        with self.assertRaisesRegex(RuntimeError, "Invalid disposable test suffix"):
            rotation.verify_owned(adapter, "a" * 64, "../not-safe")

    def test_rotation_mock_checks_overlap_swap_and_rollback(self):
        suffix = "1" * 32
        es_id, generator_id = "a" * 64, "b" * 64
        state = {"cert": b"old-synthetic-cert", "stopped": False, "staged": None, "transitions": []}
        seen = []
        def docker(args, timeout=60):
            seen.append(list(args))
            if args[0] == "inspect" and "--format" in args:
                if "Config.Labels" in args[2]: return suffix
                return "false" if state["stopped"] else "true"
            if args[0] == "inspect":
                return '[{"NetworkSettings":{"Ports":{"9200/tcp":[{"HostIp":"127.0.0.1","HostPort":"12345"}]}}}]'
            if args[0] == "create": return generator_id
            if args[0] == "cp" and args[1] == generator_id + ":/tmp/rotation.zip":
                with zipfile.ZipFile(args[2], "w") as archive:
                    archive.writestr("rotation-es/rotation-es.crt", b"new-synthetic-cert")
                    archive.writestr("rotation-es/rotation-es.key", b"new-synthetic-private")
                return ""
            if args[0] == "stop":
                self.assertEqual(args[-1], es_id)
                state["stopped"] = True
                state["transitions"].append("stop")
                return ""
            if args[0] == "cp":
                self.assertTrue(state["stopped"])
                self.assertTrue(args[2].startswith(es_id + ":" + rotation.CONFIG_DIR + "/"))
                if args[2].endswith("http.crt"): state["staged"] = Path(args[1]).read_bytes()
                return ""
            if args[0] == "start":
                if args[-1] == generator_id: return ""
                self.assertEqual(args[-1], es_id)
                state["cert"] = state["staged"]
                state["stopped"] = False
                state["transitions"].append(state["cert"])
                return ""
            raise AssertionError("Unexpected synthetic Docker command")
        def request(url, context, method="GET", payload=None, authorization=None):
            self.assertIn(state["cert"].decode(), context)
            if url.endswith("/_doc/1"): return 200, {"_source": {"title": "Synthetic One"}}
            return 200, {"cluster_name": "synthetic-cluster"}
        def rejected(url, context):
            self.assertNotIn(state["cert"].decode(), context)
        adapter = SimpleNamespace(identifier=drill.identifier, docker=docker, local=drill.local, request=request,
                                  expect_status=drill.expect_status, expect_tls_failure=rejected)
        def process(args, **kwargs):
            if args[0] == "node":
                payload = __import__("json").loads(kwargs["input"])
                self.assertIn(state["cert"].decode(), payload["ca"])
                self.assertEqual(payload["apiKey"], "synthetic-private-api-key")
                return SimpleNamespace(returncode=0, stdout="PASS: actual Search UI connector", stderr="")
            self.assertEqual(args, ["docker", "rm", "-f", generator_id])
            return SimpleNamespace(returncode=0)
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(rotation.ssl, "create_default_context", side_effect=lambda cadata: cadata), \
             patch.object(rotation.subprocess, "run", side_effect=process), contextlib.redirect_stdout(output):
            old_dir = Path(folder) / "security-certs"
            old_dir.mkdir()
            (old_dir / "http.crt").write_bytes(b"old-synthetic-cert")
            (old_dir / "http.key").write_bytes(b"old-synthetic-private")
            rotation.run(adapter, folder, b"old-synthetic-cert", es_id, "synthetic-cluster", suffix, "label=test", "synthetic-admin", "synthetic-private-api-key")
        self.assertEqual(state["transitions"], ["stop", b"new-synthetic-cert", "stop", b"old-synthetic-cert"])
        self.assertEqual(output.getvalue().count("PASS:"), 3)
        self.assertNotIn("synthetic-private-api-key", output.getvalue())
        self.assertNotIn("synthetic-private", output.getvalue())

    def test_backend_context_copies_only_tracked_clean_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            backend.prepare_context(folder)
            work = Path(folder)
            self.assertTrue((work / "Dockerfile.prod").is_file())
            self.assertEqual((work / "Dockerfile.prod.dockerignore").read_bytes(), (ROOT / "backend/Dockerfile.prod.dockerignore").read_bytes())
            self.assertEqual((work / "src/Backend.js").read_bytes(), (ROOT / "backend/src/Backend.js").read_bytes())
            self.assertFalse((work / ".env").exists())
            self.assertFalse((work / "node_modules").exists())
            self.assertFalse((work / "secrets").exists())
        with tempfile.TemporaryDirectory() as folder, patch.object(backend.subprocess, "run", side_effect=[
            SimpleNamespace(returncode=1), SimpleNamespace(stdout=b"backend/src/Backend.js\0")
        ]):
            with self.assertRaisesRegex(RuntimeError, "differ from HEAD"):
                backend.prepare_context(folder)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_backend_endpoint_rejects_non_loopback_targets_without_network(self):
        for port, path in ((0, "/healthz"), (65536, "/healthz"), ("1", "/healthz"), (12345, "//example.com"), (12345, "/admin")):
            with self.subTest(port=port, path=path), self.assertRaises(RuntimeError):
                backend.backend_request(port, path)

    def test_backend_broker_evidence_is_sanitized(self):
        with patch.object(backend.subprocess, "run", return_value=SimpleNamespace(stdout='{"event":"rabbitmq_fail"}\n', stderr="")):
            self.assertTrue(backend.observed_broker_failure("synthetic-id", "synthetic-key"))
        with patch.object(backend.subprocess, "run", return_value=SimpleNamespace(stdout="synthetic-key", stderr="")):
            with self.assertRaisesRegex(RuntimeError, "synthetic credential") as error:
                backend.observed_broker_failure("synthetic-id", "synthetic-key")
            self.assertNotIn("synthetic-key", str(error.exception))
        with patch.object(backend.subprocess, "run", return_value=SimpleNamespace(stdout="Synthetic", stderr="")):
            with self.assertRaisesRegex(RuntimeError, "synthetic search term"):
                backend.observed_broker_failure("synthetic-id", "synthetic-key")

    def test_backend_drill_does_not_overwrite_existing_image_tag(self):
        suffix = "1" * 32
        image = "elastiflix-security-backend:" + suffix
        commands = []
        def docker(args, timeout=60):
            commands.append(args)
            return image if args[:2] == ["image", "ls"] else ""
        adapter = SimpleNamespace(docker=docker, identifier=drill.identifier, expect_status=drill.expect_status)
        with tempfile.TemporaryDirectory() as folder, patch.object(backend, "prepare_context"), \
             patch.object(backend.subprocess, "run") as cleanup, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "already exists"):
                backend.run(adapter, folder, b"ca", "network", suffix, "elastiflix.disposable-security-test=" + suffix, "valid", "revoked")
        self.assertFalse(any(args[0] == "build" for args in commands))
        cleanup.assert_not_called()

    def test_backend_drill_refuses_to_remove_image_if_label_changed(self):
        suffix = "1" * 32
        def docker(args, timeout=60):
            if args[:2] == ["image", "inspect"]: return "unexpected-label"
            return ""
        adapter = SimpleNamespace(docker=docker, identifier=drill.identifier, expect_status=drill.expect_status)
        with tempfile.TemporaryDirectory() as folder, patch.object(backend, "prepare_context"), \
             patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="unexpected-label")) as cleanup, \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "label mismatch"):
                backend.run(adapter, folder, b"ca", "network", suffix, "elastiflix.disposable-security-test=" + suffix, "valid", "revoked")
        cleanup.assert_called_once()
        self.assertEqual(cleanup.call_args.args[0][:3], ["docker", "image", "inspect"])

    def test_backend_stop_rejects_missing_running_state_and_nonzero_exit(self):
        for before, after in (("false", "exited 0 false"), ("true", "exited 137 false"),
                              ("true", "exited 0 true"), ("true", "running 0 false")):
            def docker(args, timeout=60):
                if args[0] == "stop": return ""
                return before if args[2] == "{{.State.Running}}" else after
            with self.subTest(before=before, after=after), self.assertRaises(RuntimeError):
                backend.verify_graceful_stop(SimpleNamespace(docker=docker), "synthetic-id")

    def test_backend_drill_is_synthetic_and_cleans_only_owned_resources(self):
        seen, state = [], {"case": None}
        ids = iter(["a" * 64, "b" * 64, "c" * 64, "d" * 64])
        def docker(args, timeout=60):
            seen.append(list(args))
            if args[:2] == ["image", "inspect"]: return "1" * 32
            if args[:2] == ["inspect", "--format"] and args[2] == "{{.State.Running}}": return "true"
            if args[:2] == ["inspect", "--format"] and "State.ExitCode" in args[2]: return "exited 0 false"
            if args[0] == "build":
                context = Path(args[-1])
                self.assertFalse((context / "secrets").exists())
            if args[0] == "create":
                name = args[args.index("--name") + 1]
                state["case"] = next((x for x in ("backend-good", "backend-bad-key", "backend-bad-ca", "backend-ca-generator") if x in name), None)
                return next(ids)
            if args[0] == "cp" and args[1].endswith(":/tmp/untrusted.zip"):
                with zipfile.ZipFile(args[2], "w") as archive:
                    archive.writestr("untrusted/untrusted.crt", b"wrong-synthetic-ca")
            return ""
        def request(port, path, payload=None):
            if path == "/readyz": return (200 if state["case"] == "backend-good" else 503), None
            if state["case"] != "backend-good": return 500, {"error": "search_failed"}
            if path == "/api/autocomplete": return 200, {"autocompletedResults": [{"title": {"raw": "Synthetic One"}}]}
            length = len(payload.get("state", {}).get("searchTerm", ""))
            if length > 32000: return 413, {"error": "request_too_large"}
            if length > 256: return 400, {"error": "invalid_search_request"}
            return 200, {"results": [{"title": {"raw": "Synthetic One"}}]}
        adapter = SimpleNamespace(docker=docker, identifier=drill.identifier, expect_status=drill.expect_status)
        output = io.StringIO()
        def prepare(work): (Path(work) / "Dockerfile.prod").write_text("synthetic", encoding="utf-8")
        with tempfile.TemporaryDirectory() as folder, patch.object(backend, "prepare_context", side_effect=prepare), \
             patch.object(backend, "wait_backend", return_value=12345), patch.object(backend, "backend_request", side_effect=request), \
             patch.object(backend, "observed_broker_failure", return_value=True), \
             patch.object(backend.subprocess, "run", side_effect=[SimpleNamespace(returncode=0, stdout="1" * 32), SimpleNamespace(returncode=0)]) as cleanup, \
             contextlib.redirect_stdout(output):
            backend.run(adapter, Path(folder), b"trusted-synthetic-ca", "test-network", "1" * 32, "elastiflix.disposable-security-test=" + "1" * 32,
                        "valid-synthetic-api-key", "revoked-synthetic-api-key")
        self.assertEqual(output.getvalue().count("PASS:"), 4)
        self.assertTrue(any(args[:3] == ["stop", "--time", "18"] for args in seen))
        self.assertNotIn("synthetic-api-key", output.getvalue())
        self.assertNotIn("synthetic-rabbit-password", output.getvalue())
        self.assertEqual(sum(args[0] == "create" for args in seen), 4)
        self.assertEqual(sum(args[:2] == ["rm", "-f"] for args in seen), 4)
        self.assertEqual(cleanup.call_count, 2)
        self.assertEqual(cleanup.call_args.args[0], ["docker", "image", "rm", "elastiflix-security-backend:" + "1" * 32])

    def test_unexpected_status_fails_closed(self):
        drill.expect_status(401, 401, "anonymous")
        with self.assertRaisesRegex(RuntimeError, "expected HTTP 401"):
            drill.expect_status(200, 401, "anonymous")


if __name__ == "__main__":
    unittest.main()
