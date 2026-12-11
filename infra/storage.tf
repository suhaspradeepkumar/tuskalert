# ---------- S3: where camera traps upload photos ----------

resource "aws_s3_bucket" "images" {
  bucket        = "${local.name}-images-${local.account_id}"
  force_destroy = true # lets `terraform destroy` remove a bucket with photos in it (demo project)
}

resource "aws_s3_bucket_public_access_block" "images" {
  bucket                  = aws_s3_bucket.images.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "images" {
  bucket = aws_s3_bucket.images.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "images" {
  bucket = aws_s3_bucket.images.id
  rule {
    id     = "expire-old-photos"
    status = "Enabled"
    filter {
      prefix = "uploads/"
    }
    expiration {
      days = var.image_retention_days
    }
  }
}

# Every new photo under uploads/ becomes a message on the queue.
resource "aws_s3_bucket_notification" "images" {
  bucket = aws_s3_bucket.images.id

  queue {
    queue_arn     = aws_sqs_queue.jobs.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "uploads/"
  }

  depends_on = [aws_sqs_queue_policy.jobs]
}

# ---------- DynamoDB: one item per processed photo ----------

resource "aws_dynamodb_table" "sightings" {
  name         = "${local.name}-sightings"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "image_key"

  attribute {
    name = "image_key"
    type = "S"
  }

  server_side_encryption {
    enabled = true
  }
}
