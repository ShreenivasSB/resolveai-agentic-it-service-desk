# ResolveAI Phase 2 report

## Findings and changes

- A faulthandler dump located the API test stall in Windows asyncio event-loop construction. Starlette's TestClient waited for AnyIO's blocking portal while asyncio waited inside `socket.socketpair()` in `accept()`. The app lifespan had yet to begin. The existing tests run when the host permits local loopback. The test client and lifespan remain enabled. Installed versions were Python 3.12.4, FastAPI 0.165.2, Starlette 1.10.0, HTTPX 0.29.0 and AnyIO 4.16.0.
- Reviewer decisions use a conditional update and are scoped to the current workflow. The public generic resume route accepts clarification and the previous unbound approval path is closed. Approved parameters, incident, action and target are checked at execution. An uncompleted claim can be retried. An already committed matching action is verified against current persistent state before closure. A separate crash window remains between persisting a reviewer decision and resuming the LangGraph checkpoint. The app and checkpoint DBs have separate transactions.
- Provider failures at triage, diagnosis and resolution planning route to escalation. Live requests use configured timeouts, structured validation, bounded retries and output limits. Missing Gemini credentials surface as live unavailable.
- Chroma collections persist the embedding backend, model name, revision and dimension. Incompatible or legacy unlabelled collections require an explicit rebuild. BM25 reads the same source Markdown directly. RRF combines document scores by rank, metadata filtering remains available, and duplicate or flagged knowledge results are excluded before citation.
- Evaluation no longer invents clarification answers or labels every incomplete run as escalated. The new comparison command creates a fresh database for each operational run and records the dataset hash and configuration. Root cause and tool metrics report eligible denominators. Historical dashboard artifacts were preserved.
- Docker configuration adds a non-root user, build-context exclusions, loopback-only host bindings, persisted API data and both health checks. Linux CI defines a credential-free deterministic test, dependency audit, common credential signature scan and container smoke job. Direct package versions match the local environment. A fully locked transitive dependency graph and execution of Linux CI remain open.

Changed areas include `api.py`, `agents/{graph,state,diagnostics,triage,resolution,verification}.py`, `core/{config,llm_provider}.py`, `tools/remediation_tools.py`, `rag/{embeddings,ingestion,retrieval}.py`, evaluation modules and datasets, the API and workflow tests, dependency and deployment configuration, and the documentation.

## Retrieval comparison

Fifteen manually labelled queries included 12 answerable cases and three out-of-scope cases. Recall is macro-averaged over answerable queries. Precision divides relevant hits by the requested K for each answerable query. Citation correctness is relevant cited document IDs divided by all emitted cited IDs. Times include first-query indexing where applicable.

| Strategy | Recall @1 / @3 / @5 | Precision @1 / @3 / @5 | MRR | Correct citations | Abstentions on out-of-scope | Rewrites | Mean ms |
|---|---|---|---:|---:|---:|---:|---:|
| Hash | .500 / .667 / .833 | .583 / .278 / .200 | .700 | 10/41 | 0/3 | 4/15 | 47.19 |
| BM25 | .708 / .875 / .875 | .833 / .333 / .200 | .903 | 10/28 | 3/3 | 4/15 | 7.96 |
| MiniLM | .875 / .917 / .917 | 1.000 / .361 / .217 | 1.000 | 12/33 | 0/3 | 3/15 | 212.43 |
| RRF | .875 / .875 / .875 | 1.000 / .333 / .200 | 1.000 | 12/47 | 0/3 | 3/15 | 214.70 |

BM25 is the offline default because this sample favored it for abstention and measured latency. MiniLM had marginally higher citation relevance (12/33 compared with BM25's 10/28) and used revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` at 384 dimensions. The sample is small and evidence thresholds still produce substantial irrelevant citation rates.

## Architectural comparison

The prior historical mock report measured 32/32 verified workflow outcomes for ResolveAI and 10/32 for an informational baseline that was scored on operational outcomes. The Phase 2 informational variant issues a single retrieval and returns evidence excerpts. Its operational resolution score is inapplicable. The single-persona variant and deterministic rules use the same LangGraph controller and tool policies. Single-persona mock decisions are identical to ResolveAI mock decisions, so this run cannot measure an advantage from agent specialization.

| Variant | Verified resolutions | Correct escalations | Correct terminal outcomes | Average ms | P95 ms | Mean logged tool calls |
|---|---:|---:|---:|---:|---:|---:|
| Informational RAG | N/A | N/A | N/A | 9.34 | 20.68 | 1.00 |
| Single persona, mock | 13/13 | 19/19 | 32/32 | 88.61 | 272.61 | 12.50 |
| Deterministic workflow | 13/13 | 19/19 | 32/32 | 103.14 | 192.66 | 12.25 |
| ResolveAI, mock | 13/13 | 19/19 | 32/32 | 115.35 | 178.72 | 12.50 |

Each operational variant also matched 12/12 outcomes in the held-out file and 7/8 in the new development split. The three files contain no exact duplicate complaints after lowercasing and trimming. The existing held-out file's authorship and past exposure limit what this check can establish.

Ollama `llama3:latest` returned valid structured output on both smoke requests. The first missed the VPN class and used 107 tokens. The revised smoke classified the incident correctly and used 152 tokens in 13.58 seconds. The one-case live workflow classified a VPN issue as network and escalated. It used 2,791 tokens, took 136.71 seconds and made eight logged tool calls. Verified resolution was 0/1. Gemini credentials were absent. API cost was not measured.

## Reproduction and verification

Run the API tests on Windows where loopback sockets are permitted. Under a socket-restricted sandbox use an approved unrestricted test runner. The diagnostic command is `python -m pytest tests/test_api.py -vv -s -o faulthandler_timeout=5`.

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q -o faulthandler_timeout=75
$env:RESOLVEAI_EMBEDDING_REVISION='1110a243fdf4706b3f48f1d95db1a4f5529b4d41'
# Set RESOLVEAI_TRY_HF_DOWNLOAD=true if the model is missing and networking is available.
.\.venv\Scripts\python.exe -m evaluation.retrieval_benchmark --output evaluation/local_runs/retrieval.json
.\.venv\Scripts\python.exe -m evaluation.compare --provider mock --retrieval bm25 --output evaluation/local_runs/architectures.json
$env:RESOLVEAI_OLLAMA_MODEL='llama3:latest'
.\.venv\Scripts\python.exe -m evaluation.live_smoke --provider ollama --timeout 60 --output evaluation/local_runs/ollama-smoke-retry.json
$env:RESOLVEAI_LLM_MAX_RETRIES='0'
.\.venv\Scripts\python.exe -m evaluation.compare --provider ollama --architecture resolveai_agentic --max-scenarios 1 --timeout 60 --smoke-report evaluation/local_runs/ollama-smoke-retry.json --output evaluation/local_runs/ollama-benchmark.json
```

For Gemini, supply `GOOGLE_API_KEY` in your local environment and use `--provider gemini` for both commands, with corresponding Gemini output paths. For an explicit vector index rebuild after changing embedding models, run `python -m rag.ingestion --rebuild` against the intended Chroma directory.

Ruff and `pip check` passed. The deterministic suite returned `31 passed, 1 deselected in 65.39s`. The deselected test is the existing credential-gated Gemini integration test. The security assertions inspect the persisted account and approval rows. They cover one winner in a reviewer race and one winner in a remediation race, expired approval execution, parameter and incident mismatch, replay and restart behavior. Live Uvicorn and Streamlit health probes on ports 18970 and 18971 each returned HTTP 200. The local common credential-signature scan found no matches. Docker was absent. The workspace has no Git metadata and Git write operations were not performed.

## Remaining work

There are 52 incident scenarios across development, regression and held-out datasets. Expand with new fault combinations and independently adjudicated labels. Add a genuinely independent tool-calling loop and independent rules, then compare both with repeated live cases against the same policy harness. Add unsupported-claim scoring and provider-specific cost accounting. Provider retries and separate input/output counts are captured when available, but the recorded Ollama benchmark predates those fields. The comparison's observed-token stop is checked between incidents and can overshoot during an incident. Validate migration and approval reconciliation under concurrent multi-process restarts and exercise both Docker health checks on Linux. These priorities precede SLA, correlation and rollback features.
