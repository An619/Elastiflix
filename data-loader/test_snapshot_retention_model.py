"""Synthetic, offline checks; not evidence of live SLM or AWS behavior."""
import unittest
from datetime import datetime, timedelta, timezone
from snapshot_retention_model import classify

NOW = datetime(2026, 1, 31, tzinfo=timezone.utc)


def snap(name, age, state="SUCCESS", verified=True):
    return {"name": name, "completed": NOW - timedelta(days=age),
            "state": state, "restore_verified": verified}


class RetentionModelTests(unittest.TestCase):
    def test_minimum_and_last_good(self):
        result = classify([snap("young", 29), snap("boundary", 30), snap("old", 90)], NOW)
        self.assertEqual(result, {"protected": ["young"], "advisory_only": ["boundary", "old"]})

    def test_last_good_survives_long_shutdown(self):
        self.assertEqual(classify([snap("only", 100)], NOW)["protected"], ["only"])

    def test_latest_good_ties_and_unverified_are_protected(self):
        result = classify([snap("a", 60), snap("b", 60), snap("unknown", 90, verified=False)], NOW)
        self.assertEqual(result["protected"], ["a", "b", "unknown"])
        self.assertEqual(result["advisory_only"], [])

    def test_missing_verified_copy_fails_closed(self):
        with self.assertRaises(ValueError):
            classify([snap("failed", 45, "FAILED", False)], NOW)

    def test_invalid_inventory_fails_closed(self):
        cases = [[], [snap("a", 1), snap("a", 40)], [snap("future", -1)],
                 [snap("bad", 40, "PARTIAL", True)],
                 [{**snap("naive", 40), "completed": NOW.replace(tzinfo=None)}],
                 [{**snap("flag", 40), "restore_verified": 1}]]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                classify(case, NOW)

    def test_now_requires_utc(self):
        with self.assertRaises(ValueError):
            classify([snap("a", 1)], NOW.replace(tzinfo=None))


if __name__ == "__main__":
    unittest.main()
