terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "name" {
  description = "Prefix for the two queue names."
  type        = string
}

variable "visibility_timeout_seconds" {
  description = "Longer than the slowest analysis, or the message is handed to a second worker."
  type        = number
  default     = 60
}

variable "max_receive_count" {
  type    = number
  default = 5
}

locals {
  main_name = "${var.name}-intake"
  dlq_name  = "${var.name}-intake-dlq"
}

resource "aws_sqs_queue" "dlq" {
  name                      = local.dlq_name
  message_retention_seconds = 1209600 # 14 days, the most SQS allows, to leave time to look
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "main" {
  name                       = local.main_name
  visibility_timeout_seconds = var.visibility_timeout_seconds
  message_retention_seconds  = 345600 # 4 days
  receive_wait_time_seconds  = 20
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
}

resource "aws_sqs_queue_redrive_allow_policy" "dlq" {
  queue_url = aws_sqs_queue.dlq.id
  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.main.arn]
  })
}

output "queue_name" {
  value = aws_sqs_queue.main.name
}

output "queue_arn" {
  value = aws_sqs_queue.main.arn
}

output "dlq_name" {
  value = aws_sqs_queue.dlq.name
}

output "dlq_arn" {
  value = aws_sqs_queue.dlq.arn
}
