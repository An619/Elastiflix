"""Offline tests for the synthetic snapshot drill; never starts Docker."""
import importlib.util
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("recovery_candidate", HERE / "recovery_candidate.py")
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)
spec = importlib.util.spec_from_file_location("snapshot_test", HERE / "integration-snapshot-docker.py")
snapshot = importlib.util.module_from_spec(spec)
with mock.patch.dict(sys.modules, {"recovery_candidate": recovery}):
    spec.loader.exec_module(snapshot)


class SnapshotDrillTests(unittest.TestCase):
    def test_snapshot_and_restore_require_complete_shards_and_correct_index(self):
        complete = {"snapshot": {"state": "SUCCESS", "failures": [], "indices": [snapshot.SOURCE_INDEX],
                    "shards": {"total": 1, "successful": 1, "failed": 0}}}
        snapshot.verify_shards(complete, snapshot.SOURCE_INDEX, snapshot=True)
        for value in ({"snapshot": {**complete["snapshot"], "state": "PARTIAL"}},
                      {"snapshot": {**complete["snapshot"], "failures": [{}]}},
                      {"snapshot": {**complete["snapshot"], "indices": ["unexpected"]}},
                      {"snapshot": {**complete["snapshot"], "shards": {"total": 2, "successful": 1, "failed": 1}}},
                      {"snapshot": {**complete["snapshot"], "shards": {"total": 1, "successful": 1, "failed": False}}}):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                snapshot.verify_shards(value, snapshot.SOURCE_INDEX, snapshot=True)
        restored = {"snapshot": {"indices": [snapshot.TARGET_INDEX],
                     "shards": {"total": 1, "successful": 1, "failed": 0}}}
        snapshot.verify_shards(restored, snapshot.TARGET_INDEX)
        with self.assertRaises(RuntimeError):
            snapshot.verify_shards(restored, snapshot.SOURCE_INDEX)

    def test_restore_requires_exact_synthetic_data(self):
        hits = [{"_index": snapshot.TARGET_INDEX, "_id": key, "_source": value}
                for key, value in snapshot.EXPECTED.items()]
        response = {"timed_out": False, "_shards": {"total": 1, "successful": 1, "failed": 0},
                    "hits": {"total": {"value": len(hits), "relation": "eq"}, "hits": hits}}
        self.assertTrue(snapshot.verify_restored_search(response)["verified"])
        hits[0] = {**hits[0], "_source": {**hits[0]["_source"], "title": "corrupt"}}
        with self.assertRaisesRegex(RuntimeError, "differ"):
            snapshot.verify_restored_search(response)
        with self.assertRaises(ValueError):
            snapshot.verify_restored_search({**response, "timed_out": True})

    def test_existing_candidate_or_permission_failure_stops_drill(self):
        with mock.patch.object(snapshot.local, "http_json", return_value={}):
            with self.assertRaisesRegex(RuntimeError, "already exists"):
                snapshot.assert_absent("http://127.0.0.1:1/index")
        with mock.patch.object(snapshot.local, "http_json", side_effect=urllib.error.HTTPError("x", 404, "not found", {}, None)):
            snapshot.assert_absent("http://127.0.0.1:1/index")
        with mock.patch.object(snapshot.local, "http_json", side_effect=urllib.error.HTTPError("x", 403, "forbidden", {}, None)):
            with self.assertRaises(urllib.error.HTTPError):
                snapshot.assert_absent("http://127.0.0.1:1/index")

    def test_mocked_drill_separates_clusters_and_never_moves_control_alias(self):
        source_id, target_id = "a" * 64, "b" * 64
        source_net, target_net = "c" * 64, "d" * 64
        hits = [{"_index": snapshot.TARGET_INDEX, "_id": key, "_source": value}
                for key, value in snapshot.EXPECTED.items()]
        def response(items):
            return {"timed_out": False, "_shards": {"total": 1, "successful": 1, "failed": 0},
                    "hits": {"total": {"value": len(items), "relation": "eq"}, "hits": items}}
        def fake_http(url, method="GET", data=None):
            if url.endswith("/" + snapshot.TARGET_INDEX) and method == "GET":
                raise urllib.error.HTTPError(url, 404, "not found", {}, None)
            if "/_alias/" + snapshot.CONTROL_ALIAS in url and method == "GET":
                return {snapshot.CONTROL_INDEX: {}}
            if url.endswith("/_mapping"):
                return {snapshot.TARGET_INDEX: {"mappings": snapshot.MAPPINGS}}
            if "/_search?" in url:
                return response(hits[:1] if "match_phrase" in data["query"] else hits)
            return {"acknowledged": True}
        def fake_run(cmd, **kwargs):
            if cmd[:2] == ["docker", "version"]:
                return SimpleNamespace(stdout="29.0.0\n")
            if cmd[:2] == ["docker", "cp"] and cmd[2].startswith(source_id + ":"):
                (Path(cmd[3]) / Path(snapshot.REPO_PATH).name).mkdir()
            return SimpleNamespace(stdout="", returncode=0)
        complete = {"snapshot": {"state": "SUCCESS", "failures": [], "indices": [snapshot.SOURCE_INDEX],
                    "shards": {"total": 1, "successful": 1, "failed": 0}}}
        restored = {"snapshot": {"indices": [snapshot.TARGET_INDEX],
                    "shards": {"total": 1, "successful": 1, "failed": 0}}}
        with mock.patch.object(snapshot.local, "require_local_docker"), \
             mock.patch.object(snapshot.local, "run", side_effect=fake_run) as docker, \
             mock.patch.object(snapshot, "make_network", side_effect=[source_net, target_net]) as network, \
             mock.patch.object(snapshot, "make_container", side_effect=[source_id, target_id]) as container, \
             mock.patch.object(snapshot, "container_url", side_effect=["http://127.0.0.1:1", "http://127.0.0.1:2"]), \
             mock.patch.object(snapshot.local, "http_json", side_effect=fake_http) as http, \
             mock.patch.object(snapshot, "long_request", side_effect=[complete, restored]) as operations, \
             mock.patch.object(snapshot.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="", stderr="")) as cleanup, \
             mock.patch("builtins.print"):
            snapshot.main()
        self.assertEqual(network.call_count, 2)
        self.assertEqual(container.call_args_list[0].args[2], source_net)
        self.assertEqual(container.call_args_list[1].args[2], target_net)
        stop = next(i for i, call in enumerate(docker.call_args_list) if call.args[0][:2] == ["docker", "stop"])
        copy = next(i for i, call in enumerate(docker.call_args_list) if call.args[0][:2] == ["docker", "cp"])
        self.assertLess(stop, copy)
        restore_body = operations.call_args_list[1].kwargs["data"]
        self.assertFalse(restore_body["include_aliases"])
        self.assertFalse(restore_body["include_global_state"])
        self.assertEqual(restore_body["rename_replacement"], snapshot.TARGET_INDEX)
        alias_puts = [call for call in http.call_args_list if call.kwargs.get("method") == "PUT" and "/_alias/" in call.args[0]]
        self.assertEqual(len(alias_puts), 1)
        self.assertIn("/" + snapshot.CONTROL_INDEX + "/_alias/", alias_puts[0].args[0])
        self.assertEqual(cleanup.call_count, 4)


if __name__ == "__main__":
    unittest.main()
