output "bucket_name" {
  description = "Bucket identifier; not proof of retention or access."
  value       = aws_s3_bucket.events.id
}

output "bucket_arn" {
  description = "Bucket ARN for separate least-privilege identity policies."
  value       = aws_s3_bucket.events.arn
}
