# --- PostgreSQL on RDS (db.t4g.micro is in the RDS free tier) ---------------

resource "random_password" "db" {
  length  = 32
  special = false
}

resource "aws_db_subnet_group" "main" {
  name       = "${var.project}-db"
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_instance" "postgres" {
  identifier                = "${var.project}-db"
  engine                    = "postgres"
  engine_version            = "16"
  instance_class            = "db.t4g.micro"
  allocated_storage         = 20
  storage_type              = "gp3"
  storage_encrypted         = true
  db_name                   = "enterprise_ai"
  username                  = "app"
  password                  = random_password.db.result
  db_subnet_group_name      = aws_db_subnet_group.main.name
  vpc_security_group_ids    = [aws_security_group.db.id]
  publicly_accessible       = false
  multi_az                  = false
  backup_retention_period   = 1
  deletion_protection       = var.db_deletion_protection
  skip_final_snapshot       = !var.db_deletion_protection
  final_snapshot_identifier = var.db_deletion_protection ? "${var.project}-db-final" : null
  apply_immediately         = true
}

# --- S3: durable copy of every uploaded file ----------------------------------

resource "aws_s3_bucket" "uploads" {
  bucket_prefix = "${var.project}-uploads-"
  force_destroy = !var.db_deletion_protection
}

resource "aws_s3_bucket_public_access_block" "uploads" {
  bucket                  = aws_s3_bucket.uploads.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "uploads" {
  bucket = aws_s3_bucket.uploads.id
  versioning_configuration {
    status = "Enabled"
  }
}

# --- secrets in SSM Parameter Store (standard parameters are free) ----------

resource "random_password" "jwt" {
  length  = 64
  special = false
}

locals {
  secrets = {
    DATABASE_URL   = "postgresql://app:${random_password.db.result}@${aws_db_instance.postgres.address}:5432/enterprise_ai"
    SECRET_KEY     = random_password.jwt.result
    GROQ_API_KEY   = var.groq_api_key
    QDRANT_API_KEY = var.qdrant_api_key
  }
}

resource "aws_ssm_parameter" "secret" {
  for_each = nonsensitive(toset(keys(local.secrets)))
  name     = "/${var.project}/${each.key}"
  type     = "SecureString"
  value    = local.secrets[each.key]
}

# --- pause: stop the database --------------------------------------------------

resource "aws_rds_instance_state" "postgres" {
  identifier = aws_db_instance.postgres.identifier
  state      = var.paused ? "stopped" : "available"
}

# AWS starts a stopped database again after 7 days. While paused, this
# schedule stops it once a day so it can't quietly start billing again.
resource "aws_iam_role" "rds_stopper" {
  count = var.paused ? 1 : 0
  name  = "${var.project}-rds-stopper"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "scheduler.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy" "rds_stopper" {
  count = var.paused ? 1 : 0
  name  = "stop-db"
  role  = aws_iam_role.rds_stopper[0].id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "rds:StopDBInstance", Resource = aws_db_instance.postgres.arn }]
  })
}

resource "aws_scheduler_schedule" "keep_db_stopped" {
  count               = var.paused ? 1 : 0
  name                = "${var.project}-keep-db-stopped"
  schedule_expression = "rate(1 day)"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:rds:stopDBInstance"
    role_arn = aws_iam_role.rds_stopper[0].arn
    input    = jsonencode({ DbInstanceIdentifier = aws_db_instance.postgres.identifier })

    retry_policy {
      maximum_retry_attempts = 0 # "already stopped" errors are expected
    }
  }
}
