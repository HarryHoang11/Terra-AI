variable "project_id" {
  type        = string
  description = "Target Google Cloud Project ID (must be explicitly provided by project owner)."
}

variable "region" {
  type        = string
  description = "Google Cloud region for staging deployment."
  default     = "asia-southeast1"
}

variable "environment" {
  type        = string
  description = "Deployment lifecycle environment identifier."
  default     = "staging"
}

variable "db_tier" {
  type        = string
  description = "Cloud SQL machine tier (vCPU and RAM configuration)."
  default     = "db-custom-2-7680" # 2 vCPU, 7.68 GB RAM (500 max connections)
}

variable "container_image" {
  type        = string
  description = "Artifact Registry container image URI."
  default     = "asia-southeast1-docker.pkg.dev/PROJECT_ID/terra-trace-repo/terra-trace:staging-v0.1.0"
}

variable "min_scale" {
  type        = number
  description = "Minimum active Cloud Run instances (1 prevents cold start latency)."
  default     = 1
}

variable "max_scale" {
  type        = number
  description = "Maximum autoscale Cloud Run instances (bounded for cost safety)."
  default     = 10
}

variable "deletion_protection" {
  type        = bool
  description = "Enforce Cloud SQL deletion protection to safeguard persistent audit history."
  default     = true
}
