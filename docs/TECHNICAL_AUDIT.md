# ResolveAI Technical Audit

Phase 2 resolved the Windows TestClient stall through a loopback-enabled runner, added embedding identity enforcement and BM25/RRF, and measured a live Ollama smoke and one workflow incident. The table below records the initial findings. Current verification and remaining gaps are in [Phase 2 report](PHASE_2_REPORT.md).

Audit date: 2026-12-13. Scope: source, tests, configuration, evaluation artifacts, and local verification.

## Findings and priorities

| Severity | Finding | Affected area | Status / priority |
|---|---|---|---|
| Critical | Existing published mock comparison treats a read-only single-pass RAG baseline as if it were an autonomous remediation system. Its zero resolution score is structural, not evidence that multi-agent orchestration is superior. | `evaluation/baseline.py`, README | Open: add equally-capable single-agent and rule-workflow baselines before making comparative claims. |
| High | Live Gemini/Ollama failures previously fell through to deterministic mock reasoning, which could make a live-mode run appear successful and could lead to remediation. | `core/llm_provider.py`, agent nodes | Fixed: bounded retries/backoff, provider error metadata, and fail-closed escalation in triage and resolution planning. Live results remain unverified without credentials/daemon. |
| High | Approval requests had no expiry and approval decision/execution used read-then-write transitions vulnerable to concurrent requests. | `api.py`, `agents/graph.py`, `tools/remediation_tools.py`, DB schema | Fixed: configurable expiry, API compare-and-set decision, and conditional execution claim. SQLite remains at-least-once-safe rather than exactly-once across a process crash after a state mutation. |
| High | Vector collections have no persisted embedding model/version/dimension identity. Hash and semantic vectors could be mixed in an existing collection. | `rag/ingestion.py` | Open: require collection metadata validation/rebuild before enabling semantic evaluation. |
| Medium | Retrieval is vector-plus-lexical scoring, not independent BM25 or RRF hybrid retrieval; therefore documentation should not claim a validated hybrid/BM25 evaluation. | `rag/retrieval.py` | Open. |
| Medium | Prompt-injection detection is regex-led. Deterministic allowlists/RBAC protect actions, but indirect-injection and malicious-tool-output adversarial coverage is incomplete. | `core/security.py`, tests | Open: add adversarial tests that assert data/action isolation. |
| Medium | Docker runs as root and has no health checks; local Docker was not available for validation. | Dockerfile, compose | Open. |
| Medium | API tests hang in this Windows environment after FastAPI lifespan/indexing, despite focused workflow tests passing. | `tests/test_api.py` / host | Investigate separately; not represented as passing verification. |
| Low | The supplied workspace is not a Git repository. Branching and commits are impossible here. | workspace | External repository checkout required. |

## Baseline evidence

The initial `pytest -q` invocation resolved to a broken global Anaconda executable (Windows DLL relocation); `ruff` was absent from that interpreter. The project `.venv` contains working `pytest 9.2.0` and `ruff 0.17.6`.

`ruff check .` passes after the changes. Focused workflow verification passed: `8 passed` in `tests/test_workflow_and_hitl.py`. The API/full-suite runs were not completed because the FastAPI test stalls after lifespan initialization on this host; no pass result is claimed.

The existing `evaluation/results_latest.*` artifacts are deterministic mock artifacts only. They do not validate Gemini, Ollama, semantic embeddings, fair single-agent comparison, or production readiness.

## Manual live smoke test

Use an isolated temporary evaluation directory and explicitly opt into live mode. Do not call the result a live benchmark until provider connectivity and model identity have been recorded.

```powershell
$env:RESOLVEAI_LLM_MODE='live'
$env:RESOLVEAI_LLM_PROVIDER='gemini' # or ollama
$env:GOOGLE_API_KEY='...'             # Gemini only; never commit this
.\.venv\Scripts\python.exe -m pytest tests\test_evaluation.py -m integration -q
```

For Ollama, first run the daemon and ensure `RESOLVEAI_OLLAMA_MODEL` is locally available. A provider failure now produces an explicit fail-closed escalation, not a silent live-to-mock substitution.
