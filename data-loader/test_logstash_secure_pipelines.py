"""Static checks only; real Logstash/Elasticsearch integration is required."""
import contextlib
import importlib.util
import io
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import unittest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pipeline_drill", ROOT / "data-loader/security_pipeline_drill.py")
drill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)


class SecureLogstashPipelinesTest(unittest.TestCase):
    def test_secure_pipelines_preserve_reviewed_sources_and_use_distinct_keys(self):
        for name, secret in (("movies", "LOGSTASH_MOVIES_ES_API_KEY"), ("logs", "LOGSTASH_LOGS_ES_API_KEY")):
            with self.subTest(pipeline=name):
                original = (ROOT / "elk/logstash/pipeline" / (name + ".conf")).read_text(encoding="utf-8")
                secure = (ROOT / "elk/logstash/pipeline-secure" / (name + ".conf")).read_text(encoding="utf-8")
                marker = '    hosts       => [ "${ES_HOST}" ]\n'
                strict = (marker + '    api_key     => "${' + secret + '}"\n'
                          + '    ssl_enabled => true\n'
                          + '    ssl_certificate_authorities => [ "/run/secrets/elastiflix/elasticsearch-http-ca.crt" ]\n'
                          + '    ssl_verification_mode => "full"\n')
                old = marker + ('    ssl_enabled => false\n' if name == "movies" else '')
                self.assertEqual(original.count(old), 1)
                self.assertEqual(secure, original.replace(old, strict))
                self.assertEqual(secure.count("api_key     =>"), 1)
                self.assertEqual(secure.count("ssl_enabled => true"), 1)
                self.assertNotIn("ssl_enabled => false", secure)
                self.assertNotIn("verification_mode => \"none\"", secure)
                self.assertNotIn("${" + secret + ":", secure, "key must not have a default")

    def test_log_privacy_filter_is_preserved(self):
        text = (ROOT / "elk/logstash/pipeline-secure/logs.conf").read_text(encoding="utf-8")
        self.assertIn('"@version", "agent", "ecs", "input", "app", "message"', text)
        self.assertIn('"event",', text)
        self.assertIn('index       => "elastiflix-logs-%{+YYYY.MM.dd}"', text)


class SyntheticPipelineDrillTests(unittest.TestCase):
    def test_adaptation_preserves_tls_and_privacy_and_rejects_shape_drift(self):
        for kind in ("movies", "logs"):
            candidate = (ROOT / "elk/logstash/pipeline-secure" / (kind + ".conf")).read_text(encoding="utf-8")
            result = drill.adapt_candidate(candidate, kind)
            self.assertIn('ssl_verification_mode => "full"', result)
            self.assertIn('api_key     => "${LOGSTASH_' + kind.upper() + '_ES_API_KEY}"', result)
            self.assertIn('manage_template    => true', result)
            self.assertIn('ilm_enabled        => false', result)
            self.assertIn('synthetic-secure-' + kind, result)
            with self.assertRaisesRegex(RuntimeError, "shape changed"):
                drill.adapt_candidate(candidate.replace('ssl_enabled => true', 'ssl_enabled => false'), kind)
        with self.assertRaises(ValueError):
            drill.adapt_candidate("", "unexpected")

    def test_mocked_sequence_is_synthetic_scoped_and_cleans_by_recorded_id(self):
        calls = []
        ids = iter(["a" * 64, "b" * 64])
        def docker(args, timeout=60):
            calls.append(args)
            if args[0] == "create":
                self.assertIn("--label", args)
                self.assertNotIn("actual-secret", " ".join(args))
                return next(ids)
            if args[0] == "cp" and args[1].endswith("security-pipeline"):
                work = Path(args[1])
                self.assertNotIn("synthetic-secret", (work / "pipeline.conf").read_text(encoding="utf-8"))
                self.assertTrue((work / "ca.crt").is_file())
            return ""
        def request(url, context, method="GET", payload=None, authorization=None):
            if url.endswith("/_security/api_key"):
                return 200, {"id": "synthetic-id", "api_key": "synthetic-secret", "encoded": "synthetic-encoded"}
            if url.endswith("/_security/user") or url.endswith("/synthetic-movies/_doc/forbidden"):
                return 403, None
            if "/_index_template/elastiflix-" in url:
                return 200, {}
            if url.endswith("/synthetic-secure-movies/_search"):
                return 200, {"hits": {"hits": [{"_source": {"title": "Synthetic Pipeline Movie", "user_score": 7.5}}]}}
            if url.endswith("/synthetic-secure-logs/_search"):
                return 200, {"hits": {"hits": [{"_source": {"http_status": 200, "search_type": "lexical"}}]}}
            raise AssertionError("unexpected synthetic URL")
        def expect_status(actual, expected, _label): self.assertEqual(actual, expected)
        adapter = SimpleNamespace(docker=docker, identifier=lambda x: x, request=request, expect_status=expect_status)
        output = io.StringIO()
        suffix = "1" * 32
        with tempfile.TemporaryDirectory() as folder, patch.object(drill.subprocess, "run", return_value=SimpleNamespace(returncode=0)), contextlib.redirect_stdout(output):
            drill.run(adapter, Path(folder), b"synthetic-public-ca", "synthetic-network", suffix,
                      "elastiflix.disposable-security-test=" + suffix, "https://synthetic", None, "synthetic-admin")
        self.assertEqual(output.getvalue().count("PASS:"), 2)
        self.assertNotIn("synthetic-secret", output.getvalue())
        self.assertNotIn("SYNTHETIC_PRIVATE_TERM", output.getvalue())
        removals = [args for args in calls if args[:2] == ["rm", "-f"]]
        self.assertEqual(removals, [["rm", "-f", "a" * 64], ["rm", "-f", "b" * 64]])

    def test_refuses_changed_inputs_before_docker_or_requests(self):
        def forbidden(*args, **kwargs): raise AssertionError("no Docker or Elasticsearch calls allowed")
        adapter = SimpleNamespace(docker=forbidden, request=forbidden)
        for statuses in ((1, 0), (0, 1)):
            with self.subTest(statuses=statuses), tempfile.TemporaryDirectory() as folder, \
                 patch.object(drill.subprocess, "run", side_effect=[SimpleNamespace(returncode=x) for x in statuses]):
                with self.assertRaisesRegex(RuntimeError, "untracked, differ from HEAD"):
                    drill.run(adapter, Path(folder), b"ca", "network", "1" * 32,
                              "elastiflix.disposable-security-test=" + "1" * 32, "https://synthetic", None, "auth")


if __name__ == "__main__":
    unittest.main()
