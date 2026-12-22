output "url" {
  description = "Where the app is."
  value       = "https://${module.frontend.domain_name}"
}

output "dashboard_url" {
  value = module.monitoring.dashboard_url
}

# Paste these into the repository's Settings > Environments > prod > Variables, or run:
#   terraform output -json github_variables | ConvertFrom-Json
output "github_variables" {
  value = {
    AWS_REGION                 = var.region
    AWS_DEPLOY_ROLE_ARN        = module.deploy.role_arn
    PREFIX                     = local.name
    FRONTEND_BUCKET            = module.frontend.bucket
    CLOUDFRONT_DISTRIBUTION_ID = module.frontend.distribution_id
    APP_URL                    = "https://${module.frontend.domain_name}"
  }
}

output "demo_password_secret" {
  description = "Where to read the demo accounts' password (docs/runbook.md)."
  value       = "${local.name}/demo-password"
}
