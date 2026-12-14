# ResolveAI — Technical Interview Preparation Guide

> **Note**: ResolveAI runs against a **100% synthetic enterprise IT environment** (simulated employees, devices, services, accounts, and ITSM database). It does not connect to live ServiceNow, Jira Service Management, or production Active Directory infrastructure.

---

## 1. 30-Second Project Introduction

"ResolveAI is an **Agentic Enterprise IT Service Desk and Incident Resolution System** built with **LangGraph**, **FastAPI**, **Streamlit**, **ChromaDB**, and **SQLite**. Unlike a conventional Q&A chatbot or static RAG wrapper, ResolveAI triages employee complaints using structured Pydantic outputs and deterministic ITIL priority rules, dynamically selects read-only diagnostic tools to inspect persistent simulated state, performs Agentic RAG with bounded corrective query rewriting, gates sensitive remediations behind **LangGraph human-in-the-loop interrupts** with cryptographic parameter binding, verifies outcomes against actual database state before closing tickets, and benchmarks itself against a conventional keyword/RAG baseline across 32 benchmark and 12 held-out scenarios."

---

## 2. Two-Minute Technical Explanation

1. **Problem**: Enterprise IT teams spend huge effort on repetitive L1/L2 tickets (VPN drops, locked accounts, expired passwords, missing app permissions, corrupted caches, and triage for major outages). Conventional chatbots only answer text; they cannot safely inspect live state, enforce change approvals, or verify fixes.
2. **Orchestration**: ResolveAI models the ITSM lifecycle as a stateful **LangGraph `StateGraph`** backed by **`SqliteSaver`** checkpointing (`data/checkpoints.db`). Each ticket gets an isolated `thread_id`, allowing workflows to pause across process restarts for employee clarification or human reviewer approval.
3. **4 Logical Agent Responsibilities**:
   - **Agent 1 (Triage & Planning)**: Scans for prompt injection first, classifies category/impact/urgency via structured Pydantic output (`TriageDecision`), computes priority (`P1`–`P4`) deterministically from a business matrix (never allowing the LLM to override SLAs), requests clarification if ambiguous, and selects relevant diagnostic tools.
   - **Agent 2 (Knowledge & Diagnostics)**: Runs only the selected Level 1 read-only diagnostic tools against SQLite state plus **Agentic RAG** on ChromaDB (metadata filtering + relevance scoring + up to 2 corrective query rewrites, stopping early when evidence is sufficient).
   - **Agent 3 (Resolution Planning)**: Synthesizes evidence into a `ResolutionPlanOutput`, enforces a deterministic 3-tier **Policy Engine** (Level 1 read-only, Level 2 low-risk auto-remediation, Level 3 sensitive actions requiring human approval), and binds Level 3 requests to a SHA-256 `action_hash`.
   - **Agent 4 (Verification & Escalation)**: Executes permitted remediation, **re-runs diagnostic tools** to verify the persistent DB state actually recovered, performs bounded retries if needed, and resolves or escalates with a full audit trail.
4. **Full Stack & Verification**: Exposes a token-authenticated **FastAPI** backend with RBAC and session isolation, a 5-page **Streamlit** service desk console, a deterministic **mock LLM mode** (plus configurable Gemini / Ollama live mode), a Pytest suite, and a 44-scenario reproducible evaluation suite comparing Agentic AI vs. a conventional baseline.

---

## 3. End-to-End Architecture Walkthrough

1. Employee submits an incident via Streamlit (`pages/2_AI_Incident_Assistant.py`) or `POST /incidents`.
2. FastAPI authenticates the Bearer token, validates complaint size, enforces `employee_code` ownership, and creates an `Incident` row in SQLite (`database/models.py`).
3. `agents/graph.py` initializes `ResolveAIState` and invokes the compiled LangGraph workflow with `SqliteSaver` (`thread_id = thread-<incident_id>-<workflow_id>`).
4. `triage_and_plan` runs security checks (`detect_prompt_injection`), classifies the ticket, and calculates `P1`–`P4`.
   - If injection detected -> logs `AuditLog` and routes directly to `escalate_ticket`.
   - If ambiguous -> updates status to `Awaiting Clarification` and hits `clarification_gate` (`interrupt()`).
   - Otherwise -> routes to `knowledge_and_diagnostics`.
5. `knowledge_and_diagnostics` invokes dynamic diagnostic tools (`tools/diagnostic_tools.py`) + Agentic RAG (`rag/retrieval.py`). `evidence_validation` checks sufficiency (bounded 1 extra pass if needed).
6. `resolution_planning` selects either escalation, Level 2 auto-remediation (`execute_remediation`), or Level 3 `ApprovalRequest` (`human_approval_gate` `interrupt()`).
7. On approval (`POST /approvals/{id}/decide`), `Command(resume=...)` resumes the exact checkpoint, verifies the `action_hash`, runs the remediation tool (`tools/remediation_tools.py`), and transitions to `verify_and_finalize`.
8. `verify_and_finalize` re-checks persistent state. If healthy -> `Resolved`; if failed after bounded retry -> `Escalated`.

---

## 4. Explanation of Every Agent

- **Agent 1 (`agents/triage.py`)**: Intake & planning. Produces `TriageDecision`. Uses `core/policy_engine.calculate_priority` so impact × urgency deterministically maps to `P1`–`P4`. Decides whether clarification is required and which subset of the 9 diagnostic tools to run.
- **Agent 2 (`agents/diagnostics.py`)**: Evidence gathering. Executes allowlisted diagnostic tools, runs `search_knowledge_base` (with metadata category filtering and up to 2 query rewrites), records `ToolExecutionLog` rows, and outputs `DiagnosisAssessment` (`probable_root_cause`, `evidence_sufficient`).
- **Agent 3 (`agents/resolution.py`)**: Decision & governance. Maps findings to `ResolutionPlanOutput`. Evaluates `evaluate_action_policy` to classify risk (`Level 1`, `Level 2`, `Level 3`). Creates `ApprovalRequest` records in SQLite for Level 3 actions.
- **Agent 4 (`agents/verification.py`)**: Execution, post-action verification, and escalation. Never trusts a tool's return message alone—re-queries the diagnostic tool to confirm persistent DB state changed (e.g., `Account.status == "active"`, `Device.vpn_profile_status == "healthy"`). Retries bounded Level 2 failures or escalates cleanly.

---

## 5. Explanation of Tool Calling

- Tools are **explicitly allowlisted** in `core/security.py` (`ALLOWED_DIAGNOSTIC_TOOLS`, `ALLOWED_REMEDIATION_TOOLS`, `ALLOWED_TICKET_TOOLS`).
- Every tool validates inputs with **Pydantic v2** (`ServiceStatusInput`, `UnlockAccountInput`, etc.) and returns a typed `ToolResult` (`status`, `data`, `message`, `duration_ms`, `error`).
- `tools/base.py::execute_tool_with_audit` wraps execution in a `ThreadPoolExecutor` timeout guard (`RESOLVEAI_TOOL_TIMEOUT_SECONDS`), supports reproducible fault injection (`SimulationFaultConfig`), redacts secrets via `sanitize_dict`, and writes `ToolExecutionLog` + `AuditLog` records.
- No shell execution, raw SQL, or arbitrary HTTP requests exist anywhere in the tool layer.

---

## 6. LangGraph State and Conditional Routing

- `ResolveAIState` (`agents/state.py`) tracks ticket identifiers, clarification history, triage outputs, diagnostic results, KB citations, proposed remediation, `approval_action_hash`, retry/RAG-retry counters, iteration limit (`max_iterations`), node trace, and metrics.
- **Five conditional routers** drive non-linear paths:
  1. `_route_after_triage`: `escalate_ticket` (injection) | `clarification_gate` (ambiguous) | `knowledge_and_diagnostics` (normal).
  2. `_route_after_evidence`: `knowledge_and_diagnostics` (bounded extra pass) | `resolution_planning` | `escalate_ticket` (iteration cap).
  3. `_route_after_resolution`: `human_approval_gate` (Level 3) | `execute_remediation` (Level 2) | `escalate_ticket` (outage/unsupported).
  4. `_route_after_approval`: `execute_remediation` (`approved`) | `knowledge_and_diagnostics` (`investigate_more`) | `escalate_ticket` (`rejected`).
  5. `_route_after_verification`: `END` (verified resolved) | `execute_remediation` (bounded Level 2 retry) | `escalate_ticket` (persistent failure).

---

## 7. Human-in-the-Loop (HITL) Implementation

- Sensitive Level 3 actions (`unlock_simulated_account`, `request_password_reset`, `request_access_permission`, `restart_simulated_service`) **cannot execute** without an approved `ApprovalRequest` row.
- `human_approval_gate_node` calls LangGraph's `interrupt(...)`, suspending execution cleanly.
- Reviewers (`reviewer` or `admin` role only—employees receive HTTP 403) inspect diagnostic evidence in the **Human Approval Centre** and submit `approved`, `rejected`, or `investigate_more` with review comments.
- **Parameter binding**: `compute_action_hash(incident_id, action_name, target_id, parameters)` binds the approval to the exact action and parameters. If anything mutates after approval, `evaluate_action_policy` rejects execution.
- **Duplicate prevention**: `ApprovalRequest.executed` is flipped atomically upon execution; replaying the same `approval_id` is blocked.

---

## 8. Persistent Checkpointing

- `get_sqlite_checkpointer` creates a `SqliteSaver` connected to `data/checkpoints.db`.
- Each workflow thread (`thread_id`) serializes full `ResolveAIState` at every node boundary.
- Even if the FastAPI server restarts (`reset_checkpointer_cache()` + `reset_engine_cache()`), calling `resume_workflow` loads the latest checkpoint from SQLite and continues from `human_approval_gate` or `clarification_gate` without re-running triage or diagnostics.

---

## 9. Agentic AI vs. Conventional Automation

- **Conventional automation** follows a static `if/else` pipeline: classify via keywords, run fixed retrieval, return canned text. It cannot adapt when evidence is missing, cannot pause mid-flight for clarification/approval, and cannot verify whether an action actually fixed the underlying state.
- **ResolveAI (Agentic AI)** exhibits dynamic tool selection, cyclic evidence validation, corrective RAG, stateful pausing/resuming (`interrupt`), policy-enforced tool execution against persistent state, and closed-loop post-remediation verification.

---

## 10. Agentic AI vs. RAG

- **Conventional RAG** is single-shot: `query -> top-k chunks -> LLM summary`. If the query is vague or misses domain terms, it hallucinates or gives generic advice.
- **ResolveAI's Agentic RAG** (`rag/retrieval.py`):
  1. Applies metadata filtering (`where={"category": category}`) on the first pass.
  2. Computes a relevance score combining cosine similarity and lexical overlap.
  3. Stops immediately when relevant evidence is found (avoiding wasted retrieval calls).
  4. Rewrites the query with domain synonyms and relaxes filters for up to **2 corrective attempts** when evidence is insufficient.
  5. Combines KB policy citations with live diagnostic tool telemetry before proposing any action.

---

## 11. Security Design

1. **Prompt Injection Defense**: `detect_prompt_injection` detects policy overrides, approval bypasses, bulk privileged commands, prompt/key exfiltration, and SQL/shell injection payloads.
2. **Data/Instruction Separation**: Untrusted complaint text and retrieved KB chunks are wrapped in `<untrusted_data>` delimiters; KB chunks are scanned for embedded injections.
3. **Deterministic Policy Engine**: Permission checks, risk levels, and priority rules live in Python (`core/policy_engine.py`), never solely in LLM prompts.
4. **RBAC & Session Isolation**: Bearer token auth separates `employee`, `reviewer`, and `admin` roles; employees cannot read other employees' incidents or approve requests.
5. **Sanitized Logging**: `JsonLineFormatter` and `sanitize_dict` redact tokens, passwords, and API keys from logs and DB tool records.

---

## 12. Evaluation Methodology

- **Benchmark Suite**: 32 scenarios (`evaluation/benchmark.json`) across VPN, locked accounts, passwords, MFA, department outages, permissions, app cache failures, network/DNS, performance, software requests, unsupported hardware, ambiguous complaints, missing device telemetry, tool timeouts, conflicting evidence, prompt injections, and approval rejections.
- **Held-out Suite**: 12 scenarios in a separate fixture file. Prior exposure is possible. V1 has no live held-out result.
- **Baseline**: Keyword classifier + static P2/P3 rule + single-pass vector retrieval without state inspection, HITL, or verification (`evaluation/baseline.py`).
- **Environment Reset**: `apply_scenario_setup` resets simulated DB state between every scenario for deterministic reproducibility.
- **Modes Distinguished**: Deterministic unit tests, mock LLM evaluation (`mock_llm_evaluation`), live LLM evaluation (`live_llm_evaluation`), and human-adjudicated checks.

---

## 13. Important Engineering Trade-offs

1. **Deterministic Mock Mode + Optional Live LLMs**: Allows zero-cost CI testing and offline demos while supporting Gemini / Ollama via `.env` without code changes. Trade-off: mock reasoning uses deterministic heuristics rather than open-ended NLU.
2. **Deterministic Priority & Policy Rules vs. Pure LLM Decisions**: Prevents SLA drift and policy-bypass hallucinations at the cost of less flexibility on edge-case priority overrides.
3. **SQLite + ChromaDB vs. Postgres/Redis/Celery**: Keeps deployment single-machine and interview-friendly on a 16 GB Windows laptop; easily swappable via SQLAlchemy URLs for larger scale.
4. **Latency vs. Verification Accuracy**: ResolveAI takes more latency and tool calls per ticket than a keyword baseline because it runs live diagnostics, corrective RAG, and post-action verification—trading raw speed for verified accuracy and safety.

---

## 14. GitHub Walkthrough Sequence (For Live Interviews)

1. `README.md` (Architecture Mermaid diagram & metrics)
2. `database/models.py` & `database/seed.py` (12 synthetic tables + 50 historical incidents)
3. `core/policy_engine.py` & `core/security.py` (Priority matrix, 3-tier risk model, action hash, prompt injection guard)
4. `tools/diagnostic_tools.py` & `tools/remediation_tools.py` (State-inspecting & state-mutating allowlisted tools)
5. `rag/retrieval.py` (Agentic RAG with <=2 corrective rewrites)
6. `agents/graph.py` & `agents/triage.py`..`verification.py` (LangGraph StateGraph + SqliteSaver + HITL interrupts)
7. `api.py` & `pages/4_Human_Approval_Centre.py` (FastAPI RBAC + Streamlit UI)
8. `evaluation/run_evaluation.py` & `tests/` (Reproducible metrics & automated tests)

---

## 15. 25+ Technical Interview Questions & Answers

1. **Why is ResolveAI an Agentic AI system and not just a RAG chatbot?**
   It plans multi-step investigations, dynamically selects allowlisted tools, evaluates evidence sufficiency with bounded retries, pauses for human approval via checkpoints, mutates persistent state, and verifies resolution before closing tickets.
2. **Why use LangGraph instead of a simple `while` loop or sequential chain?**
   LangGraph gives explicit typed state (`ResolveAIState`), clean conditional branching, native `interrupt()`/`Command(resume=...)` for HITL, and durable `SqliteSaver` checkpoints across restarts.
3. **Why not let the LLM decide incident priority (`P1`–`P4`) directly?**
   LLMs can be manipulated by urgent-sounding complaints ("I need this P1 right now!"). Using `calculate_priority(impact, urgency)` enforces ITIL SLA consistency deterministically.
4. **How do you prevent the LLM from hallucinating that a fix worked?**
   `verify_and_finalize_node` never trusts a remediation tool's message alone—it executes a follow-up diagnostic tool (`check_vpn_status`, `check_account_status`, etc.) against SQLite to verify the post-remediation state.
5. **How does your Human-in-the-Loop approval prevent tampering or replay?**
   Every Level 3 request stores a SHA-256 `action_hash` over `(incident_id, action_name, target_id, parameters)` and an `executed` boolean flag. Parameter mismatch or duplicate execution is rejected inside `remediation_tools.py`.
6. **What happens if the server crashes while waiting for human approval?**
   Both `ApprovalRequest` (application DB) and the LangGraph thread state (`checkpoints.db`) live in SQLite. After restart, `POST /approvals/{id}/decide` resumes the exact `thread_id` from the saved checkpoint.
7. **How does Agentic RAG avoid unnecessary retrieval calls?**
   After the first metadata-filtered query, if at least one chunk meets the `min_relevance` threshold (`sufficient_evidence=True`), the loop breaks immediately without rewriting.
8. **How do you cap infinite agent loops and runaway token costs?**
   `max_iterations` (12), `max_retries` (2), and `max_rag_retries` (2) are enforced in conditional routers and retrieval loops.
9. **How do you defend against prompt injection in user complaints and KB docs?**
   `detect_prompt_injection` scans inputs for policy-override, approval-bypass, bulk-action, exfiltration, and SQL/shell patterns; untrusted text is wrapped in `<untrusted_data>` tags; and `core/policy_engine.py` enforces permissions in Python regardless of prompt text.
10. **What if an employee tries to read another employee's ticket or approve their own unlock?**
    `api.py` enforces bearer token RBAC (`require_reviewer` -> 403 for employees on `/approvals`) and session isolation (`_check_incident_access` -> 403 if `user_id != incident_employee_code`).
11. **Why separate Level 1, Level 2, and Level 3 actions?**
    Read-only diagnostics (L1) and reversible client resets like cache clears/VPN profile refresh (L2) can safely automate; identity/access/service restarts (L3) carry security/blast-radius risk and require human accountability.
12. **How do you handle a tool timeout or missing device record?**
    `execute_tool_with_audit` catches timeouts via `ThreadPoolExecutor` and returns `ToolResult(status="timeout")`. `resolution_planning` detects diagnostic errors (`TOOL_TIMEOUT`, `MISSING_DEVICE`) and routes to safe escalation instead of guessing a fix.
13. **What happens when a human reviewer clicks "Request More Investigation"?**
    `human_approval_gate_node` sets `approval_status="investigate_more"`, appends follow-up diagnostic tools, and routes back to `knowledge_and_diagnostics` before re-planning.
14. **What happens when a human reviewer rejects an action?**
    `_route_after_approval` routes directly to `escalate_ticket`, leaving the underlying account/service unchanged and recording the reviewer's comment in `ApprovalRequest`, `IncidentNote`, and `AuditLog`.
15. **How do you handle malformed structured output from a live LLM?**
    `LLMProvider.invoke_structured` uses `with_structured_output(schema, include_raw=True)` with Pydantic validation and falls back cleanly to deterministic structured logic while flagging `malformed_fallback=True`.
16. **Why build a deterministic mock LLM mode?**
    It makes the entire LangGraph, RAG, HITL, API, UI, and 44-scenario evaluation suite runnable offline with zero API cost and 100% deterministic CI tests.
17. **How is the synthetic environment realistic without leaking real enterprise data?**
    All 12 employees, 12 devices, 10 services, 7 applications, 50 historical incidents, and 22 KB Markdown docs carry explicit synthetic markers (`is_synthetic=True`, `.sim` emails) and deterministic seeding (`database/seed.py`).
18. **Why use `all-MiniLM-L6-v2` with a deterministic hash fallback?**
    `SentenceTransformer("all-MiniLM-L6-v2")` runs locally on CPU with zero API cost; when offline/sandboxed without cached weights, the 384-dim n-gram hash fallback ensures tests and CI never hang or fail due to network blocks.
19. **Why compare ResolveAI against a conventional baseline?**
    Portfolio claims without a baseline are ungrounded. Comparing against a keyword + single-pass RAG baseline quantifies improvements in classification, tool selection, approval compliance, and verified completion, while exposing latency/tool-call trade-offs honestly.
20. **How do you prevent benchmark overfitting?**
    We keep a separate 12-scenario fixture file. Its historical results are deterministic, and prior exposure limits claims of independence. The live examples are development cases.
21. **How does idempotent seeding work?**
    `seed_database` checks unique codes (`employee_code`, `service_code`, `incident_number`) before inserting and never overwrites live incidents unless `--reset` is explicitly passed.
22. **How are tool logs and secrets sanitized?**
    `core/logging_config.py` applies regex redaction for API keys/tokens/passwords and masks sensitive dictionary keys before writing JSONL logs or `ToolExecutionLog` rows.
23. **Why SQLite WAL mode in `database/connection.py`?**
    Enabling `PRAGMA journal_mode=WAL` and `check_same_thread=False` allows FastAPI, background tools, and Streamlit/eval runners to read and write concurrently without immediate `database is locked` errors.
24. **What are the biggest limitations of this simulated system?**
    No real Active Directory/ServiceNow/Exchange integration, heuristic mock reasoning when live LLM credentials are absent, and SQLite single-node concurrency limits.
25. **How would you evolve ResolveAI for real enterprise production?**
    Replace SQLite with PostgreSQL + `PostgresSaver`, add OIDC/SSO (Okta/Entra ID) auth, integrate real ITSM webhooks (ServiceNow/Jira) via secret-managed connectors, add async background workers, and run continuous human-adjudicated red-teaming on live LLM prompts.
26. **How do you ensure a workflow doesn't loop infinitely on failing tools?**
    `iteration_count` is checked against `RESOLVEAI_MAX_ITERATIONS` in `_route_after_evidence`, `retry_count` is capped in `verify_and_finalize_node`, and `rag_retry_count` is capped at `RESOLVEAI_MAX_RAG_RETRIES=2`.
