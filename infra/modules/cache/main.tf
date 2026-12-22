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
  type = list(string)
}

variable "client_security_group_id" {
  type = string
}

variable "auth_token" {
  type      = string
  sensitive = true
}

variable "node_type" {
  type    = string
  default = "cache.t4g.micro"
}

variable "node_count" {
  description = "2 or more gives a replica and automatic failover."
  type        = number
  default     = 1
}

variable "secret_recovery_window_days" {
  type    = number
  default = 0
}

resource "aws_elasticache_subnet_group" "this" {
  name       = var.name
  subnet_ids = var.subnet_ids
}

resource "aws_security_group" "cache" {
  name        = "${var.name}-cache"
  description = "Redis from the tasks only"
  vpc_id      = var.vpc_id
  tags        = { Name = "${var.name}-cache" }
}

resource "aws_vpc_security_group_ingress_rule" "from_tasks" {
  security_group_id            = aws_security_group.cache.id
  description                  = "Redis from the ECS tasks"
  referenced_security_group_id = var.client_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
}

resource "aws_elasticache_replication_group" "this" {
  #checkov:skip=CKV2_AWS_50: Failover needs two nodes: node_count is 1 in dev to save money and 2 in prod.
  #checkov:skip=CKV_AWS_191: At-rest and in-transit encryption are on with the service key; a customer key costs extra (ADR-028).
  replication_group_id = var.name
  description          = "ReliefGrid: rate limits and live-update fan-out"
  engine               = "redis"
  engine_version       = "7.1"
  node_type            = var.node_type
  port                 = 6379

  num_cache_clusters         = var.node_count
  automatic_failover_enabled = var.node_count > 1
  multi_az_enabled           = var.node_count > 1

  subnet_group_name  = aws_elasticache_subnet_group.this.name
  security_group_ids = [aws_security_group.cache.id]

  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  auth_token                 = var.auth_token

  snapshot_retention_limit   = 0 # nothing in Redis is the only copy of anything
  auto_minor_version_upgrade = true
  apply_immediately          = true
}

# rediss:// (two s) is Redis over TLS.
resource "aws_secretsmanager_secret" "url" {
  #checkov:skip=CKV2_AWS_57: Terraform generates the value and rotation is done by replacing it (docs/runbook.md); automatic rotation needs a Lambda per secret.
  #checkov:skip=CKV_AWS_149: Encrypted with the AWS-managed key. A customer key costs 1 USD a month per key and gives nothing here that IAM does not (ADR-028).
  name                    = "${var.name}/redis-url"
  recovery_window_in_days = var.secret_recovery_window_days
}

resource "aws_secretsmanager_secret_version" "url" {
  secret_id = aws_secretsmanager_secret.url.id
  secret_string = format(
    "rediss://:%s@%s:6379/0",
    var.auth_token,
    aws_elasticache_replication_group.this.primary_endpoint_address,
  )
}

output "url_secret_arn" {
  value = aws_secretsmanager_secret.url.arn
}
