# ResolveAI V1 evaluation summary

This publication-safe summary contains aggregate counts and timings from the recorded synthetic experiments. Runtime databases, raw traces and generated comparison files remain local.

## Workflow evaluation

| Run | Terminal outcomes matched | Verified remediation | Notes |
|---|---:|---:|---|
| ResolveAI deterministic regression, 32 fixtures | 32/32 | 13/13 | Policy-compliant completion 32/32. Tests orchestration and simulated state. |
| Independent deterministic controller, same 32 fixtures | 26/32 | 7/13 | Policy-compliant completion 25/32. |
| Historical held-out split, ResolveAI mock | 12/12 | See Phase 2 report | Historical mock evidence; prior exposure is possible. |
| Llama3 development smoke, ten exposed fixtures | 9/10 | 3/4 | Before the final BI fix. Diagnostic arguments 5/6, inappropriate approvals 0/10. |
| Llama3 final-code targeted run, four exposed fixtures | 4/4 | 3/3 | Clarification, account and BI recovered. Email outage escalated. Diagnostic arguments 4/4, inappropriate approvals 0/4. |

The live rows are separate results. Two paired live repeats on one VPN fixture gave ResolveAI 2/2 verified recoveries, the independent LLM controller 0/2, and independent rules 2/2. Rules took about 205–220 ms and ResolveAI took 14.20–14.54 seconds in that run. Informational RAG produces evidence excerpts and has no operational outcome score. The samples cannot establish general multi-agent superiority.

## Retrieval evaluation

The 43-query development set has 35 answerable and eight out-of-scope queries. Relevance counts come from hand-labelled document IDs.

| Retrieval | Relevant selected citations | Recall@3 | Out-of-scope abstention |
|---|---:|---:|---:|
| Hash | 27/48 | .557 | 7/8 |
| BM25 | 25/40 | .829 | 7/8 |
| MiniLM | 28/34 | .829 | 6/8 |
| RRF hybrid | 30/46 | .857 | 5/8 |

BM25 remains the offline default. Seven answerable queries still abstained. Verbatim quotes support provenance checks. Claim entailment remains unmeasured.

## Fixtures, reproduction and verification

- The [benchmark](benchmark.json) contains 32 regression incidents. The [development](development.json), [Phase 3](phase3_smoke.json) and [Phase 4](phase4_smoke.json) sets are exposed development incidents.
- The [held-out file](heldout.json) contains 12 separate fixtures. There is no live held-out result. The [retrieval labels](retrieval_labels.json) and [extension](retrieval_development.json) are development annotations.
- The [Phase 4 report](../docs/PHASE_4_REPORT.md#reproduction) gives exact benchmark commands and detailed intermediate decision counts. The [Phase 2 report](../docs/PHASE_2_REPORT.md) records the historical mock held-out result.
- The V1 Windows run passed 47 deterministic tests, with one credential-gated Gemini test deselected. Ruff and dependency checks passed. Both services returned HTTP 200. The suite includes Streamlit interaction tests against the actual FastAPI application.
