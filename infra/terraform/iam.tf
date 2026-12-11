resource "google_service_account" "storepulse_runtime" {
  account_id   = "${var.service_name}-sa"
  display_name = "StorePulse AI ADK Agent Runtime Service Account"
  description  = "Least-privilege runtime identity for StorePulse AI on Cloud Run / Agent Engine."
  depends_on   = [google_project_service.enabled_apis]
}

locals {
  runtime_iam_roles = toset([
    "roles/aiplatform.user",
    "roles/cloudsql.client",
    "roles/cloudtrace.agent",
    "roles/discoveryengine.viewer",
    "roles/dlp.user",
    "roles/logging.logWriter",
    "roles/modelarmor.user",
    "roles/secretmanager.secretAccessor",
  ])
}

resource "google_project_iam_member" "runtime_roles" {
  for_each = local.runtime_iam_roles
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.storepulse_runtime.email}"
}
