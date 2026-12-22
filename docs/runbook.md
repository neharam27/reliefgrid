# Runbook: running ReliefGrid on AWS

This is the manual for the cloud copy of ReliefGrid. Locally nothing here is needed: `docker compose up`
is the whole system (see the README).

**Nothing in this repository has been applied to AWS yet.** Every command below that creates
something says so, and none of them runs by itself. The plan is to apply `dev` once, with the owner's
approval, take screenshots, and destroy it the same day.

## What it costs, and what to do about it

The estimates below are worked out from AWS's public on-demand prices as I know them, for the
Sydney region (ap-southeast-2), which is the one region this AWS project allows; its prices are a little
higher than the US ones. They are **not measured**: check the AWS Pricing Calculator before relying
on them, and let the budget alerts (step 1) be the real guard.

| Part | About, per hour | Notes |
|---|---|---|
| Interface VPC endpoints (5, one zone in dev) | 0.05 USD | SQS, Secrets Manager, ECR api, ECR dkr, CloudWatch Logs. See "No NAT" below. |
| Application load balancer | 0.025 USD | plus a little per request |
| RDS `db.t4g.micro` | 0.02 USD | plus about 2.5 USD a month for 20 GB |
| ElastiCache `cache.t4g.micro` | 0.02 USD | |
| Fargate: API, worker (Spot), sweeper | 0.03 USD | the sweeper starts a task every minute, so it is nearly always running |
| Secrets, alarms, dashboard, logs | 0.01 USD | |
| CloudFront, S3, SQS, ECR | about 0 | pay per use; nothing at demo volume |
| **Total** | **about 0.15 USD** | **about 3.60 USD a day, about 110 USD a month** |

So a few hours of testing costs well under a dollar, and **leaving dev running for a month would
cost around four times the 25 USD budget**. That is the reason for `terraform destroy` at the end of
every session (see "Tear it down"), and why the budget exists.

### No NAT gateway, and why that is not about cost

Tasks sit in private subnets. They need to reach AWS (the queue, secrets, image registry, logs) and
nothing else, so by default the network has no route to the internet at all, and VPC endpoints give
access to those five services.

That is **not cheaper**: five interface endpoints cost about 36 USD a month in one zone (73 in
two), and one NAT gateway about 33 USD plus 0.045 USD per GB. The reasons it is the default anyway:
nothing in a private subnet can be reached from, or send data to, the internet; there is no per-GB
charge on traffic to AWS; and for a project that runs for hours the monthly figure hardly matters.
The S3 endpoint is a gateway endpoint and free.

Set `use_nat = true` in `terraform.tfvars` when tasks need the internet: a paid LLM
(`LLM_PROVIDER=anthropic` or `openai`), or the Nominatim geocoder. The interface endpoints are not
created then, so the cost is the NAT's.

## First-time setup

You need an AWS account, the AWS CLI signed in to it with rights to create what is below, and
Terraform 1.6 or later. None of the commands below are run for you.

### 1. The budget (apply this first, on its own)

```powershell
cd infra\envs\budget
Copy-Item terraform.tfvars.example terraform.tfvars   # then put your email address in it
terraform init
terraform plan
terraform apply
```

This creates one AWS Budget of 25 USD a month that emails you at 50, 80 and 100 per cent of what has
been spent, and again when AWS forecasts that the month will pass 100. Its state is a local file
(git ignores it). The email address is only ever in `terraform.tfvars`, never in git.

### 2. The state bucket

```powershell
cd ..\bootstrap
terraform init
terraform apply
terraform output backend_config
```

This creates a private, versioned, encrypted S3 bucket and a DynamoDB lock table. Terraform state
holds the generated passwords, which is why the bucket is locked down. Copy the `backend_config`
output into `infra\envs\dev\backend.hcl` (git ignores that file; `backend.hcl.example` shows the shape).

### 3. The dev environment

```powershell
cd ..\dev
Copy-Item terraform.tfvars.example terraform.tfvars   # alert_email again
terraform init -backend-config=backend.hcl
terraform plan -out plan.tfplan
terraform apply plan.tfplan
```

Read the plan before applying. It creates the whole stack and starts the meter. The first apply
takes about 15 minutes, most of it RDS and CloudFront. If your account already has a GitHub OIDC
provider, set `create_github_oidc_provider = false` first.

After it, confirm the subscription in the email SNS sends (alarms are silent until you do), then
publish the repository variables:

```powershell
terraform output -json github_variables
```

In the GitHub repository, add each of those (`AWS_REGION`, `AWS_DEPLOY_ROLE_ARN`, `PREFIX`,
`FRONTEND_BUCKET`, `CLOUDFRONT_DISTRIBUTION_ID`, `APP_URL`) under Settings, Secrets and variables,
Actions, **Variables**. Then create the environment **dev** (Settings, Environments) and add yourself as
a required reviewer. The deploy workflow is skipped while `AWS_DEPLOY_ROLE_ARN` is unset, and once it
is set every run waits for your approval.

The services exist now but have nothing to run: the first deployment puts the images there.

### 4. The first deployment

Actions, Deploy, Run workflow, with **Also load the demo accounts** ticked, then approve it. It takes
about ten minutes. Afterwards the app is at `APP_URL` (a `*.cloudfront.net` address). The demo
password is not the public one; read it with:

```powershell
aws secretsmanager get-secret-value --secret-id reliefgrid-dev/demo-password --query SecretString --output text
```

## Deploy

Every push to `main` starts the Deploy workflow, and it waits for the reviewer. After approval it:

1. builds the backend image once and pushes it to both ECR repositories, tagged with the git commit
   (tags are immutable, so a re-run reuses the image already there);
2. registers a new task definition revision for the migration, API, worker and sweeper, identical to
   the newest one except for the image (`infra/scripts/register-revision.sh`);
3. runs the migration as a one-off task and **stops if it fails**, before any new code runs;
4. points the API and worker services at the new revisions and waits for them to be stable (the
   deployment circuit breaker rolls back by itself if the new tasks never become healthy);
5. builds the frontend, syncs it to S3 (hashed files cached for a year, everything else not at all),
   and invalidates CloudFront;
6. checks `/readyz`, the home page and an app route through CloudFront.

The sweeper runs once a minute from an EventBridge schedule that uses the newest revision of its
family, so registering the revision is all it needs.

**Deploying from your own machine** (no GitHub variables, no `jq`): sign in, put the short-lived
credentials in the environment, and run the same six steps with

```powershell
python infra/scripts/deploy_local.py --seed
```

`--seed` also loads the demo data and is only for a fresh database. The script needs Docker, `pnpm`
and the Terraform outputs of `infra/envs/dev`. Two things learned on the first real run: Terraform's
AWS provider cannot read an `aws login` session directly, so export it with `aws configure
export-credentials --format process` first; and Docker's Windows credential store rejects ECR's
long token, so the script writes it to a temporary Docker config instead of using `docker login`.

Two things Terraform deliberately leaves alone after creating the services: the task definition a
service runs (CD owns that) and the desired count (the autoscaler owns that). If you change a task's
settings in Terraform (an environment variable, a size), `terraform apply` registers a new revision
but the running service keeps its old one **until the next deploy**.

## Roll back

Each deploy leaves the previous revision in place, so rolling back is pointing the service at it.

```powershell
$cluster = "reliefgrid-dev"
aws ecs list-task-definitions --family-prefix "$cluster-api" --sort DESC --max-items 5
aws ecs update-service --cluster $cluster --service "$cluster-api" --task-definition "reliefgrid-dev-api:<previous revision number>"
aws ecs wait services-stable --cluster $cluster --services "$cluster-api"
```

Do the same for `$cluster-worker`. The sweeper follows the newest revision, so to roll it back
register the old image again with `infra/scripts/register-revision.sh`.

A database migration is **not** undone by this. Migrations here are written to add rather than remove, so the old code
usually runs against the newer schema; if one does not, restore from the RDS automated backup (one day's
worth in dev) rather than editing the database by hand.

The frontend rolls back by re-running the deploy for the earlier commit, or by re-syncing that
commit's `dist` and invalidating CloudFront.

## Read the dead-letter queue

A message that fails five times moves to the dead-letter queue and the alarm `dlq-not-empty` emails
you. The worker reads that queue itself and records each message as failed, so the usual place to
look is the app: **Admin, Failed messages**, where you can see the error and retry the message.

To look at the queue itself (when the worker is down, say), without removing anything:

```powershell
$url = aws sqs get-queue-url --queue-name reliefgrid-dev-intake-dlq --query QueueUrl --output text
aws sqs get-queue-attributes --queue-url $url --attribute-names ApproximateNumberOfMessages
aws sqs receive-message --queue-url $url --max-number-of-messages 10 --visibility-timeout 0
```

`--visibility-timeout 0` puts each message straight back. Messages stay 14 days. The message body is
only the id of a row in `raw_messages`; the text and the error are in the database.

## Rotate a secret

All secrets are read when a task starts, so after changing one, restart the services that use it.

- **JWT, webhook or demo password:** replace the generated value and redeploy. Everyone is signed out.

  ```powershell
  cd infra\envs\dev
  terraform apply -replace="module.secrets.random_password.jwt"
  aws ecs update-service --cluster reliefgrid-dev --service reliefgrid-dev-api --force-new-deployment
  aws ecs update-service --cluster reliefgrid-dev --service reliefgrid-dev-worker --force-new-deployment
  ```

  The webhook secret is shared with whoever signs inbound messages, so tell them the new one first.
- **Database password:** `terraform apply -replace="module.secrets.random_password.db"` changes the
  password on the instance and in the URL secret together. Tasks that are running keep the old URL
  and fail to open new connections, so force a new deployment of the API and worker straight after.
- **Redis token:** the cache holds nothing that is not rebuilt, so replace the whole group:
  `terraform apply -replace="module.cache.aws_elasticache_replication_group.this"`, then redeploy.
- **LLM key:** only needed with a paid provider and `use_nat = true`. Put it in with
  `aws secretsmanager put-secret-value --secret-id reliefgrid-dev/llm-api-key --secret-string <key>`
  (Terraform ignores later changes to it), set `llm_provider = "anthropic"`, apply, redeploy.

There is no automatic rotation; it would need a Lambda per secret (ADR-028).

## Look at what is happening

- **Dashboard:** `terraform output dashboard_url`. Queue depth, age of the oldest message, workers
  and API tasks running, requests and 5xx, response time, database CPU.
- **Alarms** (email): dead-letter queue not empty; oldest message over five minutes; 5xx over 2 per
  cent of requests; database CPU over 80 per cent; no worker running while messages wait.
- **Logs:** CloudWatch log groups `/ecs/reliefgrid-dev/{api,worker,sweeper,migrate}`. Lines are JSON
  and carry the trace id that follows a message from intake to the worker.
- **A shell in a container** is not enabled. The database and cache are in private subnets with no
  public address, so reach them by running a one-off task, not from a laptop.

## Tear it down

```powershell
cd infra\envs\dev
terraform destroy
```

Everything in dev is set up to go cleanly: the S3 buckets and ECR repositories are emptied by
Terraform, secrets are deleted at once (no recovery window), and the database takes no final
snapshot. It takes about 10 minutes; the interface endpoints can hold a subnet for a few minutes
and `destroy` waits for them.

Then check nothing is left costing money:

```powershell
aws ecs list-clusters
aws rds describe-db-instances --query "DBInstances[].DBInstanceIdentifier"
aws elbv2 describe-load-balancers --query "LoadBalancers[].LoadBalancerName"
aws ec2 describe-nat-gateways --filter Name=state,Values=available
aws ec2 describe-vpc-endpoints --query "VpcEndpoints[].VpcEndpointId"
```

All of them should be empty. The budget and the state bucket cost close to nothing and stay; to remove
them too, destroy `envs\bootstrap` (first remove `prevent_destroy` from the bucket and empty it, since
it is versioned) and `envs\budget`.

## When it does not work

- **Services show 0 running tasks right after the first apply.** Expected: there is no image yet.
  Run the first deployment.
- **Tasks stop with "CannotPullContainerError".** No route to ECR. With `use_nat = false` that means an
  interface endpoint is missing or its security group; check `terraform output` for the VPC and the
  endpoints in the console.
- **Tasks stop at start with a secrets error.** The execution role cannot read a secret, or the secret
  has no value yet. Each service's list is in `infra/modules/compute/main.tf` (`local.services`).
- **The site loads but live updates do not.** WebSockets go through CloudFront to the load balancer. The
  load balancer's idle timeout is 3600 seconds; CloudFront and the network can still drop a quiet
  connection earlier. The app reconnects by itself, so a brief gap is normal.
- **Everyone is rate limited at once.** `CLIENT_ADDRESS_HEADER` is not reaching the API, so every
  visitor appears as CloudFront. Check the origin request policy on `/api/*` still includes
  CloudFront's own headers.
- **403 "Forbidden" from the load balancer address.** By design: it answers only requests that carry
  CloudFront's secret header.
