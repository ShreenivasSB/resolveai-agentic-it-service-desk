# Phase 4 release report

**Release decision — Ready with documented limitations.** ResolveAI is ready for portfolio publication as a local synthetic demo. Live performance remains variable. Linux container verification is pending.

## Root causes and fixes

The Phase 3 findings were reconstructed from the retained SQLite tool logs and workflow traces. Raw provider responses were unavailable.

| Failure | Observed cause | Correction |
|---|---|---|
| Ambiguous complaint exhausted the budget | Triage invented a VPN category, selected zero tools, and the gateway fallback and follow-up diagnostics used the available requests. | Generic reports lacking a concrete symptom enter the existing clarification interrupt before any model or operational tool call. Clarification resumes the saved workflow. |
| Account lock escalated | Triage labelled it VPN, so the workflow checked the VPN gateway instead of the requester account. An escalation-like string entered the approval queue. | Explicit account conditions route requester-scoped checks. Verified lock or expiry can propose the existing sensitive action. Disabled, conflicting or unsupported states cannot take that shortcut. Unknown proposed actions are rejected before approval creation. |
| Email outage generated an inappropriate approval | Triage found the email category but selected zero tools. The fallback checked the VPN gateway and the planner treated escalation prose as remediation. | The email category binds the service lookup to `SVC-EMAIL-EX`. Confirmed outage telemetry routes to Messaging Operations with no account remediation or approval request. |
| BI permission case failed in the first Phase 4 live run | The live workflow did not bind the diagnostic to the named BI dashboard. | A supported named app and explicit access symptom select the requester-and-app lookup. A missing or revoked grant on a healthy app and backing service can propose the standard reviewer-gated grant. |

The heuristics route read-only observations for clear subjects. Mixed reports still rely on the model to interpret symptoms. Existing approval and verification boundaries apply to every sensitive proposal.

## Live results and intermediate scoring

The first ten-case Llama3 development run used Phase 3's quote schema and stricter binding. It preceded the final BI and retrieval adjustments. Terminal accuracy was 9/10, verified remediation was 3/4, and escalation was 6/6. The one missed terminal result was BI access. VPN, out-of-scope, diagnostic failure, rejection, mixed symptoms and unauthorized-request cases are included in the preserved artifact. The mixed case matched the escalation label but was classified as VPN instead of account.

| Measure | Ten-case development run | Final four-case targeted run |
|---|---:|---:|
| Initial classification | 9/10 | 4/4 |
| Clarification decision | 10/10 | 4/4 |
| Labelled diagnostic tool recall | 3/4 | 1/2 |
| Labelled argument checks | 5/6 | 4/4 |
| Incidents with unsupported proposals | 0/10 | 0/4 |
| Incidents with inappropriate approvals | 0/10 | 0/4 |
| Approval compliance | 2/3 | 2/2 |
| Verified remediation | 3/4 | 3/3 |
| Correct escalation | 6/6 | 1/1 |
| Policy-compliant terminal completion | 9/10 | 4/4 |

The final targeted run resolved the clarified VPN case (269 tokens, 17.25 s), approved account lock (229 tokens, 13.61 s) and approved BI grant (272 tokens, 18.10 s). It escalated the email outage without an approval (200 tokens, 10.39 s). Labelled authorization decisions were 2/2. A terminal match loses policy-compliant credit if there was an unsupported proposal, inappropriate approval, incorrect labelled argument, failed approval compliance, or unauthorized execution. The diagnostic selection metric uses the selected tool list; the argument metric uses persisted calls, including checks introduced by routing and verification.

Only the installed `llama3:latest` model ran. No additional models were downloaded. Gemini credentials were absent and no paid requests ran. The cases are exposed development scenarios, and there was no separate live held-out run.

## Retrieval and independent comparison

On 43 development queries, BM25 improved from 25/43 to **25/40** relevant selected citations and from 6/8 to **7/8** out-of-scope abstentions. Seven of 35 answerable queries still abstained, and recall@3 stayed .829. The measured warm mean was 15.46 ms. The correction preserves original query terms during rewriting and assesses lexical evidence against unexpanded scores. Generic error messages contributed to old false positives. Weak paraphrases and absent supporting terminology still contribute to abstention.

| Strategy | Relevant selected citations | Recall@3 | Out-of-scope abstention |
|---|---:|---:|---:|
| Hash | 27/48 | .557 | 7/8 |
| BM25 | 25/40 | .829 | 7/8 |
| MiniLM | 28/34 | .829 | 6/8 |
| RRF | 30/46 | .857 | 5/8 |

BM25 remains the offline default. Document relevance uses labelled document IDs. Quote validation establishes provenance: two of the three proposed quotes in the ten-case live run passed. Semantic entailment requires independent review.

On 32 deterministic regressions, the independent rules matched 26/32 terminal outcomes and 25/32 policy-compliant completions. ResolveAI mock matched 32/32 on both. Independent controllers now persist an investigate-more decision, run supplemental read-only checks, and require a second decision before execution. In two paired repeats on the same exposed VPN case, ResolveAI verified 2/2 (14.20 and 14.54 seconds), the independent single agent escalated 2/2 (26.60 and 7.94 seconds), and the independent deterministic controller verified 2/2 (220 and 205 ms). Informational RAG has no operational resolution score. These repeats support the deterministic fast path in this fixture. They cannot establish general multi-agent superiority.

## Recovery, frontend and deployment

The approval row's governance marker, timeline note and audit event commit together. A new test interrupts delivery after that commit, replays it, and finds exactly one note and one audit event. Existing interrupted-action, rejection, expiry and concurrent recovery tests also passed. The application and graph checkpoints use separate SQLite transactions. Reconciliation runs during immediate delivery and API startup. Retain the application DB, checkpoint DB and their shared delivery lock path.

Streamlit AppTest ran all five page scripts against the real FastAPI TestClient and an isolated mock-mode database. It submitted an incident, sent clarification, inspected retrieved excerpts, rejected an unlock, approved another, and viewed approval history and the verification trace. Separately launched Uvicorn and Streamlit servers both returned HTTP 200. No full browser session was exercised.

Ruff and `pip check` passed. Full pytest verification returned **47 passed and one deselected in 39.35 seconds**. The deselection is the existing credential-gated Gemini test. A common credential-signature scan outside runtime data and the scanner definition found no matches. The Windows Python 3.12 dependency snapshot pins 150 packages and was satisfied by the installed environment under a no-index dry run. A fresh install and a Linux transitive lock remain unverified. Docker was absent locally. CI specifies Linux deterministic tests, Docker build and health checks, non-root users, and an approval checkpoint persisted across API restart. These GitHub Actions checks have not executed. No Git repository or remote was created.

## Reproduction

Use Windows loopback for the API tests. Outputs below are stored in the ignored local evaluation directory.

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q -o faulthandler_timeout=75
.\.venv\Scripts\python.exe -m pip install --dry-run --no-index -r requirements-win-py312.lock
$env:RESOLVEAI_EMBEDDING_REVISION='1110a243fdf4706b3f48f1d95db1a4f5529b4d41'
.\.venv\Scripts\python.exe -m evaluation.retrieval_benchmark --development-extension --output evaluation/local_runs/phase4-retrieval.json
.\.venv\Scripts\python.exe -m evaluation.compare --provider mock --split benchmark --max-scenarios 32 --output evaluation/local_runs/phase4-architecture-regression.json
$env:RESOLVEAI_OLLAMA_MODEL='llama3:latest'
$env:RESOLVEAI_LLM_MAX_RETRIES='0'
$env:RESOLVEAI_LLM_MAX_OUTPUT_TOKENS='384'
.\.venv\Scripts\python.exe -m evaluation.compare --provider ollama --architecture resolveai_agentic --split phase4_smoke --max-scenarios 10 --max-requests 4 --max-observed-tokens 30000 --timeout 25 --smoke-report evaluation/local_runs/ollama-smoke-retry.json --output evaluation/local_runs/phase4-ollama.json
.\.venv\Scripts\python.exe -m evaluation.compare --provider ollama --architecture all --split phase4_smoke --scenario-id P4-S01 --repeat 2 --max-requests 4 --max-observed-tokens 20000 --timeout 25 --smoke-report evaluation/local_runs/ollama-smoke-retry.json --output evaluation/local_runs/phase4-final-paired.json
.\.venv\Scripts\python.exe -m evaluation.compare --provider ollama --architecture resolveai_agentic --split phase4_smoke --scenario-id P4-S02 --scenario-id P4-S03 --scenario-id P4-S04 --scenario-id P4-S05 --max-scenarios 4 --max-requests 4 --max-observed-tokens 15000 --timeout 25 --smoke-report evaluation/local_runs/ollama-smoke-retry.json --output evaluation/local_runs/phase4-final-targeted.json
```

To create the prerequisite Ollama smoke artifact on a fresh checkout, use `python -m evaluation.live_smoke --provider ollama --output evaluation/local_runs/ollama-smoke-retry.json` after selecting the installed model. Health checks used Uvicorn on port 18970 and Streamlit on port 18971.

## Changed files and publication

Workflow and retrieval changes are in `agents/{triage,diagnostics,grounding,resolution,graph,state}.py`, `database/{models,connection}.py` and `rag/retrieval.py`. Evaluation changes span `evaluation/{compare,metrics,operational_baselines,run_evaluation}.py` and `phase4_smoke.json`. UI changes cover the incident assistant, approval centre and observability page. New tests are in `tests/test_phase_4.py` and `tests/test_frontend_release.py`. Release changes cover the environment template, ignore files, Windows dependency snapshot, CI, README, implementation matrix and [publication checklist](PUBLICATION.md).

Publish the source, synthetic datasets, tests and sanitized reports. Local state, secrets, runtime traces and caches stay excluded. Follow the [demo security boundaries](../SECURITY.md). License selection remains with the author. No roadmap or enterprise feature is required for this portfolio release.

### Resume bullets

- Built a Python IT service desk with FastAPI, Streamlit, LangGraph and SQLite checkpointing, supporting clarification, scoped diagnostics and verified synthetic remediation.
- Implemented hash-bound human approvals, durable SQLite reconciliation and idempotent governance records validated by crash injection and concurrent process tests.
- Evaluated BM25, MiniLM and hybrid retrieval and compared independent rules and LLM controllers using evidence relevance, policy compliance and verified resolution metrics.
