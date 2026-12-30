"""Offline static checks; do not validate Terraform or contact AWS/Kubernetes."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class AlertSafetyBaselineTests(unittest.TestCase):
    def test_budget_examples_and_defaults_match_planning_thresholds(self):
        variables = (ROOT / "terraform/finops/variables.tf").read_text(encoding="utf-8")
        example = (ROOT / "terraform/finops/demo.tfvars.example").read_text(encoding="utf-8")
        block = variables.split('variable "alert_threshold_percentages" {', 1)[1]
        self.assertRegex(block, r"default\s*=\s*\[50,\s*80,\s*100\]")
        self.assertRegex(example, r"alert_threshold_percentages\s*=\s*\[50,\s*80,\s*100\]")
        budget = (ROOT / "terraform/finops/main.tf").read_text(encoding="utf-8")
        self.assertIn('["ACTUAL", "FORECASTED"]', budget)
        self.assertNotRegex(budget, r"(?m)^\s*cost_filter\s*[{=]")
        self.assertIn('sensitive   = true', variables)
        # 50%, 80% and 100% of a $50 monthly target.
        self.assertEqual([50 * pct / 100 for pct in (50, 80, 100)], [25, 40, 50])

    def test_legacy_event_alerts_have_bounded_counters_and_do_not_claim_confirmation(self):
        rules = (ROOT / "kubernetes/monitoring/observability.yaml").read_text(encoding="utf-8")
        self.assertIn("alert: ElastiflixLegacyEventsSkipped", rules)
        self.assertIn("increase(elastiflix_legacy_event_unavailable_total[5m])", rules)
        self.assertIn("alert: ElastiflixLegacyEventPublishError", rules)
        self.assertIn("increase(elastiflix_legacy_event_errors_total[5m])", rules)
        self.assertIn("do not measure confirmations", rules)

    def test_archive_event_alerts_report_rejection_failure_and_stall(self):
        rules = (ROOT / "kubernetes/monitoring/observability.yaml").read_text(encoding="utf-8")
        for alert in ("ElastiflixArchiveEventsRejected", "ElastiflixArchiveDispatchFailure", "ElastiflixArchiveDispatchStalled"):
            self.assertIn("alert: " + alert, rules)
        self.assertIn("increase(elastiflix_archive_event_rejected_total[5m])", rules)
        self.assertIn("increase(elastiflix_archive_dispatch_failures_total[5m])", rules)
        self.assertIn("elastiflix_archive_event_stalled == 1", rules)
        self.assertIn("alert: ElastiflixArchiveBrokerReconnectFailure", rules)
        self.assertIn("alert: ElastiflixArchiveBrokerReconnectStalled", rules)
        self.assertIn("increase(elastiflix_archive_broker_failures_total[5m])", rules)
        self.assertIn("elastiflix_archive_broker_stalled == 1", rules)

    def test_teardown_runbooks_do_not_instruct_bulk_or_unreviewed_volume_deletion(self):
        for name in ("eks-day.md", "phase-7-finops-demo-cost-controls.md"):
            text = (ROOT / "docs/runbooks" / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertNotRegex(text, r"kubectl\s+delete\s+pvc\s+--all\s+-A")
                self.assertNotRegex(text, r"aws\s+ec2\s+delete-volume")
                self.assertRegex(text.lower(), r"approved|approval|authorization")
                self.assertIn("reclaimPolicy: Delete", text)


if __name__ == "__main__":
    unittest.main()
