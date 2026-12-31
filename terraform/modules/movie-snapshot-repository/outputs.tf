output "bucket_name" {
  description = "New snapshot bucket name, not proof of a successful backup."
  value       = aws_s3_bucket.snapshots.id
}

output "repository_prefix" {
  description = "Fixed ES snapshot repository prefix for the chosen environment."
  value       = local.repository_prefix
}

output "writer_policy_arn" {
  description = "Policy for a separately reviewed single-writer workload role."
  value       = aws_iam_policy.writer.arn
}

output "reader_policy_arn" {
  description = "Candidate policy for a separately reviewed read-only restore role."
  value       = aws_iam_policy.reader.arn
}
