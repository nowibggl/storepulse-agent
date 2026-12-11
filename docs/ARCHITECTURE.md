# StorePulse AI — Technical Architecture

## 1. Design Principles
1. **Action-First Decision Loops:** Every workflow begins with controllable 24–72 hour store or district interventions (labor flexing, cold-chain dock prioritization, compliance remediation, peer playbook replication) and works backward to the exact multi-feed signals required to verify root cause.
2. **Defense in Depth:** Security controls operate at three independent layers — `StorePulsePolicyGuardrailPlugin` (`before_model_callback`, `before_tool_callback`, `after_model_callback`), tool-level Pydantic v2 schema + RLS checks, and Cloud DLP/local PII scrubbing across logs, compaction, and memory.
3. **Cost & Latency Discipline:** Fast Flash tiers (`gemini-2.5-flash`) handle coordinator routing, parallel signal fetching, history compaction, self-eval critique, and structured tool execution. Pro tiers (`gemini-2.5-pro`) activate strictly for multi-signal causal diagnosis and multi-store district turnaround synthesis.
4. **Zero Blocking Side Effects:** Expensive long-term memory consolidation runs off the critical response path via `asyncio.create_task` in `AsyncMemoryConsolidationPlugin`.

## 2. Multi-Agent Execution Flow

### Flow A: Single-Store Daily Pulse (`store_pulse_pipeline`)
1. **Coordinator (`storepulse_coordinator`, Flash)** validates caller intent and routes to `store_pulse_pipeline` (`SequentialAgent`).
2. **Stage 1 — `parallel_signal_harvester` (`ParallelAgent`, Flash)** launches three concurrent fetchers writing to isolated session state keys:
   - `sales_and_shrink_fetcher` → `sales_shrink_signals`
   - `freight_and_fulfillment_fetcher` → `freight_fulfillment_signals`
   - `labor_and_compliance_fetcher` → `labor_compliance_signals`
3. **Stage 2 — `root_cause_diagnostician` (`LlmAgent`, Pro)** reads all three state keys, separates true causal chains from single-dashboard noise (e.g., staging utilization 58% rules out a staging bottleneck), and queries `retrieve_operational_playbooks` (Vertex AI Search / SQLite vector store).
4. **Stage 3 — `brief_quality_loop` (`LoopAgent`, max 2 iterations)** iterates between `action_brief_planner` and `self_eval_quality_critic`. Once quality ≥ 0.85 with zero privacy/RLS defects, the critic calls `exit_loop`.
5. **Post-Run Async Consolidation:** `AsyncMemoryConsolidationPlugin.after_run_callback` dispatches a background task scrubbing PII and persisting key takeaways to `VertexAiMemoryBankService` / SQLite.

### Flow B: District Portfolio Turnaround (`district_turnaround_agent`)
1. Verifies `user:role == "district_manager"` via RLS (`StorePulsePolicyGuardrailPlugin`).
2. Calls `fetch_district_store_benchmark_outliers` to rank stores and pair the lowest-performing outlier (`STR-1051`) with the top-performing peer (`STR-1048`).
3. Drills into the lagging store's freight, workforce, and compliance signals and retrieves matching peer playbooks (`PB-FRESH-01`, `PB-CURBSIDE-02`, `PB-COMPLIANCE-02`).

### Flow C: HITL-Gated Operational Execution (`action_execution_agent`)
- Non-destructive `draft_department_lead_handoff_note` returns an editable draft immediately.
- High-stakes mutations (`execute_labor_shift_reassignment`, `prioritize_inbound_freight_unload`, `publish_store_turnaround_plan`) are wrapped with ADK `FunctionTool(..., require_confirmation=True)` and invoke `tool_context.request_confirmation(...)`, pausing execution until an authorized manager explicitly confirms or declines.

## 3. Observability & Compliance Pipeline
- **Structured JSON Logging (`structlog`):** Emits Cloud Logging–formatted JSON containing `severity`, `timestamp`, `trace_id`, `span_id`, `agent_name`, and scrubbed attributes.
- **Intent vs. Outcome Auditing:** `IntentOutcomeObservabilityPlugin` records `tool_execution_intent` prior to invocation and `tool_execution_outcome` after completion with `duration_ms` and `intent_matched_outcome`.
- **Distributed Tracing:** OpenTelemetry `TracerProvider` exports spans to Google Cloud Trace (`CloudTraceSpanExporter`), OTLP HTTP, or console.
- **PII Scrubbing:** Google Cloud DLP (`DlpServiceClient.deidentify_content`) + deterministic regex redaction scrub emails, phone numbers, SSNs, payment cards, and employee badge IDs before log emission, compaction, or memory storage.
