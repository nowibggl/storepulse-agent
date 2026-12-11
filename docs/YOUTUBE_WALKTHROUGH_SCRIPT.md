# StorePulse AI — YouTube Demo & Architecture Walkthrough Script

- **Actual Rendered Duration:** 4 minutes 35 seconds (1080p @ 30fps, English voiceover + synchronized WebVTT captions)
- **Audience:** Technical reviewers and AgentOps evaluators
- **Security Check:** 100% synthetic retailer (**NorthStar Retail**); zero proprietary, production, or customer code, names, URLs, or credentials.

---

## Scene-by-Scene Script & Shot List

### Scene 1 — Problem & Vision (0:00 – 0:33)
- **Visual:** Title slide & problem framing ("Every Signal. One Clear Next Move." — StorePulse AI for NorthStar Retail).
- **Narration:**
  > "Hi everyone! Today I'm walking through StorePulse AI, a multi-agent retail operations advisor built with Google's Agent Development Kit for a fictional chain called NorthStar Retail. Store directors and district managers start every morning hunting across five or more dashboards—POS sales, shrink, inbound freight, workforce shifts, and curbside pickup. Single-metric alerts flash red without explaining why. StorePulse AI correlates those signals into one clear brief: what's good, what's not, and your top next-best actions."

### Scene 2 — Multi-Agent ADK Architecture & Strategic Model Routing (0:33 – 1:12)
- **Visual:** Architecture diagram showing Coordinator (`gemini-2.5-flash`) routing to `SequentialAgent` (`ParallelAgent` 3-way harvester → `gemini-2.5-pro` Root-Cause Diagnostician → `LoopAgent` Action Planner + Self-Eval Critic), District Turnaround Specialist (`Pro`), and HITL Action Executor (`Flash`).
- **Narration:**
  > "Rather than a monolithic prompt, StorePulse composes proven ADK multi-agent patterns. A fast Gemini Flash coordinator routes store directors to a sequential decision-loop pipeline. Stage one runs a ParallelAgent that harvests six telemetry feeds simultaneously on Flash. Stage two escalates to Gemini Pro for multi-signal causal diagnosis and vector playbook lookup. Stage three runs a LoopAgent pairing an Action Brief Planner with an independent Self-Evaluation Critic that only exits once groundedness and privacy checks pass. District managers route directly to a Pro-tier cross-store turnaround specialist."

### Scene 3 — Tool & Interface Design Code Walkthrough (1:12 – 1:45)
- **Visual:** Code walkthrough highlighting `schemas.py` (strict Pydantic v2 JSON schemas, regex patterns) and `tools/signals.py` (descriptive tool names, Google-style docstrings, `GuidedToolError`).
- **Narration:**
  > "Every tool follows strict AgentOps interface discipline. Functions use specific verb-noun names like `fetch_inbound_freight_manifest` and `execute_labor_shift_reassignment`, backed by full docstrings and strict Pydantic v2 JSON schemas with forbidden extra fields and regex validators. When an input fails validation or hits a policy boundary, tools never crash—they return a structured `GuidedToolError` with explicit recovery instructions and valid examples so the model self-corrects cleanly."

### Scene 4 — Context, Compaction, Persistent Memory & Async Consolidation (1:45 – 2:23)
- **Visual:** Diagram + code snippets of `EventsCompactionConfig` (`PiiSafeLlmEventSummarizer`), `ContextCacheConfig`, `DatabaseSessionService` / `VertexAiSessionService`, SQLite vector store + Vertex AI Search, and `AsyncMemoryConsolidationPlugin`.
- **Narration:**
  > "To manage context and long-term memory at scale, each agent operates under an explicit constitution prompt, while the ADK App enables both sliding-window and token-threshold history compaction plus Gemini context caching. Sessions persist via `DatabaseSessionService` on Cloud SQL or `VertexAiSessionService`, and SOP playbooks are retrieved from a persistent vector store or Vertex AI Search. After each turn, a background `asyncio` task scrubs PII and consolidates operational lessons into `VertexAiMemoryBankService` without blocking the user interface."

### Scene 5 — Guardrails, RLS Policy Plugin & Human-in-the-Loop Gate (2:23 – 2:53)
- **Visual:** Code + flow of `StorePulsePolicyGuardrailPlugin` (Cloud Model Armor + Store/District RLS enforcement) and ADK `require_confirmation` / `request_confirmation` HITL stop.
- **Narration:**
  > "Security and delegation boundaries are enforced as code through an App-level ADK `BasePlugin`. Incoming prompts and outgoing responses pass through Google Cloud Model Armor with a deterministic local fallback. Before any tool runs, Row-Level Security verifies that a store director can only query their assigned store. And high-stakes actions—like flexing labor shifts or reprioritizing dock unloads—halt behind ADK's native `request_confirmation` Human-in-the-Loop gate until an authorized manager explicitly approves."

### Scene 6 — Observability, Intent vs. Outcome, OpenTelemetry & DLP PII Redaction (2:53 – 3:25)
- **Visual:** Real structured JSON telemetry showing `tool_execution_intent` vs `tool_execution_outcome`, OpenTelemetry `trace_id`/`span_id` waterfall, and Cloud DLP / regex redaction scrubbing associate emails, phones, and badge IDs.
- **Narration:**
  > "For full production observability, StorePulse emits Cloud Logging–compatible structured JSON via `structlog`—with zero bare print statements. Our telemetry plugin logs both the agent's intent before each tool call and the actual outcome and latency afterward, linked end-to-end by OpenTelemetry distributed tracing spans. Every log entry, tool note, and memory payload passes through Cloud DLP and local redaction so associate emails, phone numbers, and badge IDs are scrubbed before storage."

### Scene 7 — Live End-to-End Agent Demo (3:25 – 4:05)
- **Visual:** Captured terminal output of `python3 scripts/run_demo.py --mode simulate --auto-approve` showing STR-1042 morning brief (correlating delayed dairy freight `FRT-8821` + 2 open curbside shifts while ruling out staging bottleneck), RLS denial on `STR-1055`, HITL pause/approve execution, and PII-scrubbed async memory persistence.
- **Narration:**
  > "Here is StorePulse running end-to-end for store STR-1042. Notice how it opens with what's good—produce shrink beating district peers by 120 basis points—then rules out a false-alarm staging bottleneck because staging load is only 58 percent, and traces the afternoon curbside wait risk to delayed dairy freight plus two unfilled picker shifts. Next, we see Row-Level Security block an unauthorized cross-store query for STR-1055, Model Armor block a prompt injection, and the HITL gate pause our labor flex until the store director approves, logging an audited trace-linked change."

### Scene 8 — Automated Evals, Terraform IaC, Secret Manager & Closing (4:05 – 4:35)
- **Visual:** Passing test & golden eval output, Terraform module tree (`infra/terraform/`), Secret Manager integration, and 95-point AgentOps scorecard summary.
- **Narration:**
  > "Finally, the repository ships with automated unit tests, security hygiene checks verifying zero hardcoded keys, ADK golden evaluation datasets run in GitHub Actions, modular Terraform provisioning Cloud Run, Cloud SQL, Secret Manager, DLP, and Model Armor, plus ADK CLI and Agent Starter Pack deployment scripts. Thanks for watching—check out the public GitHub repo to try StorePulse AI locally in under a minute!"
