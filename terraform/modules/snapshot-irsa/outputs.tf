output "role_arn" {
  description = "Candidate role ARN for the exact reviewed Kubernetes service account."
  value       = aws_iam_role.snapshot.arn
}
