# ---------- Operations alarms -> email ----------

resource "aws_sns_topic" "ops" {
  name = "${local.name}-ops-alarms"
}

resource "aws_sns_topic_subscription" "ops_email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.ops.arn
  protocol  = "email"
  endpoint  = var.alert_email # AWS emails a confirmation link: click it
}

resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "${local.name}-dead-letter-queue"
  alarm_description   = "A photo failed 3 times and is parked in the dead-letter queue"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.dlq.name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
  ok_actions          = [aws_sns_topic.ops.arn]
}

resource "aws_cloudwatch_metric_alarm" "processing_errors" {
  alarm_name          = "${local.name}-processing-errors"
  alarm_description   = "Worker is failing to process photos"
  namespace           = "TuskAlert"
  metric_name         = "ProcessingErrors"
  dimensions          = { Service = "worker" }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 5
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
}

# ---------- Dashboard ----------

locals {
  q   = aws_sqs_queue.jobs.name
  dlq = aws_sqs_queue.dlq.name
}

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = local.name
  dashboard_body = jsonencode({
    widgets = [
      {
        type = "metric", x = 0, y = 0, width = 12, height = 6
        properties = {
          title   = "Photos waiting vs workers running"
          region  = var.region
          stat    = "Maximum"
          period  = 60
          metrics = [
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", local.q, { label = "Waiting in queue" }],
            ["ECS/ContainerInsights", "RunningTaskCount", "ClusterName", aws_ecs_cluster.main.name, "ServiceName", aws_ecs_service.worker.name, { label = "Workers running", yAxis = "right" }]
          ]
        }
      },
      {
        type = "metric", x = 12, y = 0, width = 12, height = 6
        properties = {
          title  = "Photos processed and alerts sent"
          region = var.region
          stat   = "Sum"
          period = 300
          metrics = [
            ["TuskAlert", "ImagesProcessed", "Service", "worker", { label = "Processed" }],
            ["TuskAlert", "AlertsSent", "Service", "worker", { label = "Alerts sent" }],
            ["TuskAlert", "ProcessingErrors", "Service", "worker", { label = "Errors" }]
          ]
        }
      },
      {
        type = "metric", x = 0, y = 6, width = 12, height = 6
        properties = {
          title  = "Time from upload to done (ms)"
          region = var.region
          period = 300
          metrics = [
            ["TuskAlert", "EndToEndLatency", "Service", "worker", { stat = "p50", label = "p50" }],
            ["TuskAlert", "EndToEndLatency", "Service", "worker", { stat = "p95", label = "p95" }],
            ["TuskAlert", "ProcessingTime", "Service", "worker", { stat = "Average", label = "Model + save, avg" }]
          ]
        }
      },
      {
        type = "metric", x = 12, y = 6, width = 12, height = 6
        properties = {
          title   = "Dead-letter queue (should be 0)"
          region  = var.region
          stat    = "Maximum"
          period  = 60
          metrics = [["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", local.dlq, { label = "Failed photos" }]]
        }
      }
    ]
  })
}
