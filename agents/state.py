"""Persistent LangGraph state schema and node trace helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, TypedDict

if TYPE_CHECKING:
    from core.llm_provider import LLMInvocationResult


class ResolveAIState(TypedDict, total=False):
    """Stateful workflow schema persisted across checkpoints in SQLite."""

    # Identifiers
    session_id: str
    workflow_id: str
    incident_id: int
    incident_number: str
    employee_code: str
    db_url: str | None
    chroma_dir: str | None
    architecture: str

    # Complaint & Clarification
    original_complaint: str
    clarification_responses: list[str]
    clarification_question: str | None
    needs_clarification: bool

    # Triage & Planning (Agent 1)
    incident_classification: str
    impact: str
    urgency: str
    priority: str
    target_service_code: str | None
    target_app_code: str | None
    investigation_plan: list[str]
    selected_tools: list[str]

    # Knowledge & Diagnostics (Agent 2)
    diagnostic_results: dict[str, Any]
    retrieved_documents: list[dict[str, Any]]
    kb_citations: list[str]
    probable_root_cause: str
    evidence_verification_results: dict[str, Any]
    follow_up_tools: list[str]

    # Resolution & Risk Assessment (Agent 3)
    proposed_remediation: dict[str, Any] | None
    unsupported_proposal_count: int
    risk_classification: str
    requires_approval: bool
    approval_id: int | None
    approval_code: str | None
    approval_action_hash: str | None
    approval_status: str  # none | pending | approved | rejected | investigate_more
    review_comment: str | None
    reviewer_id: str | None

    # Execution & Verification (Agent 4)
    execution_results: dict[str, Any]
    verification_results: dict[str, Any]
    retry_count: int
    rag_retry_count: int
    iteration_count: int

    # Governance, Escalation & Final Output
    prompt_injection_detected: bool
    escalation_reason: str | None
    escalation_group: str | None
    final_resolution: str | None
    workflow_status: str
    execution_metrics: dict[str, Any]
    node_trace: list[dict[str, Any]]
    error_info: str | None


def append_trace(
    state: ResolveAIState,
    node_name: str,
    summary: str,
    duration_ms: float = 0.0,
    tokens: int = 0,
    *,
    provider: LLMInvocationResult | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return updated node_trace list and execution_metrics dict without mutating inputs."""
    trace = list(state.get("node_trace") or [])
    trace.append(
        {
            "node": node_name,
            "summary": summary,
            "duration_ms": round(duration_ms, 2),
            "tokens": tokens,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )
    metrics = dict(state.get("execution_metrics") or {})
    metrics["total_tokens"] = int(metrics.get("total_tokens", 0)) + tokens
    metrics["steps_executed"] = len(trace)
    if provider is not None:
        trace[-1]["provider_mode"] = provider.mode_used
        trace[-1]["llm_requests"] = provider.requests
        trace[-1]["provider_retries"] = provider.retries
        trace[-1]["provider_error"] = provider.provider_error
        for field in ("input_tokens", "output_tokens"):
            count = getattr(provider, field)
            if count is not None:
                trace[-1][field] = count
                metrics[field] = int(metrics.get(field, 0)) + count
        metrics["provider_retries"] = int(metrics.get("provider_retries", 0)) + provider.retries
        metrics["llm_requests"] = int(metrics.get("llm_requests", 0)) + provider.requests
    return trace, metrics
