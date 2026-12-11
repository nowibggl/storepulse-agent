variable "project_id" {
  description = "Google Cloud project ID for StorePulse AI synthetic retail deployment."
  type        = string
}

variable "region" {
  description = "Primary Google Cloud region (e.g., us-central1)."
  type        = string
  default     = "us-central1"
}

variable "environment" {
  description = "Deployment environment label (dev, staging, prod)."
  type        = string
  default     = "staging"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod."
  }
}

variable "service_name" {
  description = "Cloud Run service name for the StorePulse AI ADK API server."
  type        = string
  default     = "storepulse-ai-agent"
}

variable "container_image" {
  description = "Artifact Registry image URI built from the root Dockerfile."
  type        = string
  default     = "us-central1-docker.pkg.dev/REPLACE_PROJECT/storepulse-repo/storepulse-agent:latest"
}

variable "flash_model" {
  description = "Fast Gemini Flash model used for routing, parallel signal fetching, and compaction."
  type        = string
  default     = "gemini-2.5-flash"
}

variable "pro_model" {
  description = "High-reasoning Gemini Pro model used for multi-signal root-cause and turnaround planning."
  type        = string
  default     = "gemini-2.5-pro"
}

variable "enable_cloud_dlp" {
  description = "Enable Google Cloud Sensitive Data Protection (DLP) API PII scrubbing."
  type        = bool
  default     = true
}

variable "enable_model_armor" {
  description = "Enable Google Cloud Model Armor prompt and response screening."
  type        = bool
  default     = true
}
