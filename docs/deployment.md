# Deployment guide

Two ways to run the platform: Docker Compose on one machine, or AWS with Terraform and GitHub Actions.

## 1. Docker Compose (local or a single VM)

```bash
cp .env.example .env
# Set POSTGRES_PASSWORD, SECRET_KEY and GROQ_API_KEY (free key: https://console.groq.com/keys)
docker compose up --build                       # app on http://localhost:3000
docker compose exec backend python -m app.scripts.create_admin you@example.com
```

Optional profiles, combinable:

| Profile | Adds | Command |
|---|---|---|
| `monitoring` | Prometheus (:9090), Grafana (:3001, user `admin`, password `GRAFANA_ADMIN_PASSWORD`) | `docker compose --profile monitoring up` |
| `local-llm` | Ollama (:11434). Set `LLM_PROVIDER=ollama`, then `docker compose exec ollama ollama pull llama3.2:3b` | `docker compose --profile local-llm up` |
| `llamaindex` | rag-service (:8002) for the framework comparison | `docker compose --profile llamaindex up` |

`docker compose up` also applies `docker-compose.override.yml` (source mounts and hot reload for the backend and agent service). For a production-like run: `docker compose -f docker-compose.yml up --build`.

## 2. AWS

![AWS deployment](images/aws-deployment.png)

### What Terraform creates (`infra/terraform/`)

Sized to make $100 of AWS credit last: every task is the smallest Fargate size, the database is the smallest RDS class, tasks run on Fargate Spot, and one switch (`paused`) turns the expensive parts off.

| Resource | Details |
|---|---|
| VPC | 2 public subnets (load balancer, Fargate tasks), 2 private subnets (database). No NAT gateway (about $33/month); tasks get public IPs and security groups only let the load balancer in. |
| ECS Fargate on Spot | `frontend`, `agent-service` (0.25 vCPU, 0.5 GB each) and `backend` (0.25 vCPU, 2 GB for torch and the embedding model). Service Connect gives them the same names as in compose (`backend:8000`, `agent-service:8001`). Circuit breaker with rollback. Set `use_fargate_spot = false` for regular Fargate. |
| Application Load Balancer | HTTP, or HTTPS with `certificate_arn`; 300 s idle timeout for streamed answers. Removed while paused. |
| RDS PostgreSQL 16 | `db.t4g.micro` (smallest), 20 GB gp3 (smallest), encrypted, private, 1-day backups. Stopped while paused. |
| S3 | Private, encrypted, versioned bucket with a copy of every upload. |
| ECR | One repository per image, last 3 images kept. |
| SSM Parameter Store | `DATABASE_URL`, `SECRET_KEY` (generated), `GROQ_API_KEY`, `QDRANT_API_KEY` as SecureStrings, injected at start. |
| CloudWatch | Logs kept 7 days; alarms for 5xx errors, no healthy web task and database CPU, emailed through SNS. |
| AWS Budgets | Emails at 80% (forecast) and 100% (actual) of `monthly_budget_usd`, default **$80**. It counts usage *before* credits, so it warns while your credit is being spent instead of showing $0. |
| IAM + GitHub OIDC | A deploy role only `main` of your repository can assume; no AWS keys in GitHub. |

Vectors live in a **Qdrant Cloud free cluster** (1 GB) and the LLM is **Groq's free tier**, so neither costs anything. The LlamaIndex rag-service and Ollama are not deployed.

### What it costs

us-east-1 on-demand prices from the AWS Price List API (December 2026). Fargate Spot prices move with demand; the estimate assumes about 65% off, and AWS quotes "up to 70%".

| Item | Price | Running, per month |
|---|---|---|
| Fargate tasks (0.75 vCPU, 3 GB in total) | $0.04048 per vCPU-hour, $0.004445 per GB-hour | **≈ $11 on Spot** ($31.90 regular) |
| Public IPv4 addresses (3 tasks + 2 for the load balancer) | $0.005 per address-hour | $18.25 |
| Application Load Balancer | $0.0225 per hour + about $1 of capacity units at demo traffic | ≈ $17.40 |
| RDS db.t4g.micro | $0.016 per hour | $11.68 |
| RDS storage, 20 GB gp3 | $0.115 per GB-month | $2.30 |
| Logs, ECR, S3, SSM, alarms | | ≈ $1 |

| How you run it | Per month | $100 lasts |
|---|---|---|
| Always on, Fargate Spot (default) | **≈ $62** | about 7 weeks |
| Always on, regular Fargate | ≈ $83 | about 5 weeks |
| Paused (`paused = true`) | **≈ $3** (database storage, images, logs) | years |
| On only when you need it, e.g. 10 hours a week | ≈ $3 + $0.08 per running hour ≈ **$7** | over a year |

The public IP addresses and the load balancer cost more than the containers. That's why pausing removes the load balancer rather than only scaling to zero. Keeping it would leave about $24 a month of fixed cost.

### Pause and resume

```bash
infra/scripts/pause.sh     # = terraform apply -var paused=true
infra/scripts/resume.sh    # = terraform apply -var paused=false; prints the new app URL
```

Pausing scales every service to 0, deletes the load balancer and its alarms, and stops the database. AWS restarts a stopped database after 7 days, so while paused a daily EventBridge Scheduler job stops it again. Your data (database, uploads, vectors in Qdrant Cloud, images) is kept. Resuming takes about 10 minutes, and **the app URL changes** because the load balancer is new. To keep it paused between applies, put `paused = true` in `terraform.tfvars`.

Pushing to `main` while paused still builds and pushes the images; the services stay at 0 tasks until you resume.

Spot tasks can be stopped by AWS with two minutes' notice; ECS then starts a replacement, so expect an occasional minute of downtime. For an interview demo you can switch to `use_fargate_spot = false` for the day.

If your account is on the AWS **Free plan** (the credit-based plan for accounts opened since July 2025), check that ECS, RDS and Elastic Load Balancing are available on it before applying; some services need the Paid plan.

### Steps

1. **Prerequisites:** AWS CLI v2 signed in to your account, Terraform ≥ 1.10, the Session Manager plugin (for step 6), a Groq API key, and a free Qdrant Cloud cluster (URL and API key).
2. **Configure:**
   ```bash
   cd infra/terraform
   cp terraform.tfvars.example terraform.tfvars   # git-ignored; fill it in
   terraform init
   terraform apply
   ```
   Confirm the SNS subscription email that arrives.
3. **Connect GitHub:** in the repository's Settings → Secrets and variables → Actions → **Variables**, add `AWS_DEPLOY_ROLE_ARN` (`terraform output github_deploy_role_arn`), `AWS_REGION` and, if you changed it, `PROJECT`. Create an environment called `production` (add required reviewers there if you want a manual approval before each deploy).
4. **First deploy:** push to `main`. CI runs; when it passes, `.github/workflows/deploy.yml` builds the three images, pushes them to ECR as `:<git sha>` and `:latest`, and rolls the services one at a time, waiting until each is stable. Or run the workflow by hand from the Actions tab.
5. **Open the app:** `terraform output app_url`.
6. **Create the first admin:** run the command in `terraform output create_first_admin`.

### Day-2 operations

- **Logs:** CloudWatch → Log groups → `/ecs/enterprise-ai/<service>`, or `aws logs tail /ecs/enterprise-ai/backend --follow`.
- **Roll back:** the circuit breaker rolls back a failing deployment automatically. To go back to an older build, re-run the deploy workflow on that commit.
- **Pause to save money:** `infra/scripts/pause.sh` (see above). Don't scale services by hand in the console: the next `terraform apply` sets them back.
- **Migrations** run automatically: the backend container runs `alembic upgrade head` before starting.
- **Tear down:** `terraform destroy`. With `db_deletion_protection = false` (the default) this also deletes the database and the uploads bucket.

### Known limits

- Without `certificate_arn` the site is plain HTTP. Use a domain with an ACM certificate for anything beyond a demo.
- Terraform state is local by default. Uncomment the S3 backend in `versions.tf` before more than one person or CI runs Terraform.
- The deploy pipeline has never run against a real AWS account from this repository. `terraform validate` passes, `terraform test` plans the running, paused and on-demand setups against a mocked AWS provider, and the workflows pass `actionlint`.
- The backend runs on 0.25 vCPU, so embedding a large upload is slower than on a laptop; answering questions is not affected much. Raise the backend `cpu` in `ecs.tf` to 512 (about $7.40 a month more on regular Fargate, under $3 on Spot) if uploads feel slow.
