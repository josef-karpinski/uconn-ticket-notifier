variable "project_name" {
  type        = string
  description = "Base name for AWS resources."
  default     = "student-ticket-notifier"
}

variable "aws_region" {
  type        = string
  description = "AWS region to deploy into."
  default     = "us-east-1"
}

variable "login_email" {
  type        = string
  description = "UConn ticket login email."
}

variable "login_password" {
  type        = string
  description = "UConn ticket login password."
  sensitive   = true
}

variable "recipient_email" {
  type        = string
  description = "Notification email address."
}

variable "sender_email" {
  type        = string
  description = "SES source email. Defaults to recipient_email when null."
  default     = null
  nullable    = true
}

variable "site_id" {
  type        = string
  description = "Site identifier used by the signin API."
  default     = "ev_uconn"
}

variable "schedule_expression" {
  type        = string
  description = "EventBridge Scheduler expression."
  default     = "rate(5 minutes)"
}

variable "schedule_timezone" {
  type        = string
  description = "Scheduler timezone."
  default     = "America/New_York"
}

variable "token_refresh_after_seconds" {
  type        = number
  description = "How old the cached pac-authz token can be before the Lambda logs in again."
  default     = 3600
}

variable "lambda_timeout_seconds" {
  type        = number
  description = "Lambda timeout in seconds."
  default     = 30
}

variable "lambda_memory_size" {
  type        = number
  description = "Lambda memory size in MB."
  default     = 256
}

variable "log_retention_days" {
  type        = number
  description = "CloudWatch log retention."
  default     = 14
}

variable "bbs_url" {
  type        = string
  description = "Student basketball events page."
  default     = "https://uconnhuskies.evenue.net/students/events/BBS"
}

variable "bbs_referer" {
  type        = string
  description = "Referer used when fetching the BBS page."
  default     = "https://uconnhuskies.evenue.net/signin?uf=ST&continue=%2Fstudents%2Fevents%2FBBS"
}

variable "user_agent" {
  type        = string
  description = "User-Agent used by the Lambda HTTP requests."
  default     = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36"
}
