"""Static checks only; not a Terraform plan or AWS/S3 restore test."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent
MODULE = ROOT / "terraform/modules/movie-snapshot-repository"

class MovieSnapshotCandidateTests(unittest.TestCase):
    def test_unwired_dedicated_sse_s3_bucket_without_object_lifecycle(self):
        main=(MODULE/"main.tf").read_text(encoding="utf-8")
        root=(ROOT/"terraform/main.tf").read_text(encoding="utf-8")
        self.assertNotIn("modules/movie-snapshot-repository",root)
        for field in ('prevent_destroy = true','data.aws_region.current.name == "us-east-2"',
                      'block_public_acls       = true','block_public_policy     = true',
                      'sse_algorithm = "AES256"','variable = "aws:SecureTransport"'):
            self.assertIn(field,main)
        self.assertNotIn('resource "aws_s3_bucket_lifecycle_configuration"',main)
        self.assertIn('repository_prefix = "elastiflix/${var.environment}"',main)

    def test_reader_does_not_receive_write_permissions(self):
        main=(MODULE/"main.tf").read_text(encoding="utf-8")
        writer=main.split('data "aws_iam_policy_document" "writer" {',1)[1].split('data "aws_iam_policy_document" "reader" {',1)[0]
        reader=main.split('data "aws_iam_policy_document" "reader" {',1)[1].split('resource "aws_iam_policy" "writer" {',1)[0]
        self.assertIn('"s3:DeleteObject"',writer)
        self.assertIn('${local.repository_prefix}/*',writer)
        self.assertIn('"s3:GetObject"',reader)
        self.assertIn('${local.repository_prefix}/*',reader)
        for action in ('"s3:PutObject"','"s3:DeleteObject"','"s3:AbortMultipartUpload"'):
            self.assertNotIn(action,reader)

if __name__ == "__main__": unittest.main()
