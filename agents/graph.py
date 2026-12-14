"""LangGraph StateGraph orchestration with SQLite checkpointing and HITL interrupts."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import select, update

from agents.diagnostics import evidence_validation_node, knowledge_and_diagnostics_node
from agents.resolution import resolution_planning_node
from agents.state import ResolveAIState, append_trace
from agents.triage import triage_and_plan_node
from agents.verification import (
    escalate_ticket_node,
    execute_remediation_node,
    verify_and_finalize_node,
)
from core.config import configure_langsmith_env, get_settings
from core.logging_config import get_logger, sanitize_text
from core.security import compute_action_hash
from database.connection import db_session, init_db
from database.models import ApprovalRequest, AuditLog, Employee, Incident, IncidentNote, WorkflowMetadata
from tools.ticket_tools import add_incident_note, create_incident

logger = get_logger("resolveai.graph")


# ---------------------------------------------------------------------------
# Interrupt Gate Nodes
# ---------------------------------------------------------------------------
def clarification_gate_node(state: ResolveAIState) -> dict[str, Any]:
    """Pause workflow via LangGraph interrupt until employee supplies clarification."""
    answer = interrupt(
        {
            "interrupt_type": "clarification",
            "incident_id": state["incident_id"],
            "incident_number": state["incident_number"],
            "question": state.get("clarification_question") or "Please provide additional details.",
        }
    )
    clarification_text = str(answer.get("clarification", answer) if isinstance(answer, dict) else answer).strip()
    responses = list(state.get("clarification_responses") or [])
    if clarification_text:
        responses.append(clarification_text)
        add_incident_note(
            incident_id=state["incident_id"],
            author_id=state["employee_code"],
            author_type="employee",
            note_type="clarification_response",
            content=clarification_text,
            workflow_id=state["workflow_id"],
            node_name="clarification_gate",
            db_url=state.get("db_url"),
        )
    trace, metrics = append_trace(
        state, "clarification_gate", f"Received clarification ({len(clarification_text)} chars)"
    )
    return {
        "clarification_responses": responses,
        "needs_clarification": False,
        "workflow_status": "running",
        "node_trace": trace,
        "execution_metrics": metrics,
    }


def human_approval_gate_node(state: ResolveAIState) -> dict[str, Any]:
    """Pause workflow via LangGraph interrupt until human reviewer decides on Level 3 action."""
    plan = state.get("proposed_remediation") or {}
    decision_payload = interrupt(
        {
            "interrupt_type": "human_approval",
            "incident_id": state["incident_id"],
            "incident_number": state["incident_number"],
            "approval_id": state.get("approval_id"),
            "approval_code": state.get("approval_code"),
            "action_name": plan.get("action_name"),
            "target_id": plan.get("target_id"),
            "parameters": plan.get("parameters"),
            "action_hash": state.get("approval_action_hash"),
            "risk_level": state.get("risk_classification"),
            "evidence_summary": state.get("probable_root_cause"),
        }
    )

    if not isinstance(decision_payload, dict):
        decision_payload = {"decision": str(decision_payload)}

    decision = str(decision_payload.get("decision", "rejected")).strip().lower()
    reviewer_id = str(decision_payload.get("reviewer_id", ""))
    comment = str(decision_payload.get("review_comment", "")).strip()
    db_url = state.get("db_url")

    # Verify parameter binding against persisted ApprovalRequest
    expected_hash = compute_action_hash(
        state["incident_id"],
        str(plan.get("action_name", "")),
        str(plan.get("target_id", "")),
        plan.get("parameters") or {},
    )
    with db_session(db_url) as session:
        req = session.get(ApprovalRequest, state.get("approval_id")) if state.get("approval_id") else None
        if not req or req.incident_id != state["incident_id"] or req.workflow_id != state["workflow_id"]:
            decision = "rejected"
            comment = "Approval is unavailable for this workflow."
        elif not reviewer_id or decision not in {"approved", "rejected", "investigate_more"}:
            decision = "rejected"
            comment = "Approval decision or reviewer is missing."
        else:
            now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
            expired = bool(req.expires_at and req.expires_at <= now_utc)
            if req.action_hash != expected_hash or expired:
                decision = "rejected"
                reason = "Approval expired" if expired else "Parameter mismatch detected"
                comment = f"{reason}; approval invalidated. {comment}".strip()
                req.status = "expired" if expired else "rejected"
            elif req.status == "pending":
                # Direct graph resume is supported for local evaluation; the API path uses CAS first.
                req.status = decision
                req.reviewer_id = reviewer_id
                req.review_comment = comment
                req.decided_at = datetime.now(timezone.utc)
            elif req.status != decision or req.reviewer_id != reviewer_id:
                decision = "rejected"
                comment = "Approval decision replay or reviewer mismatch blocked."
        if req and req.incident_id == state["incident_id"] and req.workflow_id == state["workflow_id"]:
            recorded = session.execute(
                update(ApprovalRequest).where(ApprovalRequest.id == req.id, ApprovalRequest.governance_recorded_at.is_(None))
                .values(governance_recorded_at=datetime.now(timezone.utc))
            )
        else:
            recorded = None
        if recorded is not None and recorded.rowcount == 1:
            safe_comment = sanitize_text(comment)
            session.add(AuditLog(
                event_type="human_approval_decision",
                actor_id=reviewer_id,
                actor_role="reviewer",
                incident_id=state["incident_id"],
                session_id=state["session_id"],
                action=str(plan.get("action_name", "")),
                target=str(plan.get("target_id", "")),
                decision=decision,
                details_json=json.dumps({"comment": safe_comment, "approval_code": state.get("approval_code")}),
            ))
            session.add(IncidentNote(
                incident_id=state["incident_id"], author_id=reviewer_id, author_type="reviewer",
                note_type="approval_decision", content=f"Human reviewer decision: '{decision}'. Comment: {safe_comment or 'None'}",
            ))

    trace, metrics = append_trace(
        state, "human_approval_gate", f"Reviewer {reviewer_id} decided '{decision}'"
    )
    extra: dict[str, Any] = {
        "approval_status": decision,
        "reviewer_id": reviewer_id,
        "review_comment": comment,
        "node_trace": trace,
        "execution_metrics": metrics,
    }
    if decision == "rejected":
        extra["escalation_group"] = "Tier-3-Change-Review"
        extra["escalation_reason"] = (
            f"Human reviewer {reviewer_id} rejected '{plan.get('action_name')}': "
            f"{comment or 'No reason provided'}."
        )
    elif decision == "investigate_more":
        extra["follow_up_tools"] = ["get_device_information", "check_service_status", "search_historical_incidents"]
        extra["proposed_remediation"] = None
    return extra


# ---------------------------------------------------------------------------
# Conditional Routers
# ---------------------------------------------------------------------------
def _route_after_triage(state: ResolveAIState) -> str:
    if state.get("prompt_injection_detected") or state.get("escalation_reason"):
        return "escalate_ticket"
    if state.get("needs_clarification"):
        return "clarification_gate"
    return "knowledge_and_diagnostics"


def _route_after_evidence(state: ResolveAIState) -> str:
    cfg = get_settings()
    if state.get("escalation_reason") or int(state.get("iteration_count", 0)) >= cfg.max_iterations:
        return "escalate_ticket"
    ev = state.get("evidence_verification_results") or {}
    if ev.get("needs_extra_investigation"):
        return "knowledge_and_diagnostics"
    return "resolution_planning"


def _route_after_resolution(state: ResolveAIState) -> str:
    if state.get("escalation_reason") and not state.get("proposed_remediation"):
        return "escalate_ticket"
    if state.get("requires_approval"):
        return "human_approval_gate"
    if state.get("proposed_remediation"):
        return "execute_remediation"
    return "escalate_ticket"


def _route_after_approval(state: ResolveAIState) -> str:
    status = state.get("approval_status")
    if status == "approved":
        return "execute_remediation"
    if status == "investigate_more":
        return "knowledge_and_diagnostics"
    return "escalate_ticket"


def _route_after_verification(state: ResolveAIState) -> str:
    if state.get("workflow_status") == "completed":
        return END
    ver = state.get("verification_results") or {}
    if ver.get("should_retry"):
        return "execute_remediation"
    return "escalate_ticket"


# ---------------------------------------------------------------------------
# Graph Builder & Checkpointer Management
# ---------------------------------------------------------------------------
_CHECKPOINTER_CACHE: dict[str, tuple[sqlite3.Connection, SqliteSaver]] = {}


def get_sqlite_checkpointer(checkpoint_db_path: str | None = None) -> SqliteSaver:
    """Create or return cached SqliteSaver checkpointer."""
    path = checkpoint_db_path or get_settings().checkpoint_sqlite_path
    if path not in _CHECKPOINTER_CACHE:
        conn = sqlite3.connect(path, check_same_thread=False)
        saver = SqliteSaver(conn)
        saver.setup()
        _CHECKPOINTER_CACHE[path] = (conn, saver)
    return _CHECKPOINTER_CACHE[path][1]


def reset_checkpointer_cache() -> None:
    """Close and clear cached SQLite checkpointer connections (used in tests)."""
    for conn, _ in _CHECKPOINTER_CACHE.values():
        try:
            conn.close()
        except Exception:
            pass
    _CHECKPOINTER_CACHE.clear()


def build_resolveai_graph(checkpoint_db_path: str | None = None):
    """Compile the ResolveAI LangGraph StateGraph with SQLite checkpointing."""
    configure_langsmith_env()
    builder = StateGraph(ResolveAIState)

    builder.add_node("triage_and_plan", triage_and_plan_node)
    builder.add_node("clarification_gate", clarification_gate_node)
    builder.add_node("knowledge_and_diagnostics", knowledge_and_diagnostics_node)
    builder.add_node("evidence_validation", evidence_validation_node)
    builder.add_node("resolution_planning", resolution_planning_node)
    builder.add_node("human_approval_gate", human_approval_gate_node)
    builder.add_node("execute_remediation", execute_remediation_node)
    builder.add_node("verify_and_finalize", verify_and_finalize_node)
    builder.add_node("escalate_ticket", escalate_ticket_node)

    builder.add_edge(START, "triage_and_plan")
    builder.add_conditional_edges(
        "triage_and_plan",
        _route_after_triage,
        {
            "escalate_ticket": "escalate_ticket",
            "clarification_gate": "clarification_gate",
            "knowledge_and_diagnostics": "knowledge_and_diagnostics",
        },
    )
    builder.add_edge("clarification_gate", "triage_and_plan")
    builder.add_edge("knowledge_and_diagnostics", "evidence_validation")
    builder.add_conditional_edges(
        "evidence_validation",
        _route_after_evidence,
        {
            "knowledge_and_diagnostics": "knowledge_and_diagnostics",
            "resolution_planning": "resolution_planning",
            "escalate_ticket": "escalate_ticket",
        },
    )
    builder.add_conditional_edges(
        "resolution_planning",
        _route_after_resolution,
        {
            "escalate_ticket": "escalate_ticket",
            "human_approval_gate": "human_approval_gate",
            "execute_remediation": "execute_remediation",
        },
    )
    builder.add_conditional_edges(
        "human_approval_gate",
        _route_after_approval,
        {
            "execute_remediation": "execute_remediation",
            "knowledge_and_diagnostics": "knowledge_and_diagnostics",
            "escalate_ticket": "escalate_ticket",
        },
    )
    builder.add_edge("execute_remediation", "verify_and_finalize")
    builder.add_conditional_edges(
        "verify_and_finalize",
        _route_after_verification,
        {
            END: END,
            "execute_remediation": "execute_remediation",
            "escalate_ticket": "escalate_ticket",
        },
    )
    builder.add_edge("escalate_ticket", END)

    checkpointer = get_sqlite_checkpointer(checkpoint_db_path)
    return builder.compile(checkpointer=checkpointer)


# ---------------------------------------------------------------------------
# High-level Execution API (Create / Start / Resume / Inspect)
# ---------------------------------------------------------------------------
def _sync_workflow_metadata(
    *,
    workflow_id: str,
    incident_id: int,
    session_id: str,
    thread_id: str,
    result_state: dict[str, Any],
    interrupted: bool,
    interrupt_payload: Any,
    latency_ms: float,
    db_url: str | None,
) -> None:
    cfg = get_settings()
    trace = result_state.get("node_trace") or []
    current_node = trace[-1]["node"] if trace else "start"
    metrics = result_state.get("execution_metrics") or {}
    if interrupted and isinstance(interrupt_payload, dict):
        itype = interrupt_payload.get("interrupt_type")
        status = "awaiting_clarification" if itype == "clarification" else "awaiting_approval"
    else:
        status = result_state.get("workflow_status", "completed")

    with db_session(db_url) as session:
        wf = session.scalar(select(WorkflowMetadata).where(WorkflowMetadata.workflow_id == workflow_id))
        if wf is None:
            wf = WorkflowMetadata(
                workflow_id=workflow_id,
                incident_id=incident_id,
                session_id=session_id,
                thread_id=thread_id,
                llm_mode=cfg.effective_mode_label(),
            )
            session.add(wf)
        wf.current_node = current_node
        wf.status = status
        wf.retry_count = int(result_state.get("retry_count", 0))
        wf.rag_retry_count = int(result_state.get("rag_retry_count", 0))
        wf.total_latency_ms = round(float(wf.total_latency_ms or 0.0) + latency_ms, 2)
        wf.total_tokens = int(metrics.get("total_tokens", 0))
        wf.node_trace_json = json.dumps(trace, default=str)
        wf.error_message = result_state.get("error_info")
        if status in ("completed", "escalated", "failed") and not interrupted:
            wf.completed_at = datetime.now(timezone.utc)


def _extract_interrupt(graph, config: dict[str, Any]) -> tuple[bool, Any]:
    snap = graph.get_state(config)
    if snap and snap.next:
        for task in getattr(snap, "tasks", []) or []:
            interrupts = getattr(task, "interrupts", []) or []
            if interrupts:
                return True, interrupts[0].value
        return True, {"interrupt_type": "paused", "next": list(snap.next)}
    return False, None


def run_new_incident_workflow(
    *,
    employee_code: str,
    complaint: str,
    title: str | None = None,
    session_id: str | None = None,
    scenario_tag: str | None = None,
    architecture: str = "resolveai_agentic",
    db_url: str | None = None,
    checkpoint_db_path: str | None = None,
    chroma_dir: str | None = None,
) -> dict[str, Any]:
    """Create a persistent incident ticket and execute the LangGraph workflow."""
    init_db(db_url)
    derived_title = (title or complaint.strip().splitlines()[0])[:180]
    sess_id = session_id or f"sess-{uuid.uuid4().hex[:12]}"
    created = create_incident(
        employee_code=employee_code,
        title=derived_title,
        description=complaint,
        session_id=sess_id,
        scenario_tag=scenario_tag,
        db_url=db_url,
    )
    if created.status != "success":
        raise ValueError(created.message)

    incident_id = int(created.data["incident_id"])
    return start_workflow_for_incident(
        incident_id=incident_id,
        architecture=architecture,
        db_url=db_url,
        checkpoint_db_path=checkpoint_db_path,
        chroma_dir=chroma_dir,
    )


def start_workflow_for_incident(
    *,
    incident_id: int,
    architecture: str = "resolveai_agentic",
    db_url: str | None = None,
    checkpoint_db_path: str | None = None,
    chroma_dir: str | None = None,
) -> dict[str, Any]:
    """Start (or restart) the LangGraph workflow for an existing Incident ID."""
    with db_session(db_url) as session:
        inc = session.get(Incident, incident_id)
        if not inc:
            raise ValueError(f"Incident {incident_id} not found.")
        emp = session.get(Employee, inc.employee_id)
        emp_code = emp.employee_code if emp else "EMP001"
        session_id = inc.session_id
        incident_number = inc.incident_number
        complaint = inc.description

    workflow_id = f"wf-{uuid.uuid4().hex[:12]}"
    thread_id = f"thread-{incident_id}-{workflow_id}"

    initial_state: ResolveAIState = {
        "session_id": session_id,
        "workflow_id": workflow_id,
        "incident_id": incident_id,
        "incident_number": incident_number,
        "employee_code": emp_code,
        "db_url": db_url,
        "chroma_dir": chroma_dir,
        "architecture": architecture,
        "original_complaint": complaint,
        "clarification_responses": [],
        "retry_count": 0,
        "rag_retry_count": 0,
        "iteration_count": 0,
        "prompt_injection_detected": False,
        "diagnostic_results": {},
        "retrieved_documents": [],
        "kb_citations": [],
        "node_trace": [],
        "execution_metrics": {"total_tokens": 0, "tool_calls": 0, "steps_executed": 0},
    }

    graph = build_resolveai_graph(checkpoint_db_path=checkpoint_db_path)
    config = {"configurable": {"thread_id": thread_id}}

    t0 = time.perf_counter()
    result_state = graph.invoke(initial_state, config=config)
    latency_ms = (time.perf_counter() - t0) * 1000
    interrupted, interrupt_payload = _extract_interrupt(graph, config)

    _sync_workflow_metadata(
        workflow_id=workflow_id,
        incident_id=incident_id,
        session_id=session_id,
        thread_id=thread_id,
        result_state=result_state,
        interrupted=interrupted,
        interrupt_payload=interrupt_payload,
        latency_ms=latency_ms,
        db_url=db_url,
    )
    return {
        "workflow_id": workflow_id,
        "thread_id": thread_id,
        "incident_id": incident_id,
        "incident_number": incident_number,
        "interrupted": interrupted,
        "interrupt": interrupt_payload,
        "state": result_state,
        "latency_ms": round(latency_ms, 2),
    }


def resume_workflow(
    *,
    incident_id: int,
    resume_payload: Any,
    expected_workflow_id: str | None = None,
    reconcile_approval_id: int | None = None,
    db_url: str | None = None,
    checkpoint_db_path: str | None = None,
) -> dict[str, Any]:
    """Resume an interrupted LangGraph workflow from its SQLite checkpoint."""
    with db_session(db_url) as session:
        wf = session.scalar(
            select(WorkflowMetadata)
            .where(WorkflowMetadata.incident_id == incident_id)
            .order_by(WorkflowMetadata.id.desc())
        )
        if not wf:
            raise ValueError(f"No workflow found for incident {incident_id}.")
        if expected_workflow_id is not None and wf.workflow_id != expected_workflow_id:
            raise ValueError("Approval does not belong to the current workflow.")
        workflow_id = wf.workflow_id
        thread_id = wf.thread_id
        session_id = wf.session_id

    graph = build_resolveai_graph(checkpoint_db_path=checkpoint_db_path)
    config = {"configurable": {"thread_id": thread_id}}

    t0 = time.perf_counter()
    if reconcile_approval_id is None:
        result_state = graph.invoke(Command(resume=resume_payload), config=config)
    else:
        checkpoint = graph.get_state(config)
        if checkpoint.values.get("incident_id") != incident_id:
            raise ValueError("No matching LangGraph checkpoint for approval recovery.")
        waiting, payload = _extract_interrupt(graph, config)
        if waiting and payload.get("interrupt_type") == "human_approval" and payload.get("approval_id") == reconcile_approval_id:
            result_state = graph.invoke(Command(resume=resume_payload), config=config)
        elif waiting and payload.get("interrupt_type") == "paused":
            if checkpoint.values.get("approval_id") != reconcile_approval_id:
                raise ValueError("Paused execution belongs to a different approval.")
            result_state = graph.invoke(None, config=config)
        else:
            # The decision already advanced the checkpoint. Refresh application metadata only.
            result_state = checkpoint.values
    latency_ms = (time.perf_counter() - t0) * 1000
    interrupted, interrupt_payload = _extract_interrupt(graph, config)

    _sync_workflow_metadata(
        workflow_id=workflow_id,
        incident_id=incident_id,
        session_id=session_id,
        thread_id=thread_id,
        result_state=result_state,
        interrupted=interrupted,
        interrupt_payload=interrupt_payload,
        latency_ms=latency_ms,
        db_url=db_url,
    )
    return {
        "workflow_id": workflow_id,
        "thread_id": thread_id,
        "incident_id": incident_id,
        "interrupted": interrupted,
        "interrupt": interrupt_payload,
        "state": result_state,
        "latency_ms": round(latency_ms, 2),
    }
