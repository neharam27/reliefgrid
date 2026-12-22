variable "region" {
  type    = string
  default = "ap-southeast-2" # Sydney: the only region this AWS project allows
}

variable "alert_email" {
  description = "Where alarms are sent. Put it in terraform.tfvars, which git ignores."
  type        = string
}

variable "github_repository" {
  description = "owner/name of the repository whose workflow may deploy."
  type        = string
  default     = "neharam27/reliefgrid"
}

variable "create_github_oidc_provider" {
  description = "An account can hold one GitHub OIDC provider. Set false if it already has one."
  type        = bool
  default     = true
}

variable "use_nat" {
  description = "NAT gateway instead of VPC endpoints. See modules/network."
  type        = bool
  default     = false
}

variable "llm_provider" {
  description = "fake, anthropic or openai. Anything but fake needs use_nat = true and a key in Secrets Manager."
  type        = string
  default     = "fake"
}

variable "alb_certificate_arn" {
  description = "ACM certificate for the load balancer. Empty means HTTP from CloudFront (dev only)."
  type        = string
  default     = ""
}

variable "domain_aliases" {
  type    = list(string)
  default = []
}

variable "cloudfront_certificate_arn" {
  description = "ACM certificate in us-east-1 for domain_aliases."
  type        = string
  default     = ""
}

variable "web_acl_arn" {
  description = "WAFv2 web ACL (global) for CloudFront."
  type        = string
  default     = null
}
