"""Mocked synthetic-stack control-flow and cleanup tests; no Docker or network."""
import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("stack_drill", ROOT / "data-loader/security_stack_drill.py")
stack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stack)


class StackDrillTests(unittest.TestCase):
    def test_mocked_four_components_overlap_and_cleanup_is_scoped(self):
        suffix = "1" * 32
        ids = iter(["a" * 64, "b" * 64, "c" * 64, "d" * 64])
        created, commands, cleanups = [], [], []
        def docker(args, timeout=60):
            commands.append(args)
            if args[:2] == ["image", "inspect"]: return suffix
            if args[0] == "create":
                self.assertEqual(args[args.index("--label") + 1], stack.LABEL_KEY + "=" + suffix)
                cid = next(ids)
                created.append(cid)
                return cid
            if args[:2] == ["inspect", "--format"]: return "true"
            if args[0] == "inspect": return '[{"NetworkSettings":{"Ports":{"5601/tcp":[{"HostIp":"127.0.0.1","HostPort":"12345"}],"8080/tcp":[{"HostIp":"127.0.0.1","HostPort":"12346"}]}}}]'
            if args[0] == "cp" and Path(args[1]).is_dir() and Path(args[1]).name == "security-pipeline":
                self.assertNotIn("synthetic-secret", (Path(args[1]) / "pipeline.conf").read_text(encoding="utf-8"))
            return ""
        def request(url, context, method="GET", payload=None, authorization=None):
            if url.endswith("/_security/api_key"):
                self.assertTrue(payload["name"].startswith("synthetic-stack-"))
                return 200, {"id": "synthetic-id", "api_key": "synthetic-secret", "encoded": "synthetic-encoded"}
            if "/credential/token/" in url: return 200, {"token": {"value": "synthetic-token"}}
            if url.endswith("/_security/user") or url.endswith("/_doc/forbidden"): return 403, None
            if url.endswith("/_doc/synthetic-stack-1"):
                self.assertEqual(len(created), 4)
                self.assertEqual(cleanups, [], "all four clients must remain alive during indexing")
                return 200, {"_source": {"title": "Synthetic Coordinated Movie"}}
            if url.endswith("/_refresh"): return 200, {}
            raise AssertionError("unexpected test endpoint")
        def process(args, **kwargs):
            if args[0] == "git": return SimpleNamespace(returncode=0)
            if args[:3] == ["docker", "image", "inspect"]: return SimpleNamespace(returncode=0, stdout=suffix)
            if args[:3] == ["docker", "rm", "-f"] or args[:3] == ["docker", "image", "rm"]:
                cleanups.append(args)
                return SimpleNamespace(returncode=0)
            raise AssertionError("unexpected subprocess")
        def kibana(_port, path, authorization=None):
            self.assertEqual(cleanups, [], "all four clients must remain alive during Kibana checks")
            if path == "/api/status": return 200, None, b'{"status":{"overall":{"level":"available"}}}'
            if authorization: return 200, None, b"{}"
            return 401, None, b""
        def prepare(path): (Path(path) / "Dockerfile.prod").write_bytes(b"synthetic")
        def expect(actual, expected, _message): self.assertEqual(actual, expected)
        adapter = SimpleNamespace(docker=docker, identifier=lambda value: value, request=request,
                                  expect_status=expect, local=SimpleNamespace(loopback_port=lambda _: 12345))
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, patch.object(stack.subprocess, "run", side_effect=process), \
             patch.object(stack, "prepare_context", side_effect=prepare), patch.object(stack, "prepare_frontend", side_effect=prepare), \
             patch.object(stack, "verify_frontend") as frontend_check, patch.object(stack, "wait_backend", return_value=12346), \
             patch.object(stack, "backend_request", return_value=(200, {"results": [{"title": {"raw": "Synthetic Coordinated Movie"}}]})), \
             patch.object(stack, "kibana_request", side_effect=kibana), contextlib.redirect_stdout(output):
            stack.run(adapter, Path(folder), b"synthetic-ca", "synthetic-network", suffix,
                      stack.LABEL_KEY + "=" + suffix, "https://synthetic", None, "synthetic-admin")
        self.assertEqual(output.getvalue().count("PASS:"), 3)
        frontend_check.assert_called_once_with(12345, "Synthetic Coordinated Movie")
        self.assertNotIn("synthetic-secret", output.getvalue())
        self.assertNotIn("synthetic-token", output.getvalue())
        self.assertEqual([x[3] for x in cleanups if x[:3] == ["docker", "rm", "-f"]], list(reversed(created)))
        self.assertEqual(cleanups[-2:], [["docker", "image", "rm", "elastiflix-security-stack-frontend:" + suffix],
                                         ["docker", "image", "rm", "elastiflix-security-stack-backend:" + suffix]])
        self.assertFalse(any(x[:2] == ["rm", "-f"] for x in commands), "no client removed before final checks")

    def test_unexpected_index_status_is_sanitized(self):
        # Exercise the real stack path up to the lookup, without a Docker daemon.
        suffix = "2" * 32
        ids = iter(["a" * 64, "b" * 64, "c" * 64, "d" * 64])
        def docker(args, timeout=60):
            if args[:2] == ["image", "inspect"]: return suffix
            if args[0] == "create": return next(ids)
            if args[0] == "inspect": return '[{"NetworkSettings":{"Ports":{"5601/tcp":[],"8080/tcp":[]}}}]'
            return ""
        def request(url, context, method="GET", payload=None, authorization=None):
            if url.endswith("/_security/api_key"): return 200, {"id": "id", "api_key": "secret", "encoded": "encoded"}
            if "/credential/token/" in url: return 200, {"token": {"value": "token"}}
            if url.endswith("/_security/user") or url.endswith("/_doc/forbidden"): return 403, None
            if url.endswith("/_doc/synthetic-stack-1"): return 503, {"secret": "never print this"}
            raise AssertionError("unexpected endpoint")
        def process(args, **kwargs):
            if args[0] == "git": return SimpleNamespace(returncode=0)
            return SimpleNamespace(returncode=0, stdout=suffix)
        adapter = SimpleNamespace(docker=docker, identifier=lambda v: v, request=request,
                                  expect_status=lambda actual, expected, message: self.assertEqual(actual, expected),
                                  local=SimpleNamespace(loopback_port=lambda _: 12345))
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, patch.object(stack.subprocess, "run", side_effect=process), \
             patch.object(stack, "prepare_context"), patch.object(stack, "prepare_frontend"), \
             patch.object(stack, "wait_backend", return_value=12345), contextlib.redirect_stdout(output):
            with self.assertRaisesRegex(RuntimeError, "Synthetic stack index lookup returned HTTP 503") as failure:
                stack.run(adapter, Path(folder), b"ca", "network", suffix, stack.LABEL_KEY + "=" + suffix,
                          "https://synthetic", None, "auth")
        self.assertNotIn("never print this", str(failure.exception) + output.getvalue())

    def test_frontend_requires_static_page_proxy_result_and_no_store(self):
        root = (200, {"x-content-type-options": "nosniff"}, b'<div id="root"></div>')
        good = (200, {"x-content-type-options": "nosniff", "cache-control": "no-store"},
                b'{"results":[{"title":{"raw":"Synthetic Movie"}}]}')
        with patch.object(stack, "frontend_request", side_effect=[root, good]):
            stack.verify_frontend(12345, "Synthetic Movie")
        for bad in ((200, {}, good[2]), (500, good[1], good[2]), (200, good[1], b'not json'),
                    (200, good[1], b'{"results":[]}')):
            with self.subTest(bad=bad), patch.object(stack, "frontend_request", side_effect=[root, bad]):
                with self.assertRaises(RuntimeError):
                    stack.verify_frontend(12345, "Synthetic Movie")

    def test_existing_image_tag_is_not_overwritten_or_removed(self):
        suffix = "1" * 32
        image = "elastiflix-security-stack-backend:" + suffix
        commands = []
        def docker(args, timeout=60):
            commands.append(args)
            return image if args[:2] == ["image", "ls"] else ""
        adapter = SimpleNamespace(docker=docker)
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(stack.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as process, \
             patch.object(stack, "prepare_context"), patch.object(stack, "prepare_frontend"), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "already exists"):
                stack.run(adapter, Path(folder), b"ca", "network", suffix,
                          stack.LABEL_KEY + "=" + suffix, "https://synthetic", None, "auth")
        self.assertFalse(any(args[0] == "build" for args in commands))
        self.assertEqual(process.call_count, 2, "only the two local Git checks may run")

    def test_rejects_invalid_identity_before_any_external_call(self):
        def forbidden(*args, **kwargs): raise AssertionError("external call must not occur")
        adapter = SimpleNamespace(docker=forbidden, request=forbidden)
        with tempfile.TemporaryDirectory() as folder, patch.object(stack.subprocess, "run", side_effect=forbidden):
            with self.assertRaisesRegex(RuntimeError, "identity"):
                stack.run(adapter, Path(folder), b"ca", "network", "invalid", "invalid", "https://synthetic", None, "auth")

    def test_modified_or_untracked_pipeline_is_rejected_before_resource_creation(self):
        def forbidden(*args, **kwargs): raise AssertionError("Docker must not run")
        adapter = SimpleNamespace(docker=forbidden)
        for results in ((1, 0), (0, 1)):
            with self.subTest(results=results), tempfile.TemporaryDirectory() as folder, \
                 patch.object(stack.subprocess, "run", side_effect=[SimpleNamespace(returncode=x) for x in results]):
                with self.assertRaisesRegex(RuntimeError, "untracked, modified"):
                    stack.run(adapter, Path(folder), b"ca", "network", "1" * 32,
                              stack.LABEL_KEY + "=" + "1" * 32, "https://synthetic", None, "auth")


if __name__ == "__main__":
    unittest.main()
