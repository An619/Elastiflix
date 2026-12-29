"""Pure offline tests; no Elasticsearch, AWS or production data."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("recovery_candidate", Path(__file__).with_name("recovery_candidate.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
compare_candidate = module.compare_candidate
complete_search_hits = module.complete_search_hits


class CandidateValidationTests(unittest.TestCase):
    def setUp(self):
        self.expected = {"1": {"id": "1", "title": "Synthetic One"},
                         "2": {"id": "2", "title": "Synthetic Two"}}
        self.hits = [{"_index": "candidate", "_id": doc_id, "_source": doc}
                     for doc_id, doc in self.expected.items()]

    def test_equal_documents_pass_in_any_order(self):
        result = compare_candidate(self.expected, reversed(self.hits), "candidate")
        self.assertTrue(result["verified"])
        self.assertEqual(result["seen"], 2)
        self.assertNotIn("Synthetic", str(result))

    def test_missing_or_unexpected_documents_fail(self):
        result = compare_candidate(self.expected, self.hits[:1], "candidate")
        self.assertEqual(result["missing"], 1)
        self.assertFalse(result["verified"])
        extra = {"_index": "candidate", "_id": "3", "_source": {"id": "3"}}
        result = compare_candidate(self.expected, self.hits + [extra], "candidate")
        self.assertEqual(result["unexpected"], 1)
        self.assertFalse(result["verified"])

    def test_changed_document_fails_even_when_count_and_ids_match(self):
        changed = [self.hits[0], {**self.hits[1], "_source": {"id": "2", "title": "corrupted"}}]
        result = compare_candidate(self.expected, changed, "candidate")
        self.assertEqual(result["changed"], 1)
        self.assertFalse(result["verified"])

    def test_duplicates_invalid_source_and_wrong_index_fail(self):
        for hit, key in ((self.hits[0], "duplicate"),
                         ({"_index": "candidate", "_id": "3"}, "invalid"),
                         ({**self.hits[0], "_index": "other"}, "invalid")):
            with self.subTest(key=key, hit=hit):
                result = compare_candidate(self.expected, self.hits + [hit], "candidate")
                self.assertEqual(result[key], 1)
                self.assertFalse(result["verified"])

    def test_invalid_expected_or_invalid_json_is_rejected(self):
        for expected, index in (({}, "candidate"), ({1: {}}, "candidate"), ({"1": None}, "candidate"),
                                ({"1": {}}, ""), ({"1": {"value": float("nan")}}, "candidate")):
            with self.subTest(expected=expected, index=index), self.assertRaises((ValueError, TypeError)):
                compare_candidate(expected, [], index)

    def test_only_complete_search_results_are_accepted(self):
        response = {"timed_out": False, "_shards": {"total": 1, "successful": 1, "failed": 0},
                    "hits": {"total": {"value": 2, "relation": "eq"}, "hits": self.hits}}
        self.assertEqual(complete_search_hits(response), self.hits)
        for changed in (
            {**response, "timed_out": True},
            {**response, "terminated_early": True},
            {**response, "_shards": {"total": 1, "successful": 0, "failed": 1}},
            {**response, "hits": {"total": {"value": 3, "relation": "eq"}, "hits": self.hits}},
            {**response, "hits": {"total": {"value": 2, "relation": "gte"}, "hits": self.hits}},
        ):
            with self.subTest(response=changed), self.assertRaises(ValueError):
                complete_search_hits(changed)

    def test_stream_failure_propagates_instead_of_passing(self):
        def interrupted():
            yield self.hits[0]
            raise RuntimeError("interrupted")
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            compare_candidate(self.expected, interrupted(), "candidate")


if __name__ == "__main__":
    unittest.main()
