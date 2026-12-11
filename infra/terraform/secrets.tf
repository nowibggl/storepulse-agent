# Secret Manager containers only — secret versions are injected out-of-band via
# `gcloud secrets versions add` so zero secret values ever enter Terraform state.

resource "google_secret_manager_secret" "gemini_api_key" {
  secret_id = "storepulse-gemini-api-key"

  replication {
    auto {}
  }

  labels = {
    app         = "storepulse-ai"
    environment = var.environment
  }

  depends_on = [google_project_service.enabled_apis]
}

resource "google_secret_manager_secret" "session_db_url" {
  secret_id = "storepulse-session-db-url"

  replication {
    auto {}
  }

  labels = {
    app         = "storepulse-ai"
    environment = var.environment
  }

  depends_on = [google_project_service.enabled_apis]
}
