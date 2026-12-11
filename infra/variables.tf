variable "project" {
  description = "Name prefix for every resource."
  type        = string
  default     = "tuskalert"
}

variable "region" {
  description = "AWS region. ap-south-1 is Mumbai."
  type        = string
  default     = "ap-south-1"
}

variable "github_repo" {
  description = "Your GitHub repo as owner/name. Only this repo's main branch can deploy."
  type        = string
}

variable "alert_email" {
  description = "Email for operations alarms (dead-letter queue, errors). Leave empty to skip."
  type        = string
  default     = ""
}

variable "max_workers" {
  description = "Most worker tasks that can run at once."
  type        = number
  default     = 5
}

variable "task_cpu" {
  description = "Fargate CPU units per worker (1024 = 1 vCPU)."
  type        = number
  default     = 2048
}

variable "task_memory" {
  description = "Fargate memory per worker, in MiB."
  type        = number
  default     = 4096
}

variable "image_retention_days" {
  description = "Uploaded photos are deleted after this many days."
  type        = number
  default     = 30
}
