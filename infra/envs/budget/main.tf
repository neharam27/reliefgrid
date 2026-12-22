# Applied first, on its own, before anything that costs money. Its state is local (and
# gitignored): the budget is one resource, and the remote-state bucket does not exist yet.
terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "region" {
  type    = string
  default = "ap-southeast-2"
}

variable "alert_email" {
  description = "Where the budget alerts go. Put it in terraform.tfvars, which git ignores."
  type        = string
}

variable "monthly_limit_usd" {
  type    = number
  default = 25
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "reliefgrid", ManagedBy = "terraform" }
  }
}

module "budget" {
  source            = "../../modules/budget"
  alert_email       = var.alert_email
  monthly_limit_usd = var.monthly_limit_usd
}
