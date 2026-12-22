variable "name" {
  description = "Prefix for everything, such as reliefgrid-dev."
  type        = string
}

variable "environment" {
  description = "The app's ENVIRONMENT setting: dev or prod."
  type        = string
}

variable "vpc_id" {
  type = string
}

variable "public_subnet_ids" {
  type = list(string)
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "tasks_security_group_id" {
  type = string
}

variable "image_tag" {
  description = "Tag the first task definitions point at. CD registers newer ones, so this only matters once."
  type        = string
  default     = "bootstrap"
}

variable "force_delete_repositories" {
  description = "Lets `terraform destroy` delete repositories that still hold images."
  type        = bool
  default     = false
}

variable "certificate_arn" {
  description = "ACM certificate for the load balancer. Empty means plain HTTP between CloudFront and the load balancer (dev)."
  type        = string
  default     = ""
}

variable "origin_verify_secret" {
  description = "Secret header value CloudFront sends. The load balancer refuses requests without it."
  type        = string
  sensitive   = true
}

variable "deletion_protection" {
  type    = bool
  default = false
}

variable "log_retention_days" {
  type    = number
  default = 14
}

# --- What the tasks talk to ---------------------------------------------------------------

variable "queue_name" {
  type = string
}

variable "queue_arn" {
  type = string
}

variable "dlq_name" {
  type = string
}

variable "dlq_arn" {
  type = string
}

variable "uploads_bucket" {
  type = string
}

variable "uploads_bucket_arn" {
  type = string
}

variable "secret_arns" {
  description = "Secrets Manager ARNs: database_url, redis_url, jwt_secret, webhook_secret, demo_password, llm_api_key."
  type        = map(string)
}

# --- App settings -------------------------------------------------------------------------

variable "demo_mode" {
  description = "Lets the seed script create demo accounts and turns on the replay demo."
  type        = bool
  default     = false
}

variable "llm_provider" {
  type    = string
  default = "fake"
}

variable "cpu_architecture" {
  description = "ARM64 is about 20 percent cheaper, but the images must then be built for it."
  type        = string
  default     = "X86_64"
}

# --- Sizes --------------------------------------------------------------------------------

variable "api_cpu" {
  type    = number
  default = 256
}

variable "api_memory" {
  type    = number
  default = 512
}

variable "api_min_tasks" {
  type    = number
  default = 1
}

variable "api_max_tasks" {
  type    = number
  default = 2
}

variable "worker_cpu" {
  type    = number
  default = 256
}

variable "worker_memory" {
  type    = number
  default = 512
}

variable "worker_min_tasks" {
  description = "At least 1: the backlog-per-task metric divides by the running count."
  type        = number
  default     = 1

  validation {
    condition     = var.worker_min_tasks >= 1
    error_message = "The backlog-per-task metric divides by the running task count, so it must never be 0."
  }
}

variable "worker_max_tasks" {
  type    = number
  default = 4
}

variable "worker_backlog_per_task" {
  description = "Target for visible messages per running worker."
  type        = number
  default     = 50
}

variable "worker_spot" {
  description = "Run workers on Fargate Spot (about 70 percent cheaper). Safe: an interrupted task's message returns to the queue."
  type        = bool
  default     = false
}
