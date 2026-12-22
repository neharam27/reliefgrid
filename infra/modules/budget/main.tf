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
  description = "Name of the budget."
  type        = string
  default     = "reliefgrid-monthly"
}

variable "monthly_limit_usd" {
  description = "Monthly cost limit in US dollars."
  type        = number
  default     = 25
}

variable "alert_email" {
  description = "Where alerts go. Set it in an untracked terraform.tfvars, never in git."
  type        = string
}

variable "thresholds_percent" {
  description = "Actual spend, as a percentage of the limit, at which an email is sent."
  type        = list(number)
  default     = [50, 80, 100]
}

resource "aws_budgets_budget" "monthly" {
  name         = var.name
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  # By default a budget subtracts credits, so spend that a free-plan credit covers would read as 0
  # and no alert would ever be sent. Count what is used, before credits and refunds.
  cost_types {
    include_credit = false
    include_refund = false
  }

  dynamic "notification" {
    for_each = var.thresholds_percent
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.alert_email]
    }
  }

  # Warns before the money is spent: the month is on course to pass the limit.
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }
}

output "budget_name" {
  value = aws_budgets_budget.monthly.name
}
