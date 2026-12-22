output "cluster_name" {
  value = aws_ecs_cluster.this.name
}

output "api_service_name" {
  value = aws_ecs_service.api.name
}

output "worker_service_name" {
  value = aws_ecs_service.worker.name
}

output "alb_dns_name" {
  value = aws_lb.this.dns_name
}

output "alb_arn_suffix" {
  value = aws_lb.this.arn_suffix
}

output "target_group_arn_suffix" {
  value = aws_lb_target_group.api.arn_suffix
}

output "repository_urls" {
  value = { for name, repository in aws_ecr_repository.this : name => repository.repository_url }
}

output "repository_arns" {
  value = [for repository in aws_ecr_repository.this : repository.arn]
}

output "task_definition_families" {
  value = { for name, task in aws_ecs_task_definition.this : name => task.family }
}

output "pass_role_arns" {
  description = "Every role CD must be allowed to hand to ECS when it registers a task definition."
  value = concat(
    [for role in aws_iam_role.execution : role.arn],
    [for role in aws_iam_role.task : role.arn],
  )
}

output "https" {
  value = local.https
}

output "log_group_arns" {
  value = [for group in aws_cloudwatch_log_group.this : group.arn]
}
