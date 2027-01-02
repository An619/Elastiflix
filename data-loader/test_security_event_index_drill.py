import contextlib
import io
import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import security_event_index_drill as drill


class EventIndexDrillTests(unittest.TestCase):
    def test_synthetic_index_identity_scope_and_stdin_only_credentials(self):
        suffix = "a" * 32
        index = "elastiflix-search-events-v1-" + suffix
        requests = []
        def request(url, context, method="GET", payload=None, authorization=None):
            requests.append((url, method, payload, authorization))
            if url.endswith("/_security/api_key"): return 200, {"encoded":"synthetic-key"}
            if url.endswith("/synthetic-movies/_doc/forbidden") or url.endswith("/_security/user"): return 403, None
            if url.endswith("/_count"): return 200, {"count":2}
            return 200, {}
        def expect(actual, expected, description): self.assertEqual(actual, expected, description)
        def node(args, **kwargs):
            config = json.loads(kwargs["input"])
            self.assertEqual(config["port"],12345); self.assertEqual(config["index"],index)
            self.assertEqual(config["apiKey"],"synthetic-key")
            self.assertNotIn("synthetic-key",str(args))
            return subprocess.CompletedProcess(args,0,"PASS synthetic\n","")
        adapter = SimpleNamespace(request=request,expect_status=expect)
        with patch.object(drill.subprocess,"run",side_effect=node), contextlib.redirect_stdout(io.StringIO()):
            drill.run(adapter,b"-----BEGIN CERTIFICATE-----\nsynthetic",12345,suffix,"https://127.0.0.1:12345",object(),"admin")
        self.assertEqual(requests[0][0],"https://127.0.0.1:12345/" + index)
        self.assertEqual(requests[1][2]["role_descriptors"]["event_writer"]["indices"][0]["names"],[index])
        self.assertEqual(requests[1][2]["role_descriptors"]["event_writer"]["indices"][0]["privileges"],["create_doc","read","view_index_metadata"])

    def test_rejects_untrusted_index_suffix_and_port_before_requests(self):
        adapter = SimpleNamespace(request=lambda *a,**k:self.fail("unexpected request"), expect_status=lambda *a:None)
        for port,suffix in [(0,"a"*32),(12345,"../private"),(65536,"a"*32)]:
            with self.assertRaises(RuntimeError): drill.run(adapter,b"cert",port,suffix,"ignored",None,"ignored")

    def test_node_failure_suppresses_raw_output(self):
        def request(url, context, method="GET", payload=None, authorization=None):
            if url.endswith("/_security/api_key"):return 200,{"encoded":"synthetic-key"}
            if url.endswith("/synthetic-movies/_doc/forbidden") or url.endswith("/_security/user"):return 403,None
            return 200,{}
        def expect(actual,expected,description): self.assertEqual(actual,expected)
        with patch.object(drill.subprocess,"run",return_value=subprocess.CompletedProcess([],1,"private","private")):
            with self.assertRaises(RuntimeError) as failure:
                drill.run(SimpleNamespace(request=request,expect_status=expect),b"cert",12345,"a"*32,"https://127.0.0.1:12345",None,"admin")
        self.assertNotIn("private",str(failure.exception))


if __name__ == "__main__": unittest.main()
