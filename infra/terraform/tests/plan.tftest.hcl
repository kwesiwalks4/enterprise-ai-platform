# Offline plan tests: `terraform test` with a mocked AWS provider, so no
# account or credentials are needed (CI runs these).

mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-1a", "us-east-1b", "us-east-1c"] }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
  mock_resource "aws_db_instance" {
    defaults = {
      address = "db.example.internal"
      arn     = "arn:aws:rds:us-east-1:123456789012:db:enterprise-ai-db"
    }
  }
  mock_resource "aws_lb" {
    defaults = {
      arn        = "arn:aws:elasticloadbalancing:us-east-1:123456789012:loadbalancer/app/enterprise-ai/abc"
      arn_suffix = "app/enterprise-ai/abc"
      dns_name   = "enterprise-ai-123.us-east-1.elb.amazonaws.com"
    }
  }
  mock_resource "aws_lb_target_group" {
    defaults = {
      arn        = "arn:aws:elasticloadbalancing:us-east-1:123456789012:targetgroup/enterprise-ai-web/abc"
      arn_suffix = "targetgroup/enterprise-ai-web/abc"
    }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/mock" }
  }
  mock_resource "aws_ssm_parameter" {
    defaults = { arn = "arn:aws:ssm:us-east-1:123456789012:parameter/mock" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:123456789012:mock" }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
  }
}

mock_provider "random" {}

variables {
  groq_api_key   = "gsk_test"
  qdrant_url     = "https://example.cloud.qdrant.io:6333"
  qdrant_api_key = "test"
  alert_email    = "alerts@example.com"
  github_repo    = "someone/enterprise-ai-platform"
}

run "running_on_spot" {
  command = plan

  assert {
    condition     = aws_ecs_service.backend.desired_count == 1 && aws_ecs_service.frontend.desired_count == 1
    error_message = "Services should run one task each."
  }
  assert {
    condition     = one(aws_ecs_service.backend.capacity_provider_strategy).capacity_provider == "FARGATE_SPOT"
    error_message = "Fargate Spot should be the default."
  }
  assert {
    condition     = aws_ecs_task_definition.backend.cpu == "256" && aws_ecs_task_definition.agent.cpu == "256" && aws_ecs_task_definition.frontend.cpu == "256"
    error_message = "All tasks should use the smallest CPU size."
  }
  assert {
    condition     = length(aws_lb.main) == 1 && aws_rds_instance_state.postgres.state == "available"
    error_message = "Load balancer and database should be up."
  }
  assert {
    condition     = aws_budgets_budget.monthly.limit_amount == "80" && one(aws_budgets_budget.monthly.cost_types).include_credit == false
    error_message = "Budget should be $80 and count usage before credits."
  }
  assert {
    condition     = aws_db_instance.postgres.instance_class == "db.t4g.micro"
    error_message = "Database should be the smallest class."
  }
}

run "paused" {
  command = plan

  variables {
    paused = true
  }

  assert {
    condition     = aws_ecs_service.backend.desired_count == 0 && aws_ecs_service.agent.desired_count == 0 && aws_ecs_service.frontend.desired_count == 0
    error_message = "Paused: every service at 0."
  }
  assert {
    condition     = length(aws_lb.main) == 0 && length(aws_lb_listener.http) == 0 && length(aws_cloudwatch_metric_alarm.alb_5xx) == 0
    error_message = "Paused: no load balancer or its alarms."
  }
  assert {
    condition     = aws_rds_instance_state.postgres.state == "stopped" && length(aws_scheduler_schedule.keep_db_stopped) == 1
    error_message = "Paused: database stopped and kept stopped."
  }
  assert {
    condition     = output.app_url == "paused (set paused = false and apply to resume)"
    error_message = "Paused: app_url explains how to resume."
  }
}

run "on_demand" {
  command = plan

  variables {
    use_fargate_spot = false
  }

  assert {
    condition     = one(aws_ecs_service.agent.capacity_provider_strategy).capacity_provider == "FARGATE"
    error_message = "use_fargate_spot = false should use regular Fargate."
  }
}
