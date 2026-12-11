# StorePulse AI — Every Signal. One Clear Next Move.

> **Synthetic Demonstration Notice:** This repository is a **100% synthetic retail operations reference architecture** built for a fictional chain (**NorthStar Retail**). All stores, shipments, metrics, playbooks, and associate placeholders are fabricated. It contains zero proprietary, production, or customer code, data, URLs, or credentials.

## Problem & Solution

Retail Store Directors and District Managers start every morning hunting across five or more fragmented dashboards—POS sales, margin & shrink ledgers, inbound freight trackers, workforce scheduling rosters, curbside fulfillment queues, and food-safety compliance logs. Single-metric BI alerts fire red numbers without explaining **why** a metric moved or what controllable intervention moves P&L within the next 24–72 hours.

**StorePulse AI** is a production-grade multi-agent solution built with **Google Agent Development Kit (ADK)** that turns fragmented telemetry into verified, human-governed Decision Loops (**Signals → Multi-Signal Root Cause → Next-Best Action**):

- **What's Good · Reinforce:** Highlights verified wins beating district benchmarks (e.g., produce shrink pacing 120 bps ahead of peers after morning culling routine `PB-FRESH-01`) so directors recognize leads before addressing gaps.
- **What's Not · Multi-Signal Root Cause:** Correlates cross-system telemetry on **Gemini Pro** to diagnose true root causes and filter single-dashboard false alarms (e.g., ruling out a curbside staging bottleneck when staging load is 58%, and tracing the projected 11.4m peak wait to delayed cold-chain dairy freight `FRT-8821` + 2 unfilled afternoon picker shifts).
- **Recommended Next-Best Actions:** Grounds 1–3 concrete actions in retrieved SOP playbooks (`PB-*`) with strict **Row-Level Security (RLS)**, **Cloud Model Armor + DLP PII redaction**, and **Human-in-the-Loop (HITL)** confirmation stops before mutating schedules, dock priorities, or district turnaround plans.

---

## Multi-Agent Architecture

```mermaid
flowchart TD
    U["Store Director / District Manager"] --> G["App Guardrail & Telemetry Plugins<br/>(Model Armor · RLS · Intent/Outcome · OTel · DLP)"]
    G --> C["StorePulse Coordinator (LlmAgent · gemini-2.5-flash)<br/>+ preload_memory / load_memory"]

    C -->|"Single-Store Pulse"| SEQ["store_pulse_pipeline (SequentialAgent)"]
    C -->|"Multi-Store Portfolio"| DM["district_turnaround_agent<br/>(LlmAgent · gemini-2.5-pro)"]
    C -->|"Approved Intervention"| ACT["action_execution_agent<br/>(LlmAgent · gemini-2.5-flash)"]

    subgraph SEQ_INNER ["Stage 1 -> Stage 2 -> Stage 3 Decision Loop"]
        PAR["parallel_signal_harvester (ParallelAgent · Flash)<br/>POS/Shrink · Freight/Curbside · Labor/Compliance"]
        DIAG["root_cause_diagnostician (LlmAgent · gemini-2.5-pro)<br/>Cross-Feed Correlation + Vector Playbook Search"]
        LOOP["brief_quality_loop (LoopAgent · max_iterations=2)<br/>action_brief_planner <-> self_eval_quality_critic (exit_loop)"]
        PAR --> DIAG --> LOOP
    end

    SEQ --> PAR
    ACT --> SAFE["Safe Draft: draft_department_lead_handoff_note"]
    ACT --> HITL["HITL Confirmation Gate (require_confirmation + request_confirmation)<br/>execute_labor_shift_reassignment · prioritize_inbound_freight_unload · publish_store_turnaround_plan"]

    G -.->|"After Run (Non-Blocking asyncio.create_task)"| MEM["AsyncMemoryConsolidator (PII-Scrubbed)<br/>VertexAiMemoryBankService / Persistent SQLite"]
    G -.->|"Sliding Window + Token Threshold"| COMP["EventsCompactionConfig + ContextCacheConfig"]
```

---

## AgentOps Code Review Matrix (95-Point Evidence Map)

| Category | Criteria | Implementation Evidence |
| --- | --- | --- |
| **1. Tool & Interface Design** | **Comprehensive Tool Docstrings** | Every tool in [`storepulse_agent/tools/signals.py`](storepulse_agent/tools/signals.py), [`playbooks.py`](storepulse_agent/tools/playbooks.py), and [`hitl_actions.py`](storepulse_agent/tools/hitl_actions.py) carries full Google-style docstrings documenting purpose, RLS scope, parameters, and return schemas. |
| | **Descriptive Naming** | Hyper-specific verb-noun tools (`fetch_store_pos_sales_snapshot`, `fetch_inbound_freight_manifest`, `execute_labor_shift_reassignment`, `prioritize_inbound_freight_unload`, `publish_store_turnaround_plan`). |
| | **Explicit JSON Schemas** | Strict Pydantic v2 `BaseModel` schemas (`extra="forbid"`, regex patterns, bounds, JSON Schema export) in [`storepulse_agent/schemas.py`](storepulse_agent/schemas.py). |
| | **Guided Error Handling** | Every tool catches validation, RLS, conflict, and missing-resource failures and returns `GuidedToolError` with `error_code`, `recovery_instructions`, and `valid_examples`. |
| **2. Context & Memory** | **Robust System Instructions** | Explicit multi-section agent constitutions (persona, causal rules, RLS boundaries, anti-hallucination, HITL rules) in [`storepulse_agent/prompts.py`](storepulse_agent/prompts.py). |
| | **History Compaction** | ADK `EventsCompactionConfig` (sliding window + token threshold) with custom `PiiSafeLlmEventSummarizer` + `ContextCacheConfig` in [`storepulse_agent/memory/compaction.py`](storepulse_agent/memory/compaction.py). |
| | **Persistent Session State** | `DatabaseSessionService` (SQLite / Cloud SQL PostgreSQL) + `VertexAiSessionService` in [`storepulse_agent/memory/session_store.py`](storepulse_agent/memory/session_store.py), plus persistent SQLite vector store & Vertex AI Search retriever in [`storepulse_agent/memory/vector_store.py`](storepulse_agent/memory/vector_store.py). |
| | **Async Memory Operations** | Non-blocking `asyncio.create_task` memory consolidation (`AsyncMemoryConsolidationPlugin`) writing PII-scrubbed lessons to `VertexAiMemoryBankService` / SQLite in [`storepulse_agent/memory/async_consolidator.py`](storepulse_agent/memory/async_consolidator.py). |
| **3. Orchestration & Logic** | **Multi-Agent Patterns** | Coordinator (`LlmAgent`), `SequentialAgent`, `ParallelAgent`, and `LoopAgent` composed across [`storepulse_agent/agent.py`](storepulse_agent/agent.py) and [`storepulse_agent/agents/`](storepulse_agent/agents/). |
| | **Strategic Model Routing** | Tiered Flash vs. Pro routing + dynamic complexity escalation (`ModelRouter`) in [`storepulse_agent/config/model_router.py`](storepulse_agent/config/model_router.py). |
| | **Guardrails & Policy Plugins** | `StorePulsePolicyGuardrailPlugin` (`BasePlugin`) integrating Cloud Model Armor (`model_armor.py`), Store/District RLS (`rls_policy.py`), output PII scrubbing, and `self_eval_quality_critic` (`LoopAgent`). |
| | **Human-in-the-Loop Hooks** | ADK `FunctionTool(..., require_confirmation=True)`, `tool_context.request_confirmation(...)`, `ResumabilityConfig(is_resumable=True)`, and approval/rejection handling in [`storepulse_agent/tools/hitl_actions.py`](storepulse_agent/tools/hitl_actions.py). |
| **4. Observability & Tracing** | **Structured JSON Logging** | `structlog` JSON renderer (Cloud Logging compatible) with zero bare `print()` calls in [`storepulse_agent/observability/logging.py`](storepulse_agent/observability/logging.py). |
| | **Intent vs. Outcome Capture** | `IntentOutcomeObservabilityPlugin` logging `tool_execution_intent` before execution and `tool_execution_outcome` (with latency & `intent_matched_outcome`) after in [`storepulse_agent/observability/telemetry_plugin.py`](storepulse_agent/observability/telemetry_plugin.py). |
| | **Distributed Tracing** | OpenTelemetry SDK + Cloud Trace / OTLP / Console exporters injecting W3C `trace_id`/`span_id` across spans and logs in [`storepulse_agent/observability/tracing.py`](storepulse_agent/observability/tracing.py). |
| | **PII Redaction** | Google Cloud Sensitive Data Protection (Cloud DLP) + deterministic local scrubber wired into logging, tool outputs, compaction, and async memory in [`storepulse_agent/observability/pii_redactor.py`](storepulse_agent/observability/pii_redactor.py). |
| **5. Infrastructure & CI/CD** | **Automated Evaluation Suites** | ADK `EvalSet` golden datasets (`evals/*.test.json`, `evals/test_config.json`), `AgentEvaluator` tests, deterministic offline CI golden evals, and unit/security tests in [`tests/`](tests/) + [`.github/workflows/ci.yml`](.github/workflows/ci.yml). |
| | **Infrastructure as Code** | Modular Terraform (`infra/terraform/`) provisioning GCP APIs, least-privilege IAM, Secret Manager, Cloud SQL, Artifact Registry, GCS, and Cloud Run, plus `adk deploy` & `agent-starter-pack` scripts in [`scripts/`](scripts/). |
| | **Secure Secret Management** | Zero hardcoded credentials; `SecretManagerProvider` in [`storepulse_agent/config/secrets.py`](storepulse_agent/config/secrets.py), Cloud Run Secret Manager injection, `.env.example`, and automated secret hygiene test. |

---

## Quick Start

### 1. Install Dependencies
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

### 2. Run the Deterministic Walkthrough (No API Key Required)
Exercises the real synthetic SQLite operational store, vector playbook search, Flash/Pro router, RLS & Model Armor guardrails, PII redaction, Intent vs. Outcome JSON logs, OTel trace IDs, HITL pause/approval, and async memory consolidation:
```bash
python3 scripts/run_demo.py --mode simulate --auto-approve
```

### 3. Run Locally with Google ADK CLI (Live Gemini)
Set `GOOGLE_API_KEY` in `.env` (or configure Vertex AI ADC with `GOOGLE_GENAI_USE_VERTEXAI=TRUE`):
```bash
adk web --port 8000          # Interactive ADK Developer UI
adk run storepulse_agent     # Terminal chat session
```

### 4. Run Tests & Golden Evaluation Suites
```bash
ruff check storepulse_agent tests scripts
pytest -m "not integration" -v

# Live ADK Evaluation against golden datasets (requires Gemini / Vertex AI credentials):
adk eval storepulse_agent evals/store_pulse.test.json --config_file_path=evals/test_config.json
adk eval storepulse_agent evals/district_turnaround.test.json --config_file_path=evals/test_config.json
```

### 5. Provision Infrastructure & Deploy to Google Cloud
```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
terraform init && terraform plan && terraform apply

# Deploy via official ADK CLI (Vertex AI Agent Engine or Cloud Run)
export GOOGLE_CLOUD_PROJECT="your-gcp-project-id"
bash scripts/deploy_agent_engine.sh agent_engine
# or: bash scripts/deploy_agent_engine.sh cloud_run
```

---

## Documentation
- [Deep-Dive Technical Architecture](docs/ARCHITECTURE.md)
- [YouTube Demo & Architecture Walkthrough Script](docs/YOUTUBE_WALKTHROUGH_SCRIPT.md)
