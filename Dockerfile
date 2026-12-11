# Production container for StorePulse AI ADK API Server (Cloud Run / Vertex AI)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080

WORKDIR /app

# Create non-root runtime user
RUN groupadd -r storepulse && useradd -r -g storepulse storepulse

COPY pyproject.toml requirements.txt README.md ./
COPY storepulse_agent ./storepulse_agent
COPY evals ./evals
COPY scripts ./scripts

RUN pip install --upgrade pip && pip install .

RUN mkdir -p /app/data && chown -R storepulse:storepulse /app
USER storepulse

EXPOSE 8080

# Serves the ADK FastAPI server with persistent session database & OTel tracing
CMD ["sh", "-c", "adk api_server --host 0.0.0.0 --port ${PORT:-8080} ."]
