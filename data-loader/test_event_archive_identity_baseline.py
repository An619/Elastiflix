"""Static checks of an unwired IAM candidate; no AWS or Terraform validation."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent
MODULE = ROOT / "terraform/modules/event-archive-identity"

class EventArchiveIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main=(MODULE/"main.tf").read_text(encoding="utf-8")

    def test_unwired_exact_trust_and_guards(self):
        self.assertNotIn("modules/event-archive-identity",(ROOT/"terraform/main.tf").read_text(encoding="utf-8"))
        for text in ('"sts:AssumeRoleWithWebIdentity"','${local.issuer_hostpath}:aud','["sts.amazonaws.com"]',
                     '${local.issuer_hostpath}:sub','system:serviceaccount:${var.namespace}:${each.value}',
                     'data.aws_region.current.name == "us-east-2"','data.aws_caller_identity.current.account_id == var.expected_account_id',
                     'var.producer_service_account != var.replay_service_account'):
            self.assertIn(text,self.main)
        self.assertNotIn('resource "aws_s3_bucket"',self.main)
        self.assertNotIn('resource "aws_kms_key"',self.main)

    def test_candidate_policy_scopes_and_no_delete(self):
        producer=self.main.split('data "aws_iam_policy_document" "producer" {',1)[1].split('data "aws_iam_policy_document" "replay" {',1)[0]
        replay=self.main.split('data "aws_iam_policy_document" "replay" {',1)[1].split('resource "aws_iam_role_policy" "producer" {',1)[0]
        self.assertIn('${local.archive_arn}/search-events/v1/*',producer)
        self.assertNotIn('search-event-replay/v1/',producer)
        self.assertIn('${local.archive_arn}/search-events/v1/*',replay)
        self.assertIn('${local.marker_arn}/search-event-replay/v1/*',replay)
        self.assertIn('distinct([local.archive_arn, local.marker_arn])',replay)
        for section in (producer,replay):
            self.assertIn('"kms:ViaService"',section)
            self.assertIn('"s3.us-east-2.amazonaws.com"',section)
            self.assertNotIn('"s3:DeleteObject"',section)
            self.assertNotIn('"s3:*"',section)

if __name__=="__main__":unittest.main()
