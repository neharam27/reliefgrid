# prod: the same shape with larger sizes and the safety switches on. It is never applied in this
# project; it exists to show the pattern.
#
# Wires the modules together. Only the "sizes" below differ between dev and prod.

data "aws_caller_identity" "current" {}

locals {
  name       = "reliefgrid-prod"
  account_id = data.aws_caller_identity.current.account_id

  sizes = {
    endpoint_az_count    = 2
    secret_recovery_days = 7
    db_instance_class    = "db.t4g.small"
    db_storage_gb        = 50
    db_multi_az          = true
    db_backup_days       = 7
    cache_node_type      = "cache.t4g.small"
    cache_nodes          = 2
    protect              = true
    photo_days           = 365
    log_days             = 30
    demo_mode            = false
    api_cpu              = 512
    api_memory           = 1024
    api_min              = 2
    api_max              = 6
    worker_cpu           = 512
    worker_memory        = 1024
    worker_min           = 2
    worker_max           = 10
    worker_spot          = false
  }
}

# Sent by CloudFront and checked by the load balancer, so the load balancer cannot be used directly.
resource "random_password" "origin_verify" {
  length  = 40
  special = false
}

module "network" {
  source            = "../../modules/network"
  name              = local.name
  use_nat           = var.use_nat
  endpoint_az_count = local.sizes.endpoint_az_count
}

module "secrets" {
  source               = "../../modules/secrets"
  name                 = local.name
  recovery_window_days = local.sizes.secret_recovery_days
}

module "database" {
  source                      = "../../modules/database"
  name                        = local.name
  vpc_id                      = module.network.vpc_id
  subnet_ids                  = module.network.private_subnet_ids
  client_security_group_id    = module.network.tasks_security_group_id
  password                    = module.secrets.db_password
  instance_class              = local.sizes.db_instance_class
  allocated_storage_gb        = local.sizes.db_storage_gb
  multi_az                    = local.sizes.db_multi_az
  backup_retention_days       = local.sizes.db_backup_days
  deletion_protection         = local.sizes.protect
  skip_final_snapshot         = !local.sizes.protect
  secret_recovery_window_days = local.sizes.secret_recovery_days
}

module "cache" {
  source                      = "../../modules/cache"
  name                        = local.name
  vpc_id                      = module.network.vpc_id
  subnet_ids                  = module.network.private_subnet_ids
  client_security_group_id    = module.network.tasks_security_group_id
  auth_token                  = module.secrets.redis_auth_token
  node_type                   = local.sizes.cache_node_type
  node_count                  = local.sizes.cache_nodes
  secret_recovery_window_days = local.sizes.secret_recovery_days
}

module "queue" {
  source = "../../modules/queue"
  name   = local.name
}

module "uploads" {
  source            = "../../modules/uploads"
  bucket_name       = "${local.name}-photos-${local.account_id}"
  force_destroy     = !local.sizes.protect
  expire_after_days = local.sizes.photo_days
}

module "compute" {
  source = "../../modules/compute"

  name                      = local.name
  environment               = "prod"
  vpc_id                    = module.network.vpc_id
  public_subnet_ids         = module.network.public_subnet_ids
  private_subnet_ids        = module.network.private_subnet_ids
  tasks_security_group_id   = module.network.tasks_security_group_id
  force_delete_repositories = !local.sizes.protect
  certificate_arn           = var.alb_certificate_arn
  origin_verify_secret      = random_password.origin_verify.result
  deletion_protection       = local.sizes.protect
  log_retention_days        = local.sizes.log_days

  queue_name         = module.queue.queue_name
  queue_arn          = module.queue.queue_arn
  dlq_name           = module.queue.dlq_name
  dlq_arn            = module.queue.dlq_arn
  uploads_bucket     = module.uploads.bucket
  uploads_bucket_arn = module.uploads.bucket_arn

  secret_arns = {
    database_url   = module.database.url_secret_arn
    redis_url      = module.cache.url_secret_arn
    jwt_secret     = module.secrets.jwt_secret_arn
    webhook_secret = module.secrets.webhook_secret_arn
    demo_password  = module.secrets.demo_password_arn
    llm_api_key    = module.secrets.llm_api_key_arn
  }

  demo_mode               = local.sizes.demo_mode
  llm_provider            = var.llm_provider
  api_cpu                 = local.sizes.api_cpu
  api_memory              = local.sizes.api_memory
  api_min_tasks           = local.sizes.api_min
  api_max_tasks           = local.sizes.api_max
  worker_cpu              = local.sizes.worker_cpu
  worker_memory           = local.sizes.worker_memory
  worker_min_tasks        = local.sizes.worker_min
  worker_max_tasks        = local.sizes.worker_max
  worker_spot             = local.sizes.worker_spot
  worker_backlog_per_task = 50
}

module "frontend" {
  source               = "../../modules/frontend"
  name                 = local.name
  bucket_name          = "${local.name}-web-${local.account_id}"
  force_destroy        = !local.sizes.protect
  origin_domain_name   = module.compute.alb_dns_name
  origin_https         = module.compute.https
  origin_verify_secret = random_password.origin_verify.result
  aliases              = var.domain_aliases
  acm_certificate_arn  = var.cloudfront_certificate_arn
  web_acl_arn          = var.web_acl_arn
}

module "monitoring" {
  source                  = "../../modules/monitoring"
  name                    = local.name
  alert_email             = var.alert_email
  queue_name              = module.queue.queue_name
  dlq_name                = module.queue.dlq_name
  cluster_name            = module.compute.cluster_name
  worker_service_name     = module.compute.worker_service_name
  api_service_name        = module.compute.api_service_name
  alb_arn_suffix          = module.compute.alb_arn_suffix
  target_group_arn_suffix = module.compute.target_group_arn_suffix
  db_instance_id          = module.database.instance_id
}

module "deploy" {
  source               = "../../modules/deploy"
  name                 = local.name
  github_repository    = var.github_repository
  github_environment   = "prod"
  create_oidc_provider = var.create_github_oidc_provider

  ecs_cluster_arn = "arn:aws:ecs:${var.region}:${local.account_id}:cluster/${module.compute.cluster_name}"
  ecs_service_arns = [
    "arn:aws:ecs:${var.region}:${local.account_id}:service/${module.compute.cluster_name}/${module.compute.api_service_name}",
    "arn:aws:ecs:${var.region}:${local.account_id}:service/${module.compute.cluster_name}/${module.compute.worker_service_name}",
  ]
  task_definition_families = values(module.compute.task_definition_families)
  pass_role_arns           = module.compute.pass_role_arns
  repository_arns          = module.compute.repository_arns
  frontend_bucket_arn      = module.frontend.bucket_arn
  distribution_arn         = module.frontend.distribution_arn
  log_group_arns           = module.compute.log_group_arns
}
