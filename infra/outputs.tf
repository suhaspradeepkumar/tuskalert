output "bucket" {
  value = aws_s3_bucket.images.bucket
}

output "queue_url" {
  value = aws_sqs_queue.jobs.id
}

output "dead_letter_queue_url" {
  value = aws_sqs_queue.dlq.id
}

output "table" {
  value = aws_dynamodb_table.sightings.name
}

output "ecr_repository_url" {
  value = aws_ecr_repository.worker.repository_url
}

output "ecs_cluster" {
  value = aws_ecs_cluster.main.name
}

output "ecs_service" {
  value = aws_ecs_service.worker.name
}

output "github_deploy_role_arn" {
  description = "Put this in GitHub: Settings > Secrets and variables > Actions > Variables > AWS_ROLE_ARN"
  value       = aws_iam_role.github_deploy.arn
}

output "dashboard_url" {
  value = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards:name=${aws_cloudwatch_dashboard.main.dashboard_name}"
}
