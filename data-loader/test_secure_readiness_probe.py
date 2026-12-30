"""Offline candidate readiness probe tests, using a fake curl only."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/elasticsearch-secure-readiness.sh"


@unittest.skipIf(os.name == "nt", "POSIX shell test; run under a POSIX Python environment")
class SecureReadinessTests(unittest.TestCase):
    def run_probe(self, header="Authorization: ApiKey c3ludGhldGlj\n", body='{"status":"green","timed_out":false}', curl_status=0, ca=True):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            ca_path, header_path = path / "ca.crt", path / "authorization"
            if ca:
                ca_path.write_text("synthetic ca", encoding="utf-8")
            header_path.write_text(header, encoding="utf-8")
            curl = path / "curl"
            curl.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "$ARGS_FILE"\nprintf "%s" "$TEST_BODY"\nexit "$TEST_STATUS"\n', encoding="utf-8")
            curl.chmod(0o755)
            args_path = path / "args"
            env = dict(os.environ, PATH=str(path) + os.pathsep + os.environ["PATH"],
                       ARGS_FILE=str(args_path), TEST_BODY=body, TEST_STATUS=str(curl_status))
            result = subprocess.run(["bash", "-c", 'source "$1"; secure_readiness "$2" "$3"', "probe-test",
                                     str(SCRIPT), str(ca_path), str(header_path)],
                                    env=env, capture_output=True, text=True, timeout=10)
            args = args_path.read_text(encoding="utf-8").splitlines() if args_path.exists() else []
            return result, args

    def test_green_yellow_and_field_order_succeed(self):
        for body in ('{"status":"green","timed_out":false}',
                     '{ "timed_out" : false, "status" : "yellow" }'):
            result, args = self.run_probe(body=body)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, "")
            self.assertIn('--cacert', args)
            self.assertIn('--noproxy', args)
            self.assertIn('--proto', args)
            self.assertIn('=https', args)
            self.assertEqual(args[0], '-q')
            self.assertTrue(any(x.startswith('@') and x.endswith('authorization') for x in args))
            self.assertTrue(any(x.startswith('https://127.0.0.1:9200/') for x in args))
            self.assertFalse(any('c3ludGhldGlj' in x for x in args))

    def test_rejects_unhealthy_or_malformed_responses_without_logging(self):
        for body in ('{"status":"red","timed_out":false}', '{"status":"yellow","timed_out":true}',
                     '{"status":"green"}', '{"status":"green","timed_out":false,"extra":1}',
                     '{"status":"green","timed_out":falsehood}', '', 'sensitive response'):
            with self.subTest(body=body):
                result, _ = self.run_probe(body=body)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout + result.stderr, '')

    def test_rejects_bad_headers_and_curl_failures_without_leaking(self):
        for header in ('', 'Authorization: ApiKey abc\nX-Evil: yes\n', 'Authorization: Basic abc\n',
                       'Authorization: ApiKey a b\n', 'Authorization: ApiKey ' + 'a' * 4096):
            with self.subTest(header=header[:25]):
                result, args = self.run_probe(header=header)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(args, [])
                self.assertEqual(result.stdout + result.stderr, '')
        result, _ = self.run_probe(body='private diagnostic', curl_status=22)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout + result.stderr, '')
        result, args = self.run_probe(ca=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(args, [])


if __name__ == '__main__':
    unittest.main()
