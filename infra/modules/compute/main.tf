terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

data "aws_region" "current" {}
data "aws_caller_identity" "current" {}

data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

locals {
  region     = data.aws_region.current.name
  account_id = data.aws_caller_identity.current.account_id
  https      = var.certificate_arn != ""

  # Every secret the app can be given, by the name of the environment variable it arrives as.
  secret_env = {
    DATABASE_URL      = var.secret_arns["database_url"]
    REDIS_URL         = var.secret_arns["redis_url"]
    JWT_SECRET        = var.secret_arns["jwt_secret"]
    WEBHOOK_SECRET    = var.secret_arns["webhook_secret"]
    DEMO_PASSWORD     = var.secret_arns["demo_password"]
    ANTHROPIC_API_KEY = var.secret_arns["llm_api_key"]
  }

  # Settings validation refuses to start a deployed process without JWT_SECRET and WEBHOOK_SECRET,
  # so even the worker and the migration need them. Each process is given only what it reads.
  services = {
    api = {
      secrets = ["DATABASE_URL", "REDIS_URL", "JWT_SECRET", "WEBHOOK_SECRET", "DEMO_PASSWORD"]
      command = null
      cpu     = var.api_cpu
      memory  = var.api_memory
      port    = 8000
    }
    worker = {
      secrets = concat(
        ["DATABASE_URL", "REDIS_URL", "JWT_SECRET", "WEBHOOK_SECRET"],
        var.llm_provider == "anthropic" ? ["ANTHROPIC_API_KEY"] : [],
      )
      command = ["python", "-m", "worker.main"]
      cpu     = var.worker_cpu
      memory  = var.worker_memory
      port    = null
    }
    sweeper = {
      secrets = ["DATABASE_URL", "REDIS_URL", "JWT_SECRET", "WEBHOOK_SECRET"]
      command = ["python", "-m", "worker.sweeper", "--once"]
      cpu     = 256
      memory  = 512
      port    = null
    }
    migrate = {
      secrets = ["DATABASE_URL", "REDIS_URL", "JWT_SECRET", "WEBHOOK_SECRET", "DEMO_PASSWORD"]
      command = ["alembic", "upgrade", "head"]
      cpu     = 256
      memory  = 512
      port    = null
    }
  }

  common_environment = {
    ENVIRONMENT = var.environment
    AWS_REGION  = local.region
    # The app's default points at the local queue; empty means the real SQS.
    QUEUE_ENDPOINT_URL = ""
    QUEUE_NAME         = var.queue_name
    DLQ_NAME           = var.dlq_name
    LOG_LEVEL          = "INFO"
    COOKIE_SECURE      = "true"
    DEMO_MODE          = tostring(var.demo_mode)
    LLM_PROVIDER       = var.llm_provider
  }

  extra_environment = {
    api = {
      UPLOAD_BUCKET = var.uploads_bucket
      # CloudFront sets this to the visitor's own address; see app/ratelimit.py.
      CLIENT_ADDRESS_HEADER = "CloudFront-Viewer-Address"
    }
    worker  = {}
    sweeper = {}
    migrate = {}
  }

  # Where ECS finds the secrets, as a list for each service's task definition.
  container_secrets = {
    for service, spec in local.services : service => [
      for env in spec.secrets : { name = env, valueFrom = local.secret_env[env] }
    ]
  }

  # The tag a service starts with; CD swaps it for the git SHA of each build.
  image = {
    api     = "${aws_ecr_repository.this["api"].repository_url}:${var.image_tag}"
    worker  = "${aws_ecr_repository.this["worker"].repository_url}:${var.image_tag}"
    sweeper = "${aws_ecr_repository.this["worker"].repository_url}:${var.image_tag}"
    migrate = "${aws_ecr_repository.this["api"].repository_url}:${var.image_tag}"
  }
}

# --- Images --------------------------------------------------------------------------------
#
# Both repositories hold the same backend image under different names, so the worker can be
# rolled back without touching the API.
resource "aws_ecr_repository" "this" {
  #checkov:skip=CKV_AWS_136: Encrypted with AES256 (ECR's own key); a customer key costs extra (ADR-028).
  for_each             = toset(["api", "worker"])
  name                 = "${var.name}-${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = var.force_delete_repositories

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "this" {
  for_each   = aws_ecr_repository.this
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 20 images: enough to roll back, little enough to cost nothing"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 20
      }
      action = { type = "expire" }
    }]
  })
}

# --- Cluster and logs ----------------------------------------------------------------------

resource "aws_ecs_cluster" "this" {
  name = var.name

  # Container Insights provides RunningTaskCount, which the worker's autoscaling divides by.
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

# ECS creates its service-linked role itself when the first cluster is made, but it can take a
# moment to become usable, so on the very first apply of a new account this can fail once with
# "Unable to assume the service linked role". Applying again fixes it.
resource "aws_ecs_cluster_capacity_providers" "this" {
  cluster_name       = aws_ecs_cluster.this.name
  capacity_providers = ["FARGATE", "FARGATE_SPOT"]
}

resource "aws_cloudwatch_log_group" "this" {
  #checkov:skip=CKV_AWS_158: CloudWatch encrypts logs at rest already; a customer key adds cost and key-policy upkeep (ADR-028).
  #checkov:skip=CKV_AWS_338: Retention is set per environment (log_retention_days): 7 days in dev, 30 in prod. A year of logs is real money for a demo.
  for_each          = local.services
  name              = "/ecs/${var.name}/${each.key}"
  retention_in_days = var.log_retention_days
}

# --- Roles ---------------------------------------------------------------------------------
#
# Two per service. The execution role is what ECS itself uses to start the task: pull the image,
# write the logs, read the secrets listed for that service. The task role is what the code uses.

data "aws_iam_policy_document" "ecs_tasks_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "execution" {
  for_each           = local.services
  name               = "${var.name}-${each.key}-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_trust.json
}

data "aws_iam_policy_document" "execution" {
  for_each = local.services

  statement {
    sid       = "PullToken"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid       = "PullImage"
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
    resources = [for repository in aws_ecr_repository.this : repository.arn]
  }

  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.this[each.key].arn}:*"]
  }

  statement {
    sid       = "ReadOwnSecrets"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [for env in each.value.secrets : local.secret_env[env]]
  }
}

resource "aws_iam_role_policy" "execution" {
  for_each = local.services
  name     = "execution"
  role     = aws_iam_role.execution[each.key].id
  policy   = data.aws_iam_policy_document.execution[each.key].json
}

resource "aws_iam_role" "task" {
  for_each           = local.services
  name               = "${var.name}-${each.key}-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_trust.json
}

data "aws_iam_policy_document" "task" {
  # The API puts a message on the queue, and keeps volunteers' photos.
  statement {
    sid       = "SendToQueue"
    actions   = ["sqs:SendMessage", "sqs:GetQueueUrl", "sqs:GetQueueAttributes"]
    resources = [var.queue_arn]
  }

  statement {
    sid       = "ReadAndWritePhotos"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${var.uploads_bucket_arn}/photos/*"]
  }

  # Without ListBucket, S3 answers a missing key with 403 rather than 404.
  statement {
    sid       = "SeeWhichPhotosExist"
    actions   = ["s3:ListBucket"]
    resources = [var.uploads_bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["photos/*"]
    }
  }
}

resource "aws_iam_role_policy" "api_task" {
  name   = "api"
  role   = aws_iam_role.task["api"].id
  policy = data.aws_iam_policy_document.task.json
}

# The worker takes messages off the queue and clears the dead-letter queue once it has recorded them.
data "aws_iam_policy_document" "worker_task" {
  statement {
    sid = "ConsumeQueue"
    actions = [
      "sqs:ReceiveMessage",
      "sqs:DeleteMessage",
      "sqs:ChangeMessageVisibility",
      "sqs:GetQueueUrl",
      "sqs:GetQueueAttributes",
    ]
    resources = [var.queue_arn]
  }

  statement {
    sid = "ReadDeadLetters"
    actions = [
      "sqs:ReceiveMessage",
      "sqs:DeleteMessage",
      "sqs:GetQueueUrl",
      "sqs:GetQueueAttributes",
    ]
    resources = [var.dlq_arn]
  }
}

resource "aws_iam_role_policy" "worker_task" {
  name   = "worker"
  role   = aws_iam_role.task["worker"].id
  policy = data.aws_iam_policy_document.worker_task.json
}

data "aws_iam_policy_document" "sweeper_task" {
  statement {
    sid       = "RequeueMessages"
    actions   = ["sqs:SendMessage", "sqs:GetQueueUrl"]
    resources = [var.queue_arn]
  }
}

resource "aws_iam_role_policy" "sweeper_task" {
  name   = "sweeper"
  role   = aws_iam_role.task["sweeper"].id
  policy = data.aws_iam_policy_document.sweeper_task.json
}

# --- Task definitions ----------------------------------------------------------------------

resource "aws_ecs_task_definition" "this" {
  for_each                 = local.services
  family                   = "${var.name}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memory
  execution_role_arn       = aws_iam_role.execution[each.key].arn
  task_role_arn            = aws_iam_role.task[each.key].arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = var.cpu_architecture
  }

  # A read-only root filesystem, with one scratch folder.
  volume {
    name = "tmp"
  }

  container_definitions = jsonencode([merge({
    name      = each.key
    image     = local.image[each.key]
    essential = true

    readonlyRootFilesystem = true
    mountPoints            = [{ sourceVolume = "tmp", containerPath = "/tmp" }]

    portMappings = each.value.port == null ? [] : [{ containerPort = each.value.port, protocol = "tcp" }]

    environment = [
      for key, value in merge(local.common_environment, local.extra_environment[each.key]) :
      { name = key, value = value }
    ]
    secrets = local.container_secrets[each.key]

    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this[each.key].name
        awslogs-region        = local.region
        awslogs-stream-prefix = each.key
      }
    }
    }, each.value.command == null ? {} : { command = each.value.command }
  )])
}

# --- Load balancer -------------------------------------------------------------------------

resource "aws_security_group" "alb" {
  name        = "${var.name}-alb"
  description = "Load balancer: reachable from CloudFront only"
  vpc_id      = var.vpc_id
  tags        = { Name = "${var.name}-alb" }
}

resource "aws_vpc_security_group_ingress_rule" "alb_from_cloudfront" {
  security_group_id = aws_security_group.alb.id
  description       = "CloudFront origin-facing addresses"
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront.id
  ip_protocol       = "tcp"
  from_port         = local.https ? 443 : 80
  to_port           = local.https ? 443 : 80
}

resource "aws_vpc_security_group_egress_rule" "alb_to_tasks" {
  security_group_id            = aws_security_group.alb.id
  description                  = "To the API tasks"
  referenced_security_group_id = var.tasks_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_vpc_security_group_ingress_rule" "tasks_from_alb" {
  security_group_id            = var.tasks_security_group_id
  description                  = "The API port, from the load balancer"
  referenced_security_group_id = aws_security_group.alb.id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_lb" "this" {
  #checkov:skip=CKV2_AWS_20: Dev has no domain, so no certificate: CloudFront talks HTTP to the load balancer, guarded by the secret header and the CloudFront-only security group. certificate_arn switches to HTTPS (prod).
  #checkov:skip=CKV2_AWS_28: The load balancer accepts only CloudFront (prefix list plus secret header). WAF belongs on CloudFront: web_acl_arn.
  #checkov:skip=CKV_AWS_150: Set from the environment: on in prod, off in dev so that terraform destroy works.
  #checkov:skip=CKV_AWS_91: The load balancer accepts only CloudFront traffic; its request metrics are on the dashboard and the API logs in CloudWatch.
  name               = var.name
  load_balancer_type = "application"
  subnets            = var.public_subnet_ids
  security_groups    = [aws_security_group.alb.id]

  # Live updates are WebSockets, which can sit idle between events; the default is 60 seconds.
  idle_timeout               = 3600
  drop_invalid_header_fields = true
  enable_deletion_protection = var.deletion_protection
}

resource "aws_lb_target_group" "api" {
  #checkov:skip=CKV_AWS_378: Load balancer to task is plain HTTP inside the VPC; TLS to the container would need a certificate in every task.
  name                 = "${var.name}-api"
  vpc_id               = var.vpc_id
  port                 = 8000
  protocol             = "HTTP"
  target_type          = "ip"
  deregistration_delay = 30

  # /healthz only says the process is up. /readyz also needs the database, and a database blip
  # must not make the load balancer pull every API task out at once.
  health_check {
    path                = "/healthz"
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

# Anything that did not come through CloudFront (it lacks the secret header) gets a 403.
resource "aws_lb_listener" "http" {
  #checkov:skip=CKV_AWS_103: This listener exists only when there is no certificate (dev). The HTTPS listener used with a certificate is on TLS 1.3/1.2.
  #checkov:skip=CKV_AWS_2: Dev has no domain, so no certificate: CloudFront talks HTTP to the load balancer, guarded by the secret header and the CloudFront-only security group. certificate_arn switches to HTTPS (prod).
  count             = local.https ? 0 : 1
  load_balancer_arn = aws_lb.this.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type = "fixed-response"
    fixed_response {
      content_type = "text/plain"
      message_body = "Forbidden"
      status_code  = "403"
    }
  }
}

resource "aws_lb_listener" "https" {
  count             = local.https ? 1 : 0
  load_balancer_arn = aws_lb.this.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificate_arn

  default_action {
    type = "fixed-response"
    fixed_response {
      content_type = "text/plain"
      message_body = "Forbidden"
      status_code  = "403"
    }
  }
}

resource "aws_lb_listener_rule" "from_cloudfront" {
  listener_arn = local.https ? aws_lb_listener.https[0].arn : aws_lb_listener.http[0].arn
  priority     = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }

  condition {
    http_header {
      http_header_name = "X-Origin-Verify"
      values           = [var.origin_verify_secret]
    }
  }
}

# --- Services ------------------------------------------------------------------------------
#
# CD registers a new task definition for every build and points the service at it, and the
# autoscaler owns the desired count, so Terraform leaves both alone after creating the service.

resource "aws_ecs_service" "api" {
  name            = "${var.name}-api"
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.this["api"].arn
  desired_count   = var.api_min_tasks
  launch_type     = "FARGATE"

  health_check_grace_period_seconds = 60
  propagate_tags                    = "SERVICE"

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.tasks_security_group_id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = 8000
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  lifecycle {
    ignore_changes = [task_definition, desired_count]
  }

  depends_on = [aws_lb_listener_rule.from_cloudfront]
}

resource "aws_ecs_service" "worker" {
  name            = "${var.name}-worker"
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.this["worker"].arn
  desired_count   = var.worker_min_tasks

  # Spot is safe here: a worker taken away mid-message leaves the message on the queue,
  # and it comes back after the visibility timeout.
  capacity_provider_strategy {
    capacity_provider = var.worker_spot ? "FARGATE_SPOT" : "FARGATE"
    weight            = 1
  }

  propagate_tags = "SERVICE"

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.tasks_security_group_id]
    assign_public_ip = false
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  lifecycle {
    ignore_changes = [task_definition, desired_count]
  }

  depends_on = [aws_ecs_cluster_capacity_providers.this]
}

# --- Autoscaling ---------------------------------------------------------------------------

resource "aws_appautoscaling_target" "api" {
  service_namespace  = "ecs"
  scalable_dimension = "ecs:service:DesiredCount"
  resource_id        = "service/${aws_ecs_cluster.this.name}/${aws_ecs_service.api.name}"
  min_capacity       = var.api_min_tasks
  max_capacity       = var.api_max_tasks
}

resource "aws_appautoscaling_policy" "api_cpu" {
  name               = "${var.name}-api-cpu"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.api.service_namespace
  scalable_dimension = aws_appautoscaling_target.api.scalable_dimension
  resource_id        = aws_appautoscaling_target.api.resource_id

  target_tracking_scaling_policy_configuration {
    target_value       = 60
    scale_in_cooldown  = 120
    scale_out_cooldown = 60

    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
  }
}

resource "aws_appautoscaling_target" "worker" {
  service_namespace  = "ecs"
  scalable_dimension = "ecs:service:DesiredCount"
  resource_id        = "service/${aws_ecs_cluster.this.name}/${aws_ecs_service.worker.name}"
  min_capacity       = var.worker_min_tasks
  max_capacity       = var.worker_max_tasks
}

# Scales on the backlog each worker faces, not on the backlog: ten workers and 500 messages is
# the same load as one worker and 50. Messages waiting divided by workers running, held at 50.
resource "aws_appautoscaling_policy" "worker_backlog" {
  name               = "${var.name}-worker-backlog"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.worker.service_namespace
  scalable_dimension = aws_appautoscaling_target.worker.scalable_dimension
  resource_id        = aws_appautoscaling_target.worker.resource_id

  target_tracking_scaling_policy_configuration {
    target_value       = var.worker_backlog_per_task
    scale_in_cooldown  = 120
    scale_out_cooldown = 30

    customized_metric_specification {
      metrics {
        id          = "visible"
        label       = "Messages waiting"
        return_data = false
        metric_stat {
          stat = "Average"
          metric {
            namespace   = "AWS/SQS"
            metric_name = "ApproximateNumberOfMessagesVisible"
            dimensions {
              name  = "QueueName"
              value = var.queue_name
            }
          }
        }
      }

      metrics {
        id          = "running"
        label       = "Workers running"
        return_data = false
        metric_stat {
          stat = "Average"
          metric {
            namespace   = "ECS/ContainerInsights"
            metric_name = "RunningTaskCount"
            dimensions {
              name  = "ClusterName"
              value = aws_ecs_cluster.this.name
            }
            dimensions {
              name  = "ServiceName"
              value = aws_ecs_service.worker.name
            }
          }
        }
      }

      metrics {
        id          = "backlog"
        label       = "Messages waiting per worker"
        expression  = "visible / running"
        return_data = true
      }
    }
  }
}

# --- Sweeper: one pass a minute ------------------------------------------------------------

data "aws_iam_policy_document" "events_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${var.name}-sweeper-schedule"
  assume_role_policy = data.aws_iam_policy_document.events_trust.json
}

locals {
  # The family without a revision always means the newest one, which CD keeps up to date.
  sweeper_family_arn = "arn:aws:ecs:${local.region}:${local.account_id}:task-definition/${var.name}-sweeper"
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    sid       = "StartSweeper"
    actions   = ["ecs:RunTask"]
    resources = ["${local.sweeper_family_arn}:*", local.sweeper_family_arn]
    condition {
      test     = "ArnEquals"
      variable = "ecs:cluster"
      values   = [aws_ecs_cluster.this.arn]
    }
  }

  statement {
    sid       = "HandTheSweeperItsRoles"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.execution["sweeper"].arn, aws_iam_role.task["sweeper"].arn]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "run-sweeper"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler.json
}

resource "aws_cloudwatch_event_rule" "sweeper" {
  name                = "${var.name}-sweeper"
  description         = "Requeue messages that fell through, once a minute"
  schedule_expression = "rate(1 minute)"
}

resource "aws_cloudwatch_event_target" "sweeper" {
  rule      = aws_cloudwatch_event_rule.sweeper.name
  target_id = "sweeper"
  arn       = aws_ecs_cluster.this.arn
  role_arn  = aws_iam_role.scheduler.arn

  ecs_target {
    task_definition_arn = local.sweeper_family_arn
    launch_type         = "FARGATE"
    task_count          = 1

    network_configuration {
      subnets          = var.private_subnet_ids
      security_groups  = [var.tasks_security_group_id]
      assign_public_ip = false
    }
  }

  depends_on = [aws_ecs_task_definition.this]
}
