"""Offline synthetic tests; no Elasticsearch, scheduler or teardown integration."""
import unittest
from datetime import datetime, timedelta, timezone
from snapshot_schedule_model import evaluate

NOW = datetime(2026, 1, 31, 12, tzinfo=timezone.utc)


def sample():
    return {"now": NOW, "environment": "staging", "cluster_state": "running",
            "elasticsearch_available": True,
            "catalog_verification": {"environment": "staging", "catalog_id": "catalog-a",
                                     "verified_at": NOW - timedelta(hours=2)},
            "teardown_requested_at": NOW - timedelta(hours=1),
            "last_snapshot": {"environment": "staging", "catalog_id": "catalog-a",
                              "started_at": NOW - timedelta(minutes=30),
                              "completed_at": NOW - timedelta(minutes=20),
                              "state": "SUCCESS", "complete_shards": True}}


class ScheduleModelTests(unittest.TestCase):
    def test_good_post_verification_snapshot_is_only_eligible_for_further_checks(self):
        self.assertEqual(evaluate(**sample()), {"daily": "not_due", "teardown": "eligible_for_further_checks"})

    def test_first_snapshot_is_due_and_teardown_blocked(self):
        args = sample(); args["last_snapshot"] = None
        self.assertEqual(evaluate(**args), {"daily": "due", "teardown": "blocked"})

    def test_daily_boundary(self):
        args = sample()
        args["last_snapshot"]["started_at"] = NOW - timedelta(hours=25)
        args["last_snapshot"]["completed_at"] = NOW - timedelta(hours=24)
        self.assertEqual(evaluate(**args), {"daily": "due", "teardown": "blocked"})
        args["last_snapshot"]["completed_at"] += timedelta(microseconds=1)
        self.assertEqual(evaluate(**args)["daily"], "not_due")
        self.assertEqual(evaluate(**args)["teardown"], "blocked")

    def test_failed_partial_and_incomplete_shards_block_and_are_due(self):
        for state, complete in (("FAILED", False), ("PARTIAL", False), ("SUCCESS", False)):
            args = sample(); args["last_snapshot"].update(state=state, complete_shards=complete)
            with self.subTest(state=state, complete=complete):
                self.assertEqual(evaluate(**args), {"daily": "due", "teardown": "blocked"})

    def test_catalog_and_teardown_evidence_are_required_and_ordered(self):
        for change in ("no_verification", "wrong_catalog", "snapshot_before_verification", "no_request", "snapshot_before_request"):
            args = sample()
            if change == "no_verification": args["catalog_verification"] = None
            if change == "wrong_catalog": args["last_snapshot"]["catalog_id"] = "different"
            if change == "snapshot_before_verification": args["catalog_verification"]["verified_at"] = NOW - timedelta(minutes=25)
            if change == "no_request": args["teardown_requested_at"] = None
            if change == "snapshot_before_request": args["teardown_requested_at"] = NOW - timedelta(minutes=25)
            with self.subTest(change=change):
                self.assertEqual(evaluate(**args)["teardown"], "blocked")

    def test_unavailable_blocks_and_absent_cluster_does_not_schedule(self):
        args = sample(); args["elasticsearch_available"] = False
        self.assertEqual(evaluate(**args), {"daily": "unknown", "teardown": "blocked"})
        args["cluster_state"] = "absent"
        self.assertEqual(evaluate(**args), {"daily": "cluster_absent", "teardown": "not_applicable"})
        args["cluster_state"] = "running"
        self.assertEqual(evaluate(**args)["daily"], "unknown")

    def test_bad_environment_time_or_evidence_rejected(self):
        mutations = [lambda a: a.update(environment="prod"),
                     lambda a: a.update(cluster_state="unknown"),
                     lambda a: a.update(elasticsearch_available=None),
                     lambda a: a.update(now=NOW.replace(tzinfo=None)),
                     lambda a: a.update(teardown_requested_at=NOW + timedelta(seconds=1)),
                     lambda a: a["catalog_verification"].update(environment="production"),
                     lambda a: a["last_snapshot"].update(complete_shards=1),
                     lambda a: a["last_snapshot"].update(completed_at=NOW + timedelta(seconds=1)),
                     lambda a: a["last_snapshot"].update(started_at=NOW),
                     lambda a: a["last_snapshot"].update(state="FAILED"),
                     lambda a: a["last_snapshot"].update(environment="production")]
        for mutate in mutations:
            args = sample(); mutate(args)
            with self.subTest(args=args), self.assertRaises(ValueError): evaluate(**args)


if __name__ == "__main__":
    unittest.main()
