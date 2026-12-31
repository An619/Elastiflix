output "producer_role_arn" {
  description = "New candidate producer role for a separately reviewed service account."
  value       = aws_iam_role.events["producer"].arn
}

output "replay_role_arn" {
  description = "New candidate replay role for a different, separately reviewed service account."
  value       = aws_iam_role.events["replay"].arn
}
