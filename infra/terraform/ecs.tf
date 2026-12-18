locals {
  desired_count = var.paused ? 0 : 1
  capacity      = var.use_fargate_spot ? "FARGATE_SPOT" : "FARGATE"
}

resource "aws_ecs_cluster_capacity_providers" "main" {
  cluster_name       = aws_ecs_cluster.main.name
  capacity_providers = ["FARGATE", "FARGATE_SPOT"]
}

resource "aws_ecs_cluster" "main" {
  name = var.project

  setting {
    name  = "containerInsights"
    value = "disabled" # extra CloudWatch cost; Prometheus metrics cover the app
  }

  service_connect_defaults {
    namespace = aws_service_discovery_http_namespace.main.arn
  }
}

# ECS Service Connect: tasks reach each other as backend:8000 and
# agent-service:8001, the same names as in docker-compose, so the frontend's
# nginx.conf and the agent service's BACKEND_URL work unchanged.
resource "aws_service_discovery_http_namespace" "main" {
  name = var.project
}

resource "aws_cloudwatch_log_group" "svc" {
  for_each          = toset(local.images)
  name              = "/ecs/${var.project}/${each.key}"
  retention_in_days = 7
}

locals {
  image = { for k, r in aws_ecr_repository.app : k => "${r.repository_url}:${var.image_tag}" }

  log = { for k in local.images : k => {
    logDriver = "awslogs"
    options = {
      awslogs-group         = aws_cloudwatch_log_group.svc[k].name
      awslogs-region        = var.aws_region
      awslogs-stream-prefix = k
    }
  } }

  secret = { for k, p in aws_ssm_parameter.secret : k => { name = k, valueFrom = p.arn } }

  llm_env = [
    { name = "LLM_PROVIDER", value = "groq" },
    { name = "LANGSMITH_TRACING", value = "false" },
  ]
}

# --- backend ------------------------------------------------------------------

resource "aws_ecs_task_definition" "backend" {
  family                   = "${var.project}-backend"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256  # smallest Fargate size; uploads embed more slowly, questions are unaffected
  memory                   = 2048 # torch + the embedding model need about 1 GB; 2 GB is the most a 0.25 vCPU task allows
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.backend_task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([{
    name         = "backend"
    image        = local.image["backend"]
    essential    = true
    portMappings = [{ name = "backend", containerPort = 8000, protocol = "tcp", appProtocol = "http" }]
    environment = concat(local.llm_env, [
      { name = "QDRANT_URL", value = var.qdrant_url },
      { name = "S3_BUCKET", value = aws_s3_bucket.uploads.bucket },
      { name = "AWS_REGION", value = var.aws_region },
      { name = "UPLOAD_DIR", value = "/tmp/uploads" },
    ])
    secrets          = [for k in ["DATABASE_URL", "SECRET_KEY", "GROQ_API_KEY", "QDRANT_API_KEY"] : local.secret[k]]
    logConfiguration = local.log["backend"]
    healthCheck = {
      command     = ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)\""]
      interval    = 15
      timeout     = 5
      retries     = 5
      startPeriod = 120
    }
  }])
}

resource "aws_ecs_service" "backend" {
  name            = "backend"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.backend.arn
  desired_count   = local.desired_count

  capacity_provider_strategy {
    capacity_provider = local.capacity
    weight            = 1
  }
  enable_execute_command = true

  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.ecs.id]
    assign_public_ip = true # no NAT gateway; the security group blocks inbound traffic
  }

  service_connect_configuration {
    enabled = true
    service {
      port_name      = "backend"
      discovery_name = "backend"
      client_alias {
        port     = 8000
        dns_name = "backend"
      }
    }
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }


  depends_on = [aws_ecs_cluster_capacity_providers.main]
}

# --- agent service --------------------------------------------------------------

resource "aws_ecs_task_definition" "agent" {
  family                   = "${var.project}-agent-service"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.agent_task.arn

  container_definitions = jsonencode([{
    name         = "agent-service"
    image        = local.image["agent-service"]
    essential    = true
    portMappings = [{ name = "agent-service", containerPort = 8001, protocol = "tcp", appProtocol = "http" }]
    environment = concat(local.llm_env, [
      { name = "BACKEND_URL", value = "http://backend:8000" },
      { name = "WEB_SEARCH", value = "wikipedia" },
    ])
    secrets          = [for k in ["SECRET_KEY", "GROQ_API_KEY"] : local.secret[k]]
    logConfiguration = local.log["agent-service"]
  }])
}

resource "aws_ecs_service" "agent" {
  name            = "agent-service"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.agent.arn
  desired_count   = local.desired_count

  capacity_provider_strategy {
    capacity_provider = local.capacity
    weight            = 1
  }

  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.ecs.id]
    assign_public_ip = true
  }

  service_connect_configuration {
    enabled = true
    service {
      port_name      = "agent-service"
      discovery_name = "agent-service"
      client_alias {
        port     = 8001
        dns_name = "agent-service"
      }
    }
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }


  depends_on = [aws_ecs_cluster_capacity_providers.main]
}

# --- frontend (nginx: React build + /api proxy) -------------------------------

resource "aws_ecs_task_definition" "frontend" {
  family                   = "${var.project}-frontend"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.execution.arn

  container_definitions = jsonencode([{
    name             = "frontend"
    image            = local.image["frontend"]
    essential        = true
    portMappings     = [{ name = "frontend", containerPort = 80, protocol = "tcp", appProtocol = "http" }]
    logConfiguration = local.log["frontend"]
  }])
}

resource "aws_ecs_service" "frontend" {
  name            = "frontend"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.frontend.arn
  desired_count   = local.desired_count

  capacity_provider_strategy {
    capacity_provider = local.capacity
    weight            = 1
  }
  health_check_grace_period_seconds = var.paused ? null : 60

  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.ecs.id]
    assign_public_ip = true
  }

  # Client only: it calls backend and agent-service by name.
  service_connect_configuration {
    enabled = true
  }

  dynamic "load_balancer" {
    for_each = var.paused ? [] : [1]
    content {
      target_group_arn = aws_lb_target_group.frontend[0].arn
      container_name   = "frontend"
      container_port   = 80
    }
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  # Start after the backend so nginx can resolve backend:8000.
  depends_on = [aws_ecs_service.backend, aws_ecs_service.agent, aws_lb_listener.http, aws_ecs_cluster_capacity_providers.main]

}
