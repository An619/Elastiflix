output "role_arn" {
  description = "Role for the reviewed kube-system/cluster-autoscaler service account."
  value       = aws_iam_role.autoscaler.arn
}
