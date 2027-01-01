"""Offline structural screening; fixtures are synthetic, not Terraform evidence."""
import copy
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("review_staging_plan", Path(__file__).resolve().parents[1] / "scripts/review-staging-plan.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def plan():
    return {"format_version": "1.2", "errored": False, "complete": True, "applyable": True,
            "resource_changes": [{"address": "aws_vpc.staging", "mode": "managed", "change": {"actions": ["create"]}},
                                 {"address": "data.aws_region.current", "mode": "data", "change": {"actions": ["read"]}}]}


class ReviewPlanTests(unittest.TestCase):
    def test_reviewed_create_and_data_read(self):
        self.assertEqual(mod.review(plan(), {"aws_vpc.staging"}), [])

    def test_all_non_create_actions_rejected(self):
        for actions in (["delete"], ["update"], ["delete", "create"], ["create", "delete"], ["no-op"], [], ["forget"]):
            with self.subTest(actions=actions):
                p = plan(); p["resource_changes"][0]["change"]["actions"] = actions
                self.assertTrue(mod.review(p, {"aws_vpc.staging"}))

    def test_unknown_unexpected_and_missing_creates(self):
        self.assertTrue(mod.review(plan(), {"aws_vpc.other"}))
        p = plan(); p["resource_changes"].append(copy.deepcopy(p["resource_changes"][0]))
        self.assertTrue(mod.review(p, {"aws_vpc.staging"}))
        p = plan(); p["resource_changes"][0]["mode"] = "surprise"
        self.assertTrue(mod.review(p, {"aws_vpc.staging"}))

    def test_failed_incomplete_drift_and_import(self):
        for key, value in [("errored", True), ("complete", False), ("applyable", False),
                           ("resource_drift", [{}]), ("deferred_changes", [{}]), ("format_version", "2.0")]:
            with self.subTest(key=key):
                p = plan(); p[key] = value
                self.assertTrue(mod.review(p, {"aws_vpc.staging"}))
        for key, value in [("previous_address", "old"), ("change", {"actions": ["create"], "importing": {"id": "x"}})]:
            p = plan(); p["resource_changes"][0][key] = value
            self.assertTrue(mod.review(p, {"aws_vpc.staging"}))

    def test_unrecognized_or_missing_fields_fail_closed(self):
        self.assertTrue(mod.review({}, {"x"}))
        p = plan(); del p["complete"]
        self.assertTrue(mod.review(p, {"aws_vpc.staging"}))
        p = plan(); p["resource_changes"][1]["change"]["actions"] = ["delete"]
        self.assertTrue(mod.review(p, {"aws_vpc.staging"}))


if __name__ == "__main__":
    unittest.main()
