# ---------- Container registry ----------

resource "aws_ecr_repository" "worker" {
  name                 = "${local.name}-worker"
  image_tag_mutability = "MUTABLE" # CI pushes :latest plus an immutable :<git sha> tag
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "worker" {
  repository = aws_ecr_repository.worker.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 10 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 10 }
      action       = { type = "expire" }
    }]
  })
}

# ---------- Networking: default VPC, public IP, no NAT gateway (saves ~$30+/month) ----------

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

resource "aws_security_group" "worker" {
  name        = "${local.name}-worker"
  description = "Worker has no inbound ports; outbound HTTPS only (AWS APIs, Telegram)"
  vpc_id      = data.aws_vpc.default.id

  egress {
    description = "HTTPS out"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# ---------- ECS cluster, task, service ----------

resource "aws_ecs_cluster" "main" {
  name = local.name

  setting {
    name  = "containerInsights"
    value = "enabled" # gives the RunningTaskCount metric for the dashboard
  }
}

resource "aws_cloudwatch_log_group" "worker" {
  name              = "/ecs/${local.name}-worker"
  retention_in_days = 14
}

resource "aws_ecs_task_definition" "worker" {
  family                   = "${local.name}-worker"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.task_cpu
  memory                   = var.task_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([{
    name      = "worker"
    image     = "${aws_ecr_repository.worker.repository_url}:latest"
    essential = true
    environment = [
      { name = "QUEUE_URL", value = aws_sqs_queue.jobs.id },
      { name = "TABLE_NAME", value = aws_dynamodb_table.sightings.name },
      { name = "AWS_REGION", value = var.region },
      { name = "DETECTOR", value = "megadetector" }
    ]
    secrets = [
      { name = "TELEGRAM_BOT_TOKEN", valueFrom = "arn:aws:ssm:${var.region}:${local.account_id}:parameter/${local.name}/telegram_bot_token" },
      { name = "TELEGRAM_CHAT_ID", valueFrom = "arn:aws:ssm:${var.region}:${local.account_id}:parameter/${local.name}/telegram_chat_id" }
    ]
    stopTimeout = 120 # time to finish the photo in hand after SIGTERM
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.worker.name
        "awslogs-region"        = var.region
        "awslogs-stream-prefix" = "worker"
      }
    }
  }])
}

resource "aws_ecs_service" "worker" {
  name            = "${local.name}-worker"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.worker.arn
  launch_type     = "FARGATE"
  desired_count   = 0 # starts at zero; autoscaling.tf adds workers when photos arrive

  network_configuration {
    subnets          = data.aws_subnets.default.ids
    security_groups  = [aws_security_group.worker.id]
    assign_public_ip = true
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true # a broken release rolls back to the last working one
  }

  lifecycle {
    ignore_changes = [desired_count] # owned by autoscaling, not Terraform
  }
}
