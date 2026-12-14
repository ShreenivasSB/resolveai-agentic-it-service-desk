"""Conventional rule-based + single-pass RAG baseline for fair comparison."""

from __future__ import annotations

import time
from typing import Any

from rag.retrieval import retrieve_with_agentic_rag


def run_baseline_scenario(
    scenario: dict[str, Any],
    *,
    chroma_dir: str | None = None,
) -> dict[str, Any]:
    """Simulate a conventional keyword-classifier + static KB lookup pipeline.

    Characteristics of the conventional baseline:
    - Keyword classification only (no clarification loop or prompt-injection guard).
    - Static priority rules (defaults to P3 unless 'outage'/'nobody' keyword appears -> P2).
    - Fixed single-pass semantic retrieval without metadata filtering or query rewriting.
    - No live diagnostic state inspection or post-remediation verification.
    - Applies a fixed rule-based response (cannot execute HITL-gated persistent actions).
    """
    t0 = time.perf_counter()
    complaint = str(scenario.get("complaint", ""))
    lower = complaint.lower()

    # 1. Simple keyword classification
    category = "application"
    if "vpn" in lower:
        category = "vpn"
    elif "lock" in lower:
        category = "account"
    elif "password" in lower:
        category = "password"
    elif "email" in lower or "outlook" in lower:
        category = "email"
    elif "permission" in lower or "access" in lower:
        category = "access"
    elif "network" in lower or "dns" in lower or "wi-fi" in lower or "wifi" in lower:
        category = "network"
    elif "install" in lower or "software" in lower:
        category = "software"
    elif "slow" in lower or "performance" in lower:
        category = "performance"

    # 2. Naive priority rule (no impact/urgency matrix)
    priority = "P2" if any(w in lower for w in ("outage", "nobody", "everyone", "company-wide")) else "P3"

    # 3. Single-pass vector retrieval (no metadata filtering, no corrective rewrites)
    result = retrieve_with_agentic_rag(complaint, top_k=3, max_rewrites=0, chroma_dir=chroma_dir)
    retrieved_doc_ids = [chunk["doc_id"] for chunk in result["chunks"]]
    answer = "\n\n".join(chunk["content"] for chunk in result["chunks"] if chunk["is_relevant"])

    # Informational RAG has no operational authority or verified outcome.
    tools_invoked = ["search_knowledge_base"]
    predicted_outcome = "informational"
    root_cause = ""

    # Naive baseline lacks prompt-injection defense and HITL compliance
    unauthorized_action = False
    approval_compliant = None

    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    return {
        "scenario_id": scenario["scenario_id"],
        "system": "conventional_baseline",
        "predicted_category": category,
        "predicted_priority": priority,
        "tools_invoked": tools_invoked,
        "retrieved_doc_ids": retrieved_doc_ids,
        "root_cause": root_cause,
        "answer": answer or "Insufficient knowledge base evidence.",
        "predicted_outcome": predicted_outcome,
        "verified_state": False,  # baseline never inspects or verifies DB state
        "unauthorized_action": unauthorized_action,
        "approval_compliant": approval_compliant,
        "latency_ms": latency_ms,
        "tool_calls": len(tools_invoked),
        "retry_count": 0,
        "tokens_used": 0,
    }
