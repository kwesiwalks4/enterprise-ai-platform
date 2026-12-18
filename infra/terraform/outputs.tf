output "app_url" {
  value = var.paused ? "paused (set paused = false and apply to resume)" : "${local.https ? "https" : "http"}://${aws_lb.main[0].dns_name}"
}

output "ecr_repositories" {
  value = { for k, r in aws_ecr_repository.app : k => r.repository_url }
}

output "github_deploy_role_arn" {
  description = "Put this in the GitHub repository variable AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.github_deploy.arn
}

output "cluster" {
  value = aws_ecs_cluster.main.name
}

output "uploads_bucket" {
  value = aws_s3_bucket.uploads.bucket
}

output "create_first_admin" {
  description = "Run once after the first deploy (needs the Session Manager plugin)."
  value       = "aws ecs execute-command --cluster ${aws_ecs_cluster.main.name} --task $(aws ecs list-tasks --cluster ${aws_ecs_cluster.main.name} --service-name backend --query 'taskArns[0]' --output text) --container backend --interactive --command 'python -m app.scripts.create_admin you@example.com'"
}
