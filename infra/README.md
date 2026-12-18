# infra

- [`terraform/`](terraform/): AWS deployment (VPC, ECS Fargate with Service Connect, ALB, RDS PostgreSQL, S3, ECR, SSM secrets, CloudWatch alarms, budget alert, GitHub OIDC deploy role). Guide: [docs/deployment.md](../docs/deployment.md).
- [`scripts/`](scripts/): `pause.sh` and `resume.sh` turn the AWS deployment off (about $3/month while paused) and on again.
- [`monitoring/`](monitoring/): Prometheus scrape config and Grafana provisioning (datasource + the "Enterprise AI Platform" dashboard), used by `docker compose --profile monitoring up`.

Check locally:

```bash
cd infra/terraform && terraform fmt -check && terraform init -backend=false && terraform validate && terraform test
docker run --rm --entrypoint promtool -v "$PWD/../monitoring:/m:ro" prom/prometheus:v3.17.0 check config /m/prometheus.yml
```
