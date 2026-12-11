#!/usr/bin/env bash
# Enhance or scaffold production CI/CD & Terraform pipelines via Google Cloud Agent Starter Pack.
# Reference: https://github.com/GoogleCloudPlatform/agent-starter-pack

set -euo pipefail

echo "Verifying uvx / Agent Starter Pack CLI availability..."
if ! command -v uvx >/dev/null 2>&1; then
  echo "Install uv first: https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 1
fi

uvx agent-starter-pack enhance . \
  --adk \
  --deployment-target cloud_run \
  --cicd-runner github_actions \
  --session-type cloud_sql \
  --auto-approve
