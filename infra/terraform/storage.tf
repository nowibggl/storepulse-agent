resource "google_artifact_registry_repository" "storepulse_repo" {
  location      = var.region
  repository_id = "storepulse-repo"
  description   = "Container images for StorePulse AI ADK multi-agent service."
  format        = "DOCKER"
  depends_on    = [google_project_service.enabled_apis]
}

resource "google_storage_bucket" "staging_and_eval_artifacts" {
  name                        = "${var.project_id}-storepulse-artifacts-${var.environment}"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = false

  versioning {
    enabled = true
  }

  depends_on = [google_project_service.enabled_apis]
}

resource "google_sql_database_instance" "session_store" {
  name                = "storepulse-sessions-${var.environment}"
  database_version    = "POSTGRES_16"
  region              = var.region
  deletion_protection = true

  settings {
    tier = "db-custom-1-3840"

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
    }

    insights_config {
      query_insights_enabled = true
    }
  }

  depends_on = [google_project_service.enabled_apis]
}

resource "google_sql_database" "adk_sessions" {
  name     = "storepulse_sessions"
  instance = google_sql_database_instance.session_store.name
}
