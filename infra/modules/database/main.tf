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
  type = string
}

variable "vpc_id" {
  type = string
}

variable "subnet_ids" {
  description = "Private subnets, at least two zones."
  type        = list(string)
}

variable "client_security_group_id" {
  description = "Tasks wearing this group may connect."
  type        = string
}

variable "password" {
  type      = string
  sensitive = true
}

variable "instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "allocated_storage_gb" {
  type    = number
  default = 20
}

variable "multi_az" {
  type    = bool
  default = false
}

variable "backup_retention_days" {
  description = "1 is the least that still allows a restore; prod would use 7 or more."
  type        = number
  default     = 1
}

variable "deletion_protection" {
  type    = bool
  default = false
}

variable "skip_final_snapshot" {
  description = "True for dev, so `terraform destroy` leaves nothing behind to pay for."
  type        = bool
  default     = true
}

variable "secret_recovery_window_days" {
  type    = number
  default = 0
}

locals {
  database = "reliefgrid"
  username = "reliefgrid"
}

resource "aws_db_subnet_group" "this" {
  name       = var.name
  subnet_ids = var.subnet_ids
}

resource "aws_security_group" "db" {
  name        = "${var.name}-db"
  description = "Postgres from the tasks only"
  vpc_id      = var.vpc_id
  tags        = { Name = "${var.name}-db" }
}

resource "aws_vpc_security_group_ingress_rule" "from_tasks" {
  security_group_id            = aws_security_group.db.id
  description                  = "Postgres from the ECS tasks"
  referenced_security_group_id = var.client_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_db_parameter_group" "this" {
  name_prefix = "${var.name}-pg16-"
  family      = "postgres16"
  description = "ReliefGrid: TLS only, slow queries logged"

  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot" # how AWS stores it; saying "immediate" shows a difference for ever
  }

  parameter {
    name  = "log_min_duration_statement"
    value = "500"
  }

  parameter {
    name  = "log_connections"
    value = "1"
  }

  parameter {
    name  = "log_disconnections"
    value = "1"
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_db_instance" "this" {
  #checkov:skip=CKV_AWS_118: Enhanced monitoring needs a role and per-second logs; standard CloudWatch metrics cover the alarms.
  #checkov:skip=CKV_AWS_157: Multi-AZ doubles the price: multi_az is true in prod and false in dev.
  #checkov:skip=CKV_AWS_293: Set from the environment: deletion_protection is true in prod and false in dev so that terraform destroy works.
  #checkov:skip=CKV_AWS_353: A demo database does not need it; slow queries are logged by log_min_duration_statement. Turn on for prod.
  identifier     = var.name
  engine         = "postgres"
  engine_version = "16"
  instance_class = var.instance_class

  db_name  = local.database
  username = local.username
  password = var.password

  allocated_storage = var.allocated_storage_gb
  storage_type      = "gp3"
  storage_encrypted = true

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [aws_security_group.db.id]
  parameter_group_name   = aws_db_parameter_group.this.name
  publicly_accessible    = false
  multi_az               = var.multi_az

  backup_retention_period   = var.backup_retention_days
  copy_tags_to_snapshot     = true
  deletion_protection       = var.deletion_protection
  skip_final_snapshot       = var.skip_final_snapshot
  final_snapshot_identifier = var.skip_final_snapshot ? null : "${var.name}-final"

  auto_minor_version_upgrade          = true
  iam_database_authentication_enabled = true
  enabled_cloudwatch_logs_exports     = ["postgresql", "upgrade"]
  apply_immediately                   = true
}

# The one connection string the app reads. `ssl=require` is asyncpg's spelling; the extensions
# (postgis, vector, pgcrypto) are created by the first migration, not here.
resource "aws_secretsmanager_secret" "url" {
  #checkov:skip=CKV2_AWS_57: Terraform generates the value and rotation is done by replacing it (docs/runbook.md); automatic rotation needs a Lambda per secret.
  #checkov:skip=CKV_AWS_149: Encrypted with the AWS-managed key. A customer key costs 1 USD a month per key and gives nothing here that IAM does not (ADR-028).
  name                    = "${var.name}/database-url"
  recovery_window_in_days = var.secret_recovery_window_days
}

resource "aws_secretsmanager_secret_version" "url" {
  secret_id = aws_secretsmanager_secret.url.id
  secret_string = format(
    "postgresql+asyncpg://%s:%s@%s/%s?ssl=require",
    local.username,
    var.password,
    aws_db_instance.this.endpoint,
    local.database,
  )
}

output "url_secret_arn" {
  value = aws_secretsmanager_secret.url.arn
}

output "instance_id" {
  value = aws_db_instance.this.identifier
}
