"""Offline checks for the opt-in Docker catalog rebuild test; no Docker is used."""
import gzip
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import sys

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("recovery_candidate", HERE / "recovery_candidate.py")
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)
spec = importlib.util.spec_from_file_location("catalog_test", HERE / "integration-catalog-docker.py")
catalog = importlib.util.module_from_spec(spec)
with mock.patch.dict(sys.modules, {"recovery_candidate": recovery}):
    spec.loader.exec_module(catalog)


class CatalogHarnessTests(unittest.TestCase):
    def test_requires_new_enough_docker(self):
        for version in ("28.0.0", "29.1.3", "28.0.0+build"):
            catalog.check_docker_version(version)
        for version in ("27.9.9", "28.0.0-rc1", "invalid", "", "28.0"):
            with self.subTest(version=version), self.assertRaises(RuntimeError):
                catalog.check_docker_version(version)

    def test_requires_correct_data_digest_and_distinct_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "seed.gz"
            dest = Path(tmp) / "output.ndjson"
            with gzip.open(source, "wt", encoding="utf-8") as file:
                json.dump([{"id": 1, "title": "A", "vote_average": 7.5},
                           {"id": "2", "title": "B", "vote_average": 2.0}], file)
            sha = hashlib.sha256(source.read_bytes()).hexdigest()
            with mock.patch.object(catalog, "EXPECTED_SHA256", sha):
                movies, expected, digest = catalog.prepare_dataset(source, dest)
            self.assertEqual(digest, sha)
            self.assertEqual(len(movies), 2)
            self.assertEqual(expected["1"], {"id": "1", "title": "A", "vote_average": 7.5, "user_score": 7.5})
            self.assertEqual(len(dest.read_text(encoding="utf-8").splitlines()), 2)
            with mock.patch.object(catalog, "EXPECTED_SHA256", "different"), self.assertRaisesRegex(RuntimeError, "hash"):
                catalog.prepare_dataset(source, dest)
            with gzip.open(source, "wt", encoding="utf-8") as file:
                json.dump([{"id": 1, "title": "A", "vote_average": 1},
                           {"id": "1", "title": "B", "vote_average": 2}], file)
            with mock.patch.object(catalog, "EXPECTED_SHA256", hashlib.sha256(source.read_bytes()).hexdigest()), \
                 self.assertRaisesRegex(RuntimeError, "duplicate"):
                catalog.prepare_dataset(source, dest)

    def test_matching_project_mapping_and_changed_field(self):
        template = {"template": {"mappings": {"properties": {"id": {"type": "keyword"},
                        "title": {"type": "text"}}}}}
        mapping = {"elastiflix-movies": {"mappings": {"properties": {"id": {"type": "keyword"},
                        "title": {"type": "text"}, "other": {"type": "keyword"}}}}}
        catalog.verify_mapping(mapping, template)
        mapping["elastiflix-movies"]["mappings"]["properties"]["id"]["type"] = "text"
        with self.assertRaisesRegex(RuntimeError, "mappings"):
            catalog.verify_mapping(mapping, template)

    def test_catalog_validates_ids_and_selected_fields(self):
        expected = {"1": {"id": "1", "title": "A", "vote_average": 7.5, "user_score": 7.5}}
        hit = {"_index": "elastiflix-movies", "_id": "1", "_source": expected["1"]}
        response = {"timed_out": False, "_shards": {"total": 1, "successful": 1, "failed": 0},
                    "hits": {"total": {"value": 1, "relation": "eq"}, "hits": [hit]}}
        self.assertTrue(catalog.verify_catalog(response, expected)["verified"])
        catalog.verify_search(response, 1)
        with self.assertRaisesRegex(RuntimeError, "representative"):
            catalog.verify_search(response, 2)
        bad = {**response, "timed_out": True}
        with self.assertRaises(ValueError):
            catalog.verify_catalog(bad, expected)
        bad_expected = {"1": {**expected["1"], "title": "Wrong"}}
        with self.assertRaisesRegex(RuntimeError, "differ"):
            catalog.verify_catalog(response, bad_expected)

    def test_refuses_invalid_resource_ids(self):
        self.assertEqual(catalog.valid_id("a" * 64), "a" * 64)
        for value in ("", "a" * 63, "z" * 64):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                catalog.valid_id(value)

    def test_detects_stopped_logstash(self):
        with mock.patch.object(catalog, "status", return_value={"Running": False, "Status": "exited", "ExitCode": 1}):
            with self.assertRaisesRegex(RuntimeError, "Logstash stopped"):
                catalog.wait_for_catalog("http://127.0.0.1:1234", "fake-id", 1, timeout=1)


if __name__ == "__main__":
    unittest.main()
