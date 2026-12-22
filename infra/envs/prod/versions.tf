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

  # The bucket and table come from bootstrap: terraform init -backend-config=backend.hcl
  backend "s3" {
    key = "reliefgrid/prod/terraform.tfstate"
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = "reliefgrid"
      Environment = "prod"
      ManagedBy   = "terraform"
    }
  }
}
