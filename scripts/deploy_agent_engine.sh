#!/usr/bin/env bash
# Deploy StorePulse AI to Vertex AI Agent Engine or Cloud Run using the official ADK CLI.
# Prerequisites:
#   - gcloud auth application-default login
#   - GOOGLE_CLOUD_PROJECT and GOOGLE_CLOUD_LOCATION exported
#   - Terraform infrastructure provisioned via `infra/terraform/`

set -euo pipefail

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:?Set GOOGLE_CLOUD_PROJECT before deploying}"
REGION="${GOOGLE_CLOUD_LOCATION:-us-central1}"
STAGING_BUCKET="${STOREPULSE_STAGING_BUCKET:-gs://${PROJECT_ID}-storepulse-artifacts-staging}"
TARGET="${1:-agent_engine}"

if [[ "${TARGET}" == "agent_engine" ]]; then
  echo "Deploying StorePulse AI to Vertex AI Agent Engine (${PROJECT_ID}/${REGION})..."
  adk deploy agent_engine \
    --project="${PROJECT_ID}" \
    --region="${REGION}" \
    --staging_bucket="${STAGING_BUCKET}" \
    --display_name="StorePulse AI Retail Operations Advisor" \
    storepulse_agent
elif [[ "${TARGET}" == "cloud_run" ]]; then
  echo "Deploying StorePulse AI to Cloud Run (${PROJECT_ID}/${REGION})..."
  adk deploy cloud_run \
    --project="${PROJECT_ID}" \
    --region="${REGION}" \
    --service_name="storepulse-ai-agent" \
    --with_ui \
    storepulse_agent
else
  echo "Usage: $0 [agent_engine|cloud_run]" >&2
  exit 1
fi
