# Creates the bucket and lock table that hold the other environments' state. Run once, with
# local state (gitignored): there is nowhere else to keep it until this has been applied.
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

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "reliefgrid", ManagedBy = "terraform" }
  }
}

data "aws_caller_identity" "current" {}

module "bootstrap" {
  source      = "../../modules/bootstrap"
  bucket_name = "reliefgrid-tfstate-${data.aws_caller_identity.current.account_id}"
}

output "backend_config" {
  description = "Paste into envs/dev/backend.hcl"
  value       = <<-EOT
    bucket         = "${module.bootstrap.state_bucket}"
    dynamodb_table = "${module.bootstrap.lock_table}"
    region         = "${var.region}"
    encrypt        = true
  EOT
}
