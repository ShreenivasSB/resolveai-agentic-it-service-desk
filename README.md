# ResolveAI — Agentic Enterprise IT Service Desk & Incident Resolution System

See the [V1 release checklist](docs/RELEASE_CHECKLIST.md), [recording guide](docs/DEMO.md), [evaluation summary](evaluation/RELEASE_RESULTS.md), and [demo security boundaries](SECURITY.md).

> **Synthetic Environment Disclaimer**: ResolveAI operates exclusively on a **100% synthetic enterprise IT environment** (simulated employees, devices, accounts, services, applications, knowledge base policies, and historical tickets). It is a portfolio-grade Agentic AI engineering reference system and **does not** claim production readiness, real enterprise deployment, or live integration with ServiceNow, Jira Service Management, or production identity providers.

---

## 1. Business Problem

Enterprise IT service desks handle high volumes of repetitive operational incidents:
- VPN connectivity drops and split-DNS misconfigurations
- Account lockouts and expired corporate passwords
- Corporate email outages vs. single-user client errors
- Missing or revoked application permissions
- Network/Wi-Fi connectivity failures and slow system performance
- Software installation requests and unsupported physical hardware tickets

ResolveAI demonstrates incident intake, scoped diagnostic tools, knowledge retrieval, reviewer approval and verification against persistent synthetic state.

---

## 2. Proposed Solution & Why ResolveAI Is Agentic AI

**ResolveAI** orchestrates incident resolution as a LangGraph state graph backed by SQLite checkpoints. BM25 retrieves local knowledge by default. ChromaDB supports optional vector retrieval. Typed tools, reviewer approval and read-back verification govern state changes.

### Why ResolveAI Qualifies as Agentic AI (Not a Chatbot or Fixed Pipeline)
| Capability | Conventional Chatbot / Static RAG | Fixed Automation Script | ResolveAI (Agentic AI) |
|---|---|---|---|
| **Dynamic Planning & Tool Selection** | None (text only) | Hardcoded sequence | Selects relevant Level 1 diagnostic tools per incident |
| **Conditional Routing & Clarification** | Linear Q&A | Rigid `if/else` | Branches across clarification, corrective investigation, HITL approval, retry, or escalation |
| **Agentic RAG** | Single-shot top-k lookup | Static doc link | Metadata filtering + relevance check + up to 2 query rewrites (stops early if sufficient) |
| **Persistent State & Verification** | Stateless | Blind execution | Reads and mutates persistent SQLite state; re-verifies post-remediation before closing |
| **Human-in-the-Loop Governance** | Advisory text | Unchecked or absent | LangGraph `interrupt()` + SHA-256 `action_hash` parameter binding + RBAC |

---

## 3. System Architecture

```mermaid
flowchart TD
    U[Employee / Reviewer] --> WEB[HTML5 + CSS3 + Vanilla JavaScript]
    U --> SL[Streamlit UI]
    WEB -->|Same-origin Fetch + JSON + Bearer| API[FastAPI Backend + RBAC & Session Isolation]
    SL -->|HTTP + JSON + Bearer| API
    API -->|Serves HTML and static assets| WEB
    API --> LG[LangGraph StateGraph + SqliteSaver Checkpoints]
    LG --> A1[Agent 1: Triage & Investigation Planning]
    A1 -->|Prompt Injection / Bypass| ESC[Escalate to SecOps + AuditLog]
    A1 -->|Ambiguous Complaint| CG[Clarification Gate - LangGraph interrupt]
    CG -->|Command resume| A1
    A1 -->|Clear Complaint| A2[Agent 2: Knowledge & Diagnostics]
    A2 -->|Level 1 Tools| SIM[(Synthetic IT SQLite State)]
    A2 -->|At most two rewrites| KB[(BM25 or ChromaDB over synthetic SOPs)]
    A2 --> EV[Evidence Validation]
    EV -->|Insufficient & Budget Left| A2
    EV -->|Sufficient or Budget Cap| A3[Agent 3: Resolution Planning & Policy Engine]
    A3 -->|Outage / Unsupported / Failed Telemetry| ESC
    A3 -->|Level 3 Sensitive Action| HG[Human Approval Gate - LangGraph interrupt]
    HG -->|Approved| REM[Execute Remediation Tool]
    HG -->|Investigate More| A2
    HG -->|Rejected| ESC
    A3 -->|Level 2 Permitted| REM
    REM -->|Mutates Simulated State| SIM
    REM --> A4[Agent 4: Post-Action Verification]
    A4 -->|Verified Healthy| RES[Close Ticket as Resolved]
    A4 -->|Failed & Retry Budget Left| REM
    A4 -->|Retries Exhausted| ESC
```

---

## 4. Agent Responsibilities

1. **Agent 1 — Triage & Planning (`agents/triage.py`)**:
   - Scans complaints for prompt injection / policy bypasses before reasoning.
   - Extracts category, impact, and urgency via Pydantic `TriageDecision`.
   - Computes priority (`P1`–`P4`) using deterministic ITIL rules (`core/policy_engine.py`); the LLM cannot override priority rules.
   - Triggers `clarification_gate` for ambiguous complaints or selects diagnostic tools dynamically.
2. **Agent 2 — Knowledge & Diagnostics (`agents/diagnostics.py`)**:
   - Executes only the dynamically selected Level 1 diagnostic tools (`tools/diagnostic_tools.py`).
   - Runs **Agentic RAG** (`rag/retrieval.py`) with category metadata filtering, relevance scoring, and at most 2 corrective query rewrites (stopping immediately when evidence is sufficient).
   - Validates evidence sufficiency in `evidence_validation`.
3. **Agent 3 — Resolution Planning (`agents/resolution.py`)**:
   - Grounded strictly in observed diagnostic results and KB citations (`ResolutionPlanOutput`).
   - Evaluates deterministic 3-tier risk policy (`Level 1` read-only, `Level 2` low-risk simulated, `Level 3` sensitive).
   - Creates persistent `ApprovalRequest` rows bound via SHA-256 `action_hash` for Level 3 actions.
4. **Agent 4 — Verification & Escalation (`agents/verification.py`)**:
   - Executes permitted Level 2 or approved Level 3 remediation tools (`tools/remediation_tools.py`).
   - Re-runs diagnostic checks against SQLite state to verify the fix actually worked.
   - Retries within bounded limits or escalates safely with full evidence and notes.

---

## 5. Human Approval & Security Architecture

- **Three Action Risk Levels**:
  - **Level 1 (Read-Only)**: `check_vpn_status`, `check_network_connectivity`, `check_service_status`, `check_account_status`, `check_application_access`, `get_device_information`, `search_historical_incidents`, `search_knowledge_base`, `get_incident_details` — auto-executed.
  - **Level 2 (Low-Risk Simulated)**: `refresh_vpn_configuration`, `clear_application_cache`, ticket notes/status — auto-executed when permitted by policy engine.
  - **Level 3 (Sensitive)**: `unlock_simulated_account`, `request_password_reset`, `request_access_permission`, `restart_simulated_service` — always interrupt for explicit human reviewer approval.
- **Cryptographic Parameter Binding & Idempotency**: `compute_action_hash` binds approvals to `(incident_id, action_name, target_id, parameters)`. `ApprovalRequest.executed` prevents duplicate execution on replay/resume.
- **Guardrails**: Prompt-injection detector (`core/security.py`), `<untrusted_data>` delimiters, tool allowlisting, RBAC Bearer auth (`employee`, `reviewer`, `admin`), cross-session isolation, request size caps, and secret-redacting structured JSON logs (`logs/resolveai.jsonl`).

---

## 6. Technology Stack

- **Python 3.12** (compatible with 3.11+)
- **LangGraph** + **`langgraph-checkpoint-sqlite`** (`SqliteSaver`)
- **LangChain** + configurable **Google Gemini** (`langchain-google-genai`), **Ollama** (`langchain-ollama`), and deterministic **Mock LLM Mode**
- **Pydantic v2** & `pydantic-settings`
- **ChromaDB** + **Sentence Transformers** (`all-MiniLM-L6-v2` with deterministic 384-dim offline hash fallback)
- **SQLite** + **SQLAlchemy 2.x** (WAL mode, 12 models, 50 historical incidents)
- **FastAPI** + **Uvicorn** + **Streamlit**
- **HTML5**, **CSS3** (Flexbox and Grid), **vanilla JavaScript ES modules**, Fetch API and JSON REST integration
- **Pytest**, **Ruff**, **Docker**, **GitHub Actions**, optional **LangSmith**

---

## 7. Database Schema & Synthetic Environment

12 SQLAlchemy models in `database/models.py`:
`employees`, `devices`, `services`, `accounts`, `applications`, `permissions`, `incidents`, `incident_notes`, `tool_execution_logs`, `approval_requests`, `audit_logs`, `workflow_metadata`.

Seeding (`database/seed.py`) idempotently populates:
- 12 synthetic employees (`EMP001`–`EMP012`) across Engineering, Finance, Sales, HR, Operations, and Security
- 12 devices, 10 services, 12 accounts, 7 corporate applications, 82 entitlements
- 50 historical incidents (`INC-HIST-001`–`INC-HIST-050`)
- 22 synthetic Markdown SOPs & policies in `knowledge_base/` (`KB-001`–`KB-022`)

---

## 8. Repository Structure

```text
ResolveAI/
├── agents/                  # LangGraph state, graph orchestration, 4 logical agents
├── core/                    # Config, LLM provider (Gemini/Ollama/Mock), security, policy engine, logging
├── database/                # SQLAlchemy models, SQLite WAL engine, idempotent seeding
├── rag/                     # Embeddings, ChromaDB ingestion, Agentic RAG retrieval
├── tools/                   # Allowlisted Pydantic-validated diagnostic, remediation, KB, ticket tools
├── simulation/              # Fault injection, canonical state reset, 5 demo scenarios
├── knowledge_base/          # 22 synthetic IT SOPs & policies with metadata frontmatter
├── evaluation/              # 32 benchmark + 12 held-out scenarios, baseline, metrics, runner
├── tests/                   # Deterministic Pytest suite + gated live integration test
├── pages/                   # Streamlit multipage UI (Pages 2–5)
├── frontend/                # Browser UI, stylesheet, API client and DOM helpers
├── docs/                    # INTERVIEW_GUIDE.md and IMPLEMENTATION_STATUS.md
├── .github/workflows/ci.yml # GitHub Actions lint & test workflow
├── api.py                   # FastAPI backend with RBAC, OpenAPI, and session isolation
├── app.py                   # Streamlit Page 1: Service Desk Overview
├── ui_client.py             # Shared Streamlit HTTP client & persona switcher
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── pytest.ini
└── .env.example
```

---

## 9. Setup & Run Instructions (Windows PowerShell)

```powershell
# Create a Python 3.12 virtual environment and install the Windows x64 snapshot
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-win-py312.lock
Copy-Item .env.example .env

# Terminal 1. Startup initializes synthetic data. BM25 needs no vector index.
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000
# Terminal 2
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
# Verification
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -q
```

Open Streamlit at [localhost:8501](http://127.0.0.1:8501) and select **AI Incident Assistant**. Launch the VPN demo to see read-back verification, or launch the account-lock demo and approve or reject it in **Human Approval Centre**. **Agent Observability & Evaluation** shows the resulting trace. On Linux install `requirements.txt`.

### Browser frontend

With the FastAPI process running, open [ResolveAI web](http://127.0.0.1:8000/) in a modern browser. No additional runtime, build step or package installation is required. Enter a configured bearer token from the local demo credentials below. For the simplest demonstration, use the reviewer token, enable historical incidents on the Overview, then create an incident for EMP002 describing a locked corporate account. Open Approval centre to inspect the evidence, target and parameters before choosing a decision. Switch to an employee token by disconnecting and reconnecting.

The UI uses the existing FastAPI endpoints and LangGraph workflow. Tokens are entered at runtime and held in JavaScript memory until disconnect or page reload. `/me` returns the authenticated username and role. Employee analytics, incident lists and details are scoped to that employee. Reviewer/admin approval decisions are validated by the server. All displayed records, service health and remediation actions concern the synthetic enterprise environment.

| Web view | REST integration |
|---|---|
| Overview | `GET /analytics`, `GET /incidents` |
| New incident | `GET /environment` (reviewers), `POST /incidents` |
| Incident listing | `GET /incidents` with search, status, priority and pagination query parameters |
| Incident details | `GET /incidents/{id}`, `/workflow`, `/trace`; `POST /incidents/{id}/investigate`, `/clarify` |
| Approval centre | `GET /approvals`, `POST /approvals/{id}/decide` |
| System health | `GET /health`, `GET /environment` (reviewers), `GET /evaluation/latest` |

The browser checks HTTP status codes, handles failed requests, uses DOM text nodes to render API values and sends JSON bodies over same-origin requests with an Authorization header. FastAPI performs role, incident-access and approval checks before invoking backend services.

#### Application screenshots

Captured against the local FastAPI server with isolated synthetic data during browser validation.

![Desktop dashboard](docs/frontend-dashboard.png)

![Incident and workflow details](docs/frontend-incident.png)

![Approval centre](docs/frontend-approval.png)

![Mobile overview](docs/frontend-mobile.png)

#### Frontend testing

The existing test suite passed 47 tests before implementation. After adding the frontend contract test, 48 tests passed with one live-LLM integration test deselected. Ruff also passed. Chromium browser tests exercised incident submission, clarification, delayed investigation, rejection, approval, verification, filtering, permission errors, safe rendering and 390px mobile layouts using the real API and isolated SQLite files. See [Frontend test report](FRONTEND_TEST_REPORT.md) for the methods, results and limitations.

For local live evaluation, use an installed model from `ollama list` and configure `RESOLVEAI_LLM_MODE=live` and `RESOLVEAI_LLM_PROVIDER=ollama`. Provider requests can run longer than the offline demo. See the report for bounded evaluation commands and measured failures.

### Linux quick start

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn api:app --host 127.0.0.1 --port 8000
# In a second shell, activate .venv and run:
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

### Offline and live modes

- **Offline mock**. Keep `RESOLVEAI_LLM_MODE=mock` and `RESOLVEAI_RETRIEVAL_STRATEGY=bm25`. Startup seeds the local SQLite database. This mode needs no provider key or embedding model download.
- **Ollama**. Set `RESOLVEAI_LLM_MODE=live`, `RESOLVEAI_LLM_PROVIDER=ollama`, `RESOLVEAI_OLLAMA_BASE_URL=http://localhost:11434`, and `RESOLVEAI_OLLAMA_MODEL` to an installed model. V1's development results use `llama3:latest`.
- **Optional Gemini**. Set live mode, `RESOLVEAI_LLM_PROVIDER=gemini`, `RESOLVEAI_GEMINI_MODEL` and `GOOGLE_API_KEY` in your local environment. Gemini evaluation requires `--allow-paid`. This release has no measured Gemini result.

Restart the API after changing mode. The Streamlit sidebar reads the backend mode from `/health`.

### Local Docker deployment

```bash
docker compose up --build --wait
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:8501/_stcore/health
docker compose down
```

Compose binds both services to loopback and keeps the app database and checkpoints in a named volume. Linux image execution and GitHub Actions are pending verification. Use the native Windows launch for the locally verified demo.

---

## 10. FastAPI Endpoints (Swagger at `/docs`)

- `GET /health` — Health & active runtime mode (`mock` vs `live`)
- `GET /` — Browser UI; `/web/assets/` serves its static frontend files
- `GET /me` — Authenticated user ID and role, without credentials
- `POST /incidents` — Create incident & optionally launch LangGraph workflow
- `GET /incidents` — Paginated, filtered, session-isolated ticket listing
- `GET /incidents/{id}` — Full ticket details, notes, tool logs, approvals
- `POST /incidents/{id}/investigate` — Start agent investigation on an open ticket
- `POST /incidents/{id}/clarify` — Resume interrupted clarification gate
- `POST /incidents/{id}/resume` — Compatibility route for clarification. Reviewers use the approval decision endpoint.
- `GET /incidents/{id}/workflow` & `GET /incidents/{id}/trace` — Workflow status & execution trace
- `GET /approvals` & `POST /approvals/{id}/decide` — Reviewer-only HITL approval queue
- `GET /analytics`, `GET /environment`, `POST /scenarios/{key}/run`, `GET /evaluation/latest`

Demo Bearer Tokens (configured in `.env.example`):
- `dev-employee-token` (`EMP001`, role `employee`)
- `dev-employee2-token` (`EMP002`, role `employee`)
- `dev-reviewer-token` (`IT-ADMIN-01`, role `reviewer`)

---

## 11. Demonstration Scenarios

- **VPN profile failure**. Checks the synthetic device and gateway, refreshes the profile, and verifies recovery.
- **Account lockout**. Pauses for reviewer approval. On approval, unlocks the scoped synthetic account and verifies the new state.
- **Ambiguous complaint**. Asks the employee for clarification and resumes the saved workflow when they respond.
- **Shared email outage**. Confirms the Exchange service outage from telemetry and escalates without a remediation request.

The [demo and recording guide](docs/DEMO.md) includes exact inputs, expected evidence, reviewer steps and audit checkpoints.

---

## 12. Evaluation

The benchmark separates informational RAG, independent deterministic control, an independent tool-calling agent, and the ResolveAI LangGraph workflow. ResolveAI's deterministic run matched 32/32 regression outcomes. On exposed live Llama3 development fixtures, the broad run matched 9/10 before the final BI fix, and a separate final-code targeted run matched 4/4. These are separate samples. See the [sanitized results and methodology](evaluation/RELEASE_RESULTS.md).

BM25 is the offline default. Model responses remain subject to scoped diagnostic evidence, approval, and verification. Citation quote checks establish provenance. Claim entailment still needs separate review.

## 13. Engineering Trade-offs & Known Limitations

- Mock mode exercises orchestration and policy with deterministic heuristics. Live outputs vary by model and prompt. V1 has no live held-out or Gemini results.
- Scope is a local synthetic demo with public persona tokens, single-node SQLite and separate app/checkpoint transactions.
- Optional vector retrieval requires a compatible index and embedding configuration. BM25 avoids both.
- Document relevance and quote provenance are measured separately. Semantic claim support remains unmeasured.
- The Windows snapshot was checked against the existing environment. Fresh installation, Linux CI and Docker runtime verification are pending.
- The web interface targets local demos using configured bearer tokens. Reloading requires reconnection. Workflow requests run synchronously and show a loading message until the backend returns or pauses at a gate. Refresh retrieves persisted status. Large tool and evaluation responses are rendered as expandable JSON. Live LLM browser flows, additional browser engines and production deployment were outside this validation.
