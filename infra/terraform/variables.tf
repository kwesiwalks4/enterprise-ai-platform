variable "project" {
  description = "Name prefix for every resource."
  type        = string
  default     = "enterprise-ai"
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "groq_api_key" {
  description = "LLM key (Groq free plan). Stored in SSM Parameter Store, never in the task definition."
  type        = string
  sensitive   = true
}

variable "qdrant_url" {
  description = "Qdrant Cloud cluster URL (free 1 GB cluster), e.g. https://xyz.us-east-1-0.aws.cloud.qdrant.io:6333"
  type        = string
}

variable "qdrant_api_key" {
  type      = string
  sensitive = true
}

variable "alert_email" {
  description = "Receives budget and alarm emails (confirm the SNS subscription email)."
  type        = string
}

variable "monthly_budget_usd" {
  description = "Email alerts at 80% (forecast) and 100% (actual) of this. Counts usage before credits, so it warns while credits are being used up."
  type        = number
  default     = 80
}

variable "paused" {
  description = "true = scale every service to 0, remove the load balancer and stop the database. Only storage is billed (about $3/month). Set back to false to resume; the app URL changes."
  type        = bool
  default     = false
}

variable "use_fargate_spot" {
  description = "Run tasks on Fargate Spot (up to 70% cheaper; AWS can stop a task with 2 minutes' notice and ECS starts a new one). false = regular Fargate."
  type        = bool
  default     = true
}

variable "github_repo" {
  description = "owner/name of the GitHub repository allowed to deploy (OIDC, no stored AWS keys)."
  type        = string
}

variable "image_tag" {
  description = "Image tag the services run. CI pushes :latest and :<git sha>."
  type        = string
  default     = "latest"
}

variable "certificate_arn" {
  description = "Optional ACM certificate for HTTPS on the load balancer. Empty = HTTP only."
  type        = string
  default     = ""
}

variable "db_deletion_protection" {
  description = "Set true for anything you care about; false lets `terraform destroy` remove the database."
  type        = bool
  default     = false
}
