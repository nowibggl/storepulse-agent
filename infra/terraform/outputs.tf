output "cloud_run_service_url" {
  description = "HTTPS endpoint for the StorePulse AI ADK API server."
  value       = google_cloud_run_v2_service.storepulse_service.uri
}

output "runtime_service_account_email" {
  description = "Least-privilege service account attached to StorePulse AI."
  value       = google_service_account.storepulse_runtime.email
}

output "session_db_connection_name" {
  description = "Cloud SQL PostgreSQL instance connection name for ADK DatabaseSessionService."
  value       = google_sql_database_instance.session_store.connection_name
}

output "artifact_registry_repository" {
  description = "Artifact Registry repository URI for container builds."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.storepulse_repo.repository_id}"
}

output "secret_manager_ids" {
  description = "Secret Manager resource IDs provisioned for out-of-band secret population."
  value = {
    gemini_api_key = google_secret_manager_secret.gemini_api_key.id
    session_db_url = google_secret_manager_secret.session_db_url.id
  }
}
