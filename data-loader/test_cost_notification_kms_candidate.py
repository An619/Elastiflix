"""Static candidate checks; real Terraform validation and AWS KMS tests required."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'terraform/modules/cost-inventory'

class CostNotificationKMSTests(unittest.TestCase):
    def test_key_permission_is_optional_topic_and_service_scoped(self):
        source = (ROOT / 'main.tf').read_text(encoding='utf-8')
        self.assertIn('for_each = var.notification_kms_key_arn == "" ? [] : [1]', source)
        self.assertIn('actions   = ["kms:Decrypt", "kms:GenerateDataKey*"]', source)
        self.assertIn('resources = [var.notification_kms_key_arn]', source)
        self.assertIn('kms:EncryptionContext:aws:sns:topicArn', source)
        self.assertIn('kms:ViaService', source)
        self.assertIn('sns.us-east-2.amazonaws.com', source)
        self.assertIn('${var.expected_account_id}:key/', source)

    def test_key_input_defaults_empty_and_restricts_region(self):
        source = (ROOT / 'variables.tf').read_text(encoding='utf-8')
        block = source.split('variable "notification_kms_key_arn" {', 1)[1]
        self.assertIn('default     = ""', block)
        pattern = re.compile(r'^arn:aws:kms:us-east-2:[0-9]{12}:key/[A-Za-z0-9-]{1,128}$')
        self.assertIsNotNone(pattern.fullmatch('arn:aws:kms:us-east-2:123456789012:key/1234-abcd'))
        for bad in ('arn:aws:kms:us-west-2:123456789012:key/1234',
                    'arn:aws:kms:us-east-2:123456789012:alias/test', '*'):
            self.assertIsNone(pattern.fullmatch(bad))

if __name__ == '__main__': unittest.main()
