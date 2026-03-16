terraform {
  required_version = ">= 1.5.0"

  required_providers {
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project = var.project_name
    }
  }
}

locals {
  sender_email      = coalesce(var.sender_email, var.recipient_email)
  config_param_name = "/${var.project_name}/config"
  state_param_name  = "/${var.project_name}/state"
  lambda_zip_path   = "${path.module}/${var.project_name}-lambda.zip"
  email_identities  = toset(distinct([var.recipient_email, local.sender_email]))
}

data "archive_file" "lambda_zip" {
  type        = "zip"
  source_dir  = "${path.module}/lambda"
  output_path = local.lambda_zip_path
}

resource "aws_ssm_parameter" "config" {
  name = local.config_param_name
  type = "SecureString"
  tier = "Standard"
  value = jsonencode({
    login_email    = var.login_email
    login_password = var.login_password
    site_id        = var.site_id
  })
}

resource "aws_ssm_parameter" "state" {
  name = local.state_param_name
  type = "SecureString"
  tier = "Standard"
  value = jsonencode({
    pac_authz        = ""
    refreshed_at     = ""
    event_count      = null
    open_event_count = null
  })

  lifecycle {
    ignore_changes = [value]
  }
}

resource "aws_iam_role" "lambda" {
  name = "${var.project_name}-lambda-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
      Action = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "lambda" {
  name = "${var.project_name}-lambda-policy"
  role = aws_iam_role.lambda.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:*"
      },
      {
        Effect = "Allow"
        Action = [
          "ssm:GetParameter",
          "ssm:PutParameter"
        ]
        Resource = [
          aws_ssm_parameter.config.arn,
          aws_ssm_parameter.state.arn
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "ses:SendEmail",
          "ses:SendRawEmail"
        ]
        Resource = "*"
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${var.project_name}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "checker" {
  function_name    = var.project_name
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.lambda_zip.output_path
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256
  timeout          = var.lambda_timeout_seconds
  memory_size      = var.lambda_memory_size

  environment {
    variables = {
      CONFIG_PARAMETER_NAME       = aws_ssm_parameter.config.name
      STATE_PARAMETER_NAME        = aws_ssm_parameter.state.name
      NOTIFICATION_EMAIL          = var.recipient_email
      SES_SOURCE_EMAIL            = local.sender_email
      TOKEN_REFRESH_AFTER_SECONDS = tostring(var.token_refresh_after_seconds)
      BBS_URL                     = var.bbs_url
      BBS_REFERER                 = var.bbs_referer
      USER_AGENT                  = var.user_agent
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda]
}

resource "aws_iam_role" "scheduler" {
  name = "${var.project_name}-scheduler-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "scheduler.amazonaws.com"
      }
      Action = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "scheduler" {
  name = "${var.project_name}-scheduler-policy"
  role = aws_iam_role.scheduler.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "lambda:InvokeFunction"
      ]
      Resource = [
        aws_lambda_function.checker.arn,
        "${aws_lambda_function.checker.arn}:*"
      ]
    }]
  })
}

resource "aws_scheduler_schedule" "checker" {
  name       = "${var.project_name}-schedule"
  group_name = "default"

  flexible_time_window {
    mode = "OFF"
  }

  schedule_expression          = var.schedule_expression
  schedule_expression_timezone = startswith(var.schedule_expression, "cron(") ? var.schedule_timezone : null

  target {
    arn      = aws_lambda_function.checker.arn
    role_arn = aws_iam_role.scheduler.arn
    input = jsonencode({
      source = "eventbridge-scheduler"
    })
  }
}

resource "aws_ses_email_identity" "emails" {
  for_each = local.email_identities
  email    = each.value
}
