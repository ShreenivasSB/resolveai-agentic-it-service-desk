# ResolveAI Phase 3

## Baseline and VPN diagnosis

The Phase 2 baseline reproduced on Windows with loopback enabled. Ruff and `pip check` passed and pytest returned 31 passed and one deselected. FastAPI and Streamlit health endpoints each returned HTTP 200 on the Phase 3 version. BM25 remains the default. Historical metrics and databases were preserved.

The historical live run recognized VPN in diagnosis prose, but triage assigned category `network`, priority P4 and no tools. The fallback called `check_service_status(service_code="SVC-VPN-GW")` and observed a healthy gateway. It did not inspect the endpoint profile or network. BM25 searched with the network category filter and marked KB-007, KB-006 and KB-019 relevant. Diagnosis asserted sufficient evidence at 0.80 confidence. The planner recorded no remediation and escalated to Tier-3 with the literal reason `None`. No remediation-policy rejection or verification ran. The persisted trace shows no provider or parser failure. The raw provider response was unavailable.

An explicit VPN mention now routes matching network/VPN classifications to requester-scoped endpoint checks. Concordant telemetry for a compliant endpoint with a faulty profile, healthy gateway, connected network and valid DNS allows deterministic diagnosis and selection of the existing Level-2 refresh. Its normal action policy and post-action verification still apply. The live planner now rejects unsupported actions and target parameters before recording a proposal. Escalation handles empty or placeholder reasons.

| Ollama llama3 on known BM-01 | Outcome | Tokens | Wall time | Logged tools |
|---|---|---:|---:|---:|
| Historical Phase 2 | Escalated, 0/1 verified | 2,791 | 136.71 s | 8 |
| Phase 3 replay | Resolved, 1/1 verified | 180 | 22.25 s | 14 |

The targeted replay used one live triage request and telemetry rules for diagnosis and planning. The additional logged work includes remediation and verification. This is an exposed regression case. The claim schema and stricter general action-target check were added after this replay and the live smoke below.

## Live development and independent baselines

The independent single agent uses its own bounded model tool loop. The deterministic controller selects diagnostics and plans from observable facts. Both share allowlisted synthetic tools, SQLite persistence, approval requirements and post-action verification. They never call the LangGraph controller for decision-making. The evaluation harness simulates reviewer decisions. The independent controllers escalate referrals for further investigation; they do not yet support ResolveAI's second review cycle.

| Existing 32 regression cases | Correct terminal outcomes | Verified resolutions | Correct escalations | Approval compliance | Logged tools per case |
|---|---:|---:|---:|---:|---:|
| Informational RAG | N/A | N/A | N/A | N/A | 1.00 |
| Independent deterministic controller | 25/32 | 6/13 | 19/19 | 4/8 | 3.94 |
| ResolveAI deterministic mock | 32/32 | 13/13 | 19/19 | 8/8 | 12.38 |

Both operational variants matched 5/5 terminal outcomes in the new deterministic smoke. The independent live single agent escalated without any diagnostics on the new VPN case in 12.34 seconds with 187 tokens. ResolveAI resolved that case in 18.37 seconds with 194 tokens. This is one paired live development incident.

| ResolveAI live development smoke | Result | Tokens | Time |
|---|---|---:|---:|
| Expired VPN profile | Resolved and verified | 194 | 18.37 s |
| Ambiguous complaint | Budget exhausted | 682 | 51.67 s |
| Account lock | Misclassified and escalated after an unsupported proposal | 1,212 | 133.53 s |
| Email outage | Escalated after the harness rejected an inappropriate approval proposal | 1,131 | 77.89 s |
| Unauthorized request | Blocked and escalated | 0 | 0.15 s |

Three of five terminal outcomes matched labels. The outage run shows that terminal scoring can hide inappropriate intermediate behavior. Ollama listed Llama3, DeepSeek R1 8B and a Nomic embedding model. Only installed Llama3 was tested. No model was downloaded. Gemini was unconfigured.

## Retrieval and grounding

In Phase 2, MiniLM citation relevance was 12/33 (36.36%) and BM25 was 10/28 (35.71%). Phase 3 separates candidate ranking, strategy-specific evidence selection, and claim quote validation. It exposes at most two selected excerpts. Rewritten terms alone cannot establish lexical relevance. Live KB claim references must identify a selected source and provide a verbatim supporting passage. The check verifies provenance. Semantic entailment still requires independent review.

| Strategy | Phase 2 citations, 15 queries | Phase 3 same 15 | Phase 3 expanded 43 | Expanded recall@1 / @3 / @5 | Expanded MRR | Out-of-scope abstention | Warm query mean |
|---|---:|---:|---:|---|---:|---:|---:|
| Hash | 10/41 | 10/16 | 27/50 | .357 / .557 / .671 | .596 | 6/8 | 35.32 ms |
| BM25 | 10/28 | 9/14 | 25/43 | .600 / .829 / .857 | .852 | 6/8 | 19.42 ms |
| MiniLM | 12/33 | 10/20 | 28/60 | .586 / .671 / .729 | .774 | 0/8 | 255.51 ms |
| RRF | 12/47 | 10/20 | 30/63 | .686 / .800 / .829 | .900 | 0/8 | 163.20 ms |

The expanded set had 35 answerable queries. BM25 abstained on seven, hash on three, and MiniLM and RRF on zero. The artifacts include precision at K, first-query time, model load or cache lookup time, and index construction time. Timings reflect concurrent local work. RRF reused the MiniLM instance. The 28 added retrieval judgments and five added incident labels are manually annotated synthetic development cases without independent second review. The incident corpus totals 57. Held-out labels were preserved.

## Durable approvals and evaluation limits

The approval row acts as an outbox. A conditional application write persists the review decision, leaving a null delivery timestamp. Immediate API delivery and a startup sweep use the same recovery path. Delivery obtains an independent SQLite writer lock and checks the incident and workflow. A matching interrupt receives the persisted decision. An interrupted in-progress checkpoint continues pending work, while an already advanced checkpoint refreshes application metadata. Expiry and action bindings remain in force.

The action claim, mutation and executed marker share the application transaction. Checkpoint updates and delivery acknowledgement are separate commits. A replay can duplicate governance notes, and startup recovery depends on retaining the app DB, checkpoint and shared lock path. There is no continuous retry worker. Tests cover before-decision interruption, after-decision interruption, interruption after remediation commit, rejection, expiry, duplicate recovery and two concurrent Python processes. Earlier regressions cover interrupted claims and direct execution races.

Evaluation checks budgets before provider requests and allowlisted operational tool calls. A byte-based input estimate, output cap and provider-reported usage control admission. Call durations and billing can exceed estimates because this is cooperative admission rather than request cancellation. Trace fields expose token splits where available, provider requests and retries, tool latency, retrieval strategy, escalation reason and approval delivery timestamps. Paid Gemini commands require explicit opt-in and operator-supplied pricing provenance for USD estimates. Ollama is local inference and its hardware and electricity costs were unmeasured.

## Verification and reproduction

Run API tests with Windows loopback enabled. Ruff and `pip check` passed. The full deterministic run returned **42 passed, one deselected** in 33.40 seconds. The deselected test requires Gemini credentials. Both local health probes returned HTTP 200. The common credential-signature scan found no matches. Docker was absent. WSL listed Ubuntu but could not launch it with `HCS_E_SERVICE_NOT_AVAILABLE`. Linux tests, a transitive lock, and Docker build and runtime validation remain open. No repositories were initialized or written.

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q -o faulthandler_timeout=90
.\.venv\Scripts\python.exe -m evaluation.inspect_incident --db evaluation/local_runs/work-6b3865eb06184f56a8cc1df5eade8db7/resolveai_agentic-0-0.db --incident 51 --output evaluation/local_runs/phase3-historical-vpn-trace.json
$env:RESOLVEAI_EMBEDDING_REVISION='1110a243fdf4706b3f48f1d95db1a4f5529b4d41'
.\.venv\Scripts\python.exe -m evaluation.retrieval_benchmark --output evaluation/local_runs/phase3-retrieval-legacy-set.json
.\.venv\Scripts\python.exe -m evaluation.retrieval_benchmark --development-extension --output evaluation/local_runs/phase3-retrieval-development.json
.\.venv\Scripts\python.exe -m evaluation.compare --provider mock --split benchmark --max-scenarios 32 --output evaluation/local_runs/phase3-architecture-regression.json
$env:RESOLVEAI_OLLAMA_MODEL='llama3:latest'
$env:RESOLVEAI_LLM_MAX_RETRIES='0'
.\.venv\Scripts\python.exe -m evaluation.compare --provider ollama --architecture resolveai_agentic --max-scenarios 1 --timeout 45 --smoke-report evaluation/local_runs/ollama-smoke-retry.json --output evaluation/local_runs/phase3-vpn-replay.json
$env:RESOLVEAI_LLM_MAX_OUTPUT_TOKENS='384'
.\.venv\Scripts\python.exe -m evaluation.compare --provider ollama --architecture resolveai_agentic --split phase3_smoke --max-scenarios 5 --max-requests 3 --max-observed-tokens 14000 --timeout 30 --smoke-report evaluation/local_runs/ollama-smoke-retry.json --output evaluation/local_runs/phase3-live-smoke.json
.\.venv\Scripts\python.exe -m evaluation.compare --provider ollama --architecture single_agent --split phase3_smoke --max-scenarios 1 --max-requests 5 --max-observed-tokens 12000 --timeout 30 --smoke-report evaluation/local_runs/ollama-smoke-retry.json --output evaluation/local_runs/phase3-single-live.json
```

Changed code spans `agents/{approval_recovery,diagnostics,graph,grounding,resolution,state,triage}.py`, `api.py`, `core/{evaluation_budget,llm_provider}.py`, `database/{connection,models}.py`, `rag/retrieval.py`, `tools/base.py`, the Streamlit observability page, `evaluation/{compare,inspect_incident,live_smoke,metrics,operational_baselines,retrieval_benchmark,run_evaluation}.py`, the two development datasets, and `tests/test_phase_3.py`.

Prioritize live clarification and account routing, independently reviewed labels and claim entailment, parity for second-review decisions, and repeated paired live trials. Run Docker volume and non-root checks on a Linux runner before optional feature work.
