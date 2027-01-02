# Unwired candidate: no resources exist until a separately reviewed caller
# applies this module. The schedule is disabled unless explicitly enabled.
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

data "aws_iam_policy_document" "assume_lambda" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "inventory" {
  name               = "${var.name_prefix}-cost-inventory"
  assume_role_policy = data.aws_iam_policy_document.assume_lambda.json
}

resource "aws_cloudwatch_log_group" "inventory" {
  name              = "/aws/lambda/${var.name_prefix}-cost-inventory"
  retention_in_days = 14
}

data "aws_iam_policy_document" "inventory" {
  # AWS Describe/List APIs generally require wildcard resources. This role has
  # no create/update/delete/stop permissions and cannot read secret values.
  statement {
    actions   = ["eks:ListClusters", "ec2:DescribeNatGateways", "ec2:DescribeVolumes", "ec2:DescribeInstances", "ec2:DescribeAddresses", "elasticloadbalancing:DescribeLoadBalancers"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = ["us-east-2"]
    }
  }
  dynamic "statement" {
    for_each = var.enable_optimizer ? [1] : []
    content {
      actions   = ["compute-optimizer:GetEnrollmentStatus", "compute-optimizer:GetEC2InstanceRecommendations", "compute-optimizer:GetEBSVolumeRecommendations"]
      resources = ["*"]
      condition {
        test     = "StringEquals"
        variable = "aws:RequestedRegion"
        values   = ["us-east-2"]
      }
    }
  }
  # Optional identity-side permission for the reviewed SNS topic's KMS key.
  # This does not configure the key policy or grant CloudWatch alarm access.
  dynamic "statement" {
    for_each = var.notification_kms_key_arn == "" ? [] : [1]
    content {
      actions   = ["kms:Decrypt", "kms:GenerateDataKey*"]
      resources = [var.notification_kms_key_arn]
      condition {
        test     = "StringEquals"
        variable = "kms:ViaService"
        values   = ["sns.us-east-2.amazonaws.com"]
      }
      condition {
        test     = "StringEquals"
        variable = "kms:EncryptionContext:aws:sns:topicArn"
        values   = [var.notification_topic_arn]
      }
    }
  }
  statement {
    actions   = ["sns:Publish"]
    resources = [var.notification_topic_arn]
  }
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.inventory.arn}:*"]
  }
}

resource "aws_iam_role_policy" "inventory" {
  name   = "cost-inventory"
  role   = aws_iam_role.inventory.id
  policy = data.aws_iam_policy_document.inventory.json
}

resource "aws_lambda_function" "inventory" {
  function_name                  = "${var.name_prefix}-cost-inventory"
  role                           = aws_iam_role.inventory.arn
  runtime                        = "python3.12"
  handler                        = "handler.lambda_handler"
  filename                       = var.package_path
  source_code_hash               = filebase64sha256(var.package_path)
  timeout                        = 60
  memory_size                    = 128
  reserved_concurrent_executions = 1
  environment {
    variables = {
      EXPECTED_ACCOUNT_ID    = var.expected_account_id
      NOTIFICATION_TOPIC_ARN = var.notification_topic_arn
      OPTIMIZER_ENABLED      = tostring(var.enable_optimizer)
      OPTIMIZER_PROJECT_TAG  = var.optimizer_project_tag
    }
  }
  depends_on = [aws_cloudwatch_log_group.inventory, aws_iam_role_policy.inventory]
  lifecycle {
    precondition {
      condition     = data.aws_region.current.name == "us-east-2" && data.aws_caller_identity.current.account_id == var.expected_account_id
      error_message = "Cost inventory may only be planned for the expected Ohio account."
    }
    precondition {
      condition     = !var.enable_optimizer || var.optimizer_project_tag != ""
      error_message = "Compute Optimizer requires a reviewed, exact Project tag value."
    }
    precondition {
      condition     = var.notification_kms_key_arn == "" || startswith(var.notification_kms_key_arn, "arn:aws:kms:us-east-2:${var.expected_account_id}:key/")
      error_message = "The SNS KMS key must be a key ARN in the expected Ohio account."
    }
    precondition {
      condition     = startswith(var.notification_topic_arn, "arn:aws:sns:us-east-2:${var.expected_account_id}:")
      error_message = "Notification topic must be in the expected Ohio account."
    }
  }
}

resource "aws_cloudwatch_event_rule" "daily" {
  name                = "${var.name_prefix}-cost-inventory-daily"
  description         = "Read-only Ohio resource count review; never deletes resources"
  schedule_expression = "rate(1 day)"
  state               = var.enable_schedule ? "ENABLED" : "DISABLED"
}

resource "aws_cloudwatch_event_target" "inventory" {
  rule = aws_cloudwatch_event_rule.daily.name
  arn  = aws_lambda_function.inventory.arn
}

resource "aws_lambda_permission" "events" {
  statement_id  = "AllowReviewedSchedule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.inventory.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.daily.arn
}

# Function failures are visible, but notifications and scheduler delivery are
# separate failure paths and must be tested; this alarm does not cap spending.
resource "aws_cloudwatch_metric_alarm" "errors" {
  alarm_name          = "${var.name_prefix}-cost-inventory-errors"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  metric_name         = "Errors"
  namespace           = "AWS/Lambda"
  period              = 300
  statistic           = "Sum"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  dimensions          = { FunctionName = aws_lambda_function.inventory.function_name }
  alarm_actions       = [var.notification_topic_arn]
}
