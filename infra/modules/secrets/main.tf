terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

variable "name" {
  type = string
}

variable "recovery_window_days" {
  description = "0 deletes at once, so a destroyed and re-created environment can reuse the names. Keep 7 or more where it matters."
  type        = number
  default     = 0
}

# Everything that is generated is generated here, once. The values sit in the Terraform state
# (which is why the state bucket is private and encrypted) and in Secrets Manager, and nowhere else.
resource "random_password" "db" {
  length  = 32
  special = false # lands in a URL, so no characters that would need escaping
}

resource "random_password" "redis" {
  length  = 32
  special = false
}

resource "random_password" "jwt" {
  length  = 64
  special = false
}

resource "random_password" "webhook" {
  length  = 64
  special = false
}

resource "random_password" "demo" {
  length  = 20
  special = false
}

locals {
  generated = {
    jwt-secret     = random_password.jwt.result
    webhook-secret = random_password.webhook.result
    demo-password  = random_password.demo.result
  }
}

resource "aws_secretsmanager_secret" "generated" {
  #checkov:skip=CKV2_AWS_57: Terraform generates the value and rotation is done by replacing it (docs/runbook.md); automatic rotation needs a Lambda per secret.
  #checkov:skip=CKV_AWS_149: Encrypted with the AWS-managed key. A customer key costs 1 USD a month per key and gives nothing here that IAM does not (ADR-028).
  for_each                = local.generated
  name                    = "${var.name}/${each.key}"
  recovery_window_in_days = var.recovery_window_days
}

resource "aws_secretsmanager_secret_version" "generated" {
  for_each      = local.generated
  secret_id     = aws_secretsmanager_secret.generated[each.key].id
  secret_string = each.value
}

# A placeholder: put the real key in with `aws secretsmanager put-secret-value` (docs/runbook.md)
# if you turn on a paid model. ignore_changes keeps Terraform from putting the placeholder back.
resource "aws_secretsmanager_secret" "llm_api_key" {
  #checkov:skip=CKV2_AWS_57: Terraform generates the value and rotation is done by replacing it (docs/runbook.md); automatic rotation needs a Lambda per secret.
  #checkov:skip=CKV_AWS_149: Encrypted with the AWS-managed key. A customer key costs 1 USD a month per key and gives nothing here that IAM does not (ADR-028).
  name                    = "${var.name}/llm-api-key"
  recovery_window_in_days = var.recovery_window_days
}

resource "aws_secretsmanager_secret_version" "llm_api_key" {
  secret_id     = aws_secretsmanager_secret.llm_api_key.id
  secret_string = "not-set"

  lifecycle {
    ignore_changes = [secret_string]
  }
}

output "db_password" {
  value     = random_password.db.result
  sensitive = true
}

output "redis_auth_token" {
  value     = random_password.redis.result
  sensitive = true
}

output "jwt_secret_arn" {
  value = aws_secretsmanager_secret.generated["jwt-secret"].arn
}

output "webhook_secret_arn" {
  value = aws_secretsmanager_secret.generated["webhook-secret"].arn
}

output "demo_password_arn" {
  value = aws_secretsmanager_secret.generated["demo-password"].arn
}

output "llm_api_key_arn" {
  value = aws_secretsmanager_secret.llm_api_key.arn
}

output "recovery_window_days" {
  value = var.recovery_window_days
}
