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


class FullCatalogParityTests(unittest.TestCase):
    def setUp(self):
        self.movies = [{"id":1,"title":"Synthetic","vote_average":7.5,"release_date":"2024-02-29",
                        "overview":"original","genres":["Drama"],"nested":{"value":3}},
                       {"id":2,"title":"Second","vote_average":0.0,"release_date":"2020-01-01"}]
        self.expected=catalog.expected_full_catalog(self.movies)

    def fetch(self, ids):
        return {"docs":[{"_index":catalog.INDEX,"_id":key,"found":True,"_source":self.expected[key]} for key in ids]}

    def test_all_fields_compared_in_bounded_chunks(self):
        calls=[]
        def fetch(ids):
            calls.append(ids)
            return self.fetch(ids)
        catalog.verify_full_catalog(fetch,self.expected,batch_size=1)
        self.assertEqual(len(calls),2)
        self.assertEqual(self.expected["1"]["@timestamp"],"2024-02-29T00:00:00.000Z")
        self.assertEqual(self.expected["1"]["id"],"1")
        self.assertEqual(self.expected["1"]["user_score"],7.5)
        self.assertEqual(self.movies[0]["id"],1)

    def test_corruption_missing_unexpected_and_wrong_index_fail(self):
        for mode in ("corrupt","missing","extra","index","incomplete"):
            def fetch(ids):
                response=self.fetch(ids)
                if mode=="corrupt":response["docs"][0]["_source"]={**response["docs"][0]["_source"],"overview":"changed"}
                if mode=="missing":response["docs"][0]["found"]=False
                if mode=="extra":response["docs"][0]["_source"]={**response["docs"][0]["_source"],"extra":1}
                if mode=="index":response["docs"][0]["_index"]="other"
                if mode=="incomplete":response["docs"].pop()
                return response
            with self.subTest(mode=mode),self.assertRaises(RuntimeError):
                catalog.verify_full_catalog(fetch,self.expected)

    def test_unknown_transformations_and_bad_dates_fail_closed(self):
        for change in ({"host":"unexpected"},{"release_date":"2023-02-29"},
                       {"vote_average":float("nan")},{"user_score":1}):
            with self.subTest(change=change),self.assertRaises(RuntimeError):
                catalog.expected_full_catalog([{**self.movies[0],**change}])
        with self.assertRaises(RuntimeError):
            catalog.expected_full_catalog([self.movies[0],self.movies[0]])

    def test_reviewed_seed_supports_full_expected_transform(self):
        self.assertEqual(catalog.sha256_file(catalog.DATASET),catalog.EXPECTED_SHA256)
        with gzip.open(catalog.DATASET,"rt",encoding="utf-8") as stream:
            movies=json.load(stream)
        self.assertEqual(len(catalog.expected_full_catalog(movies)),6959)


if __name__ == "__main__":
    unittest.main()
