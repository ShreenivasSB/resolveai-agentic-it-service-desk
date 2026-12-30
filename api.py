"""FastAPI backend for ResolveAI Enterprise IT Service Desk."""

from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select, update
from starlette.concurrency import run_in_threadpool

from agents.approval_recovery import deliver_approval, recover_pending_approvals
from agents.graph import (
    resume_workflow,
    run_new_incident_workflow,
    start_workflow_for_incident,
)
from core.config import BASE_DIR, get_settings
from core.logging_config import get_logger
from core.security import (
    AuthenticatedUser,
    authenticate_token,
    can_access_incident,
    can_review_approvals,
    validate_complaint_size,
)
from database.connection import db_session, init_db
from database.models import (
    Account,
    Application,
    ApprovalRequest,
    AuditLog,
    Device,
    Employee,
    Incident,
    Service,
    WorkflowMetadata,
)
from database.seed import seed_database
from rag.embeddings import get_embedding_provider
from rag.retrieval import ensure_kb_indexed
from simulation.environment import apply_scenario_setup
from simulation.scenarios import DEMO_SCENARIOS

logger = get_logger("resolveai.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize DB, seed synthetic data idempotently, and ensure KB index exists."""
    init_db()
    seed_database(force_reset=False)
    try:
        if get_settings().retrieval_strategy != "bm25":
            ensure_kb_indexed()
    except Exception as exc:
        logger.warning("KB auto-indexing skipped during startup", extra={"structured": {"error": str(exc)}})
    await run_in_threadpool(recover_pending_approvals)
    yield


app = FastAPI(
    title="ResolveAI – Agentic Enterprise IT Service Desk API",
    version="1.0.0",
    description=(
        "Simulated ITSM backend orchestrating LangGraph multi-agent triage, "
        "Agentic RAG diagnostics, HITL approvals, and persistent remediation."
    ),
    lifespan=lifespan,
)

app.mount("/web/assets", StaticFiles(directory=BASE_DIR / "frontend"), name="web-assets")


@app.get("/", include_in_schema=False)
def web_frontend():
    return FileResponse(
        BASE_DIR / "frontend" / "index.html",
        headers={
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------------
# Consistent Error Handling & Auth Dependencies
# ---------------------------------------------------------------------------
class ErrorResponse(BaseModel):
    error: str
    detail: str
    status_code: int


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            error="HTTP_ERROR",
            detail=str(exc.detail),
            status_code=exc.status_code,
        ).model_dump(),
    )


def get_current_user(authorization: Optional[str] = Header(default=None)) -> AuthenticatedUser:
    """Authenticate Bearer token and enforce configurable auth."""
    token: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    user = authenticate_token(token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing Bearer token.",
        )
    return user


def require_reviewer(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    """Restrict approval and admin actions to reviewer/admin roles."""
    if not can_review_approvals(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reviewer or admin role required for approval actions.",
        )
    return user


def _check_incident_access(user: AuthenticatedUser, emp_code: str) -> None:
    if not can_access_incident(user, emp_code):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Session isolation violation: you cannot access another employee's incident.",
        )


@app.get("/me")
def get_identity(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, str]:
    """Return authenticated identity for UI controls without returning credentials."""
    return {"user_id": user.user_id, "role": user.role}


# ---------------------------------------------------------------------------
# Request / Response Schemas
# ---------------------------------------------------------------------------
class CreateIncidentRequest(BaseModel):
    employee_code: str = Field(..., min_length=2, max_length=32)
    complaint: str = Field(..., min_length=3, max_length=4000)
    title: Optional[str] = Field(default=None, max_length=200)
    session_id: Optional[str] = Field(default=None, max_length=64)
    auto_investigate: bool = True


class ClarificationRequest(BaseModel):
    clarification: str = Field(..., min_length=2, max_length=2000)


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected", "investigate_more"]
    review_comment: str = Field(default="", max_length=1000)


class ResumeWorkflowRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict, max_length=3)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health")
def health_check() -> dict[str, Any]:
    """Application health check reporting runtime LLM mode and DB connectivity."""
    cfg = get_settings()
    with db_session() as session:
        inc_count = session.scalar(select(func.count(Incident.id))) or 0
    embedder = get_embedding_provider() if cfg.retrieval_strategy != "bm25" else None
    return {
        "status": "healthy",
        "llm_mode": cfg.effective_mode_label(),
        "is_live_ai": cfg.is_live_ai,
        "auth_enabled": cfg.auth_enabled,
        "incidents_in_db": inc_count,
        "synthetic_environment": True,
        "retrieval_strategy": cfg.retrieval_strategy,
        "embedding_mode": embedder.backend_name if embedder else None,
        "embedding_fallback": embedder.fallback_used if embedder else False,
    }


@app.post("/incidents", status_code=status.HTTP_201_CREATED)
def create_incident_endpoint(
    body: CreateIncidentRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Create a new incident and optionally start the LangGraph investigation."""
    emp_code = body.employee_code.strip().upper()
    if user.role == "employee" and user.user_id != emp_code:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Employees can only submit incidents for their own employee_code.",
        )
    try:
        complaint = validate_complaint_size(body.complaint)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    if body.auto_investigate:
        try:
            wf_res = run_new_incident_workflow(
                employee_code=emp_code,
                complaint=complaint,
                title=body.title,
                session_id=body.session_id,
            )
            return {
                "incident_id": wf_res["incident_id"],
                "incident_number": wf_res["incident_number"],
                "workflow_id": wf_res["workflow_id"],
                "interrupted": wf_res["interrupted"],
                "interrupt": wf_res["interrupt"],
                "workflow_status": wf_res["state"].get("workflow_status"),
                "priority": wf_res["state"].get("priority"),
                "category": wf_res["state"].get("incident_classification"),
                "latency_ms": wf_res["latency_ms"],
            }
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    from tools.ticket_tools import create_incident

    res = create_incident(
        employee_code=emp_code,
        title=(body.title or complaint.splitlines()[0])[:180],
        description=complaint,
        session_id=body.session_id,
    )
    if res.status != "success":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=res.message)
    return res.data


@app.get("/incidents")
def list_incidents(
    category: Optional[str] = None,
    priority: Optional[str] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    include_historical: bool = False,
    search: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """List incidents with filtering, pagination, and session isolation."""
    with db_session() as session:
        stmt = select(Incident, Employee.employee_code, Employee.full_name).join(
            Employee, Incident.employee_id == Employee.id
        )
        if not include_historical:
            stmt = stmt.where(Incident.is_historical.is_(False))
        if user.role == "employee":
            stmt = stmt.where(Employee.employee_code == user.user_id)
        if category:
            stmt = stmt.where(Incident.category == category)
        if priority:
            stmt = stmt.where(Incident.priority == priority)
        if status_filter:
            stmt = stmt.where(Incident.status == status_filter)
        if search:
            like = f"%{search}%"
            stmt = stmt.where(
                Incident.title.ilike(like)
                | Incident.description.ilike(like)
                | Incident.incident_number.ilike(like)
            )

        rows = session.execute(stmt.order_by(desc(Incident.id))).all()
        total = len(rows)
        page = rows[offset : offset + limit]
        items = [
            {
                "id": inc.id,
                "incident_number": inc.incident_number,
                "session_id": inc.session_id,
                "employee_code": emp_code,
                "employee_name": emp_name,
                "title": inc.title,
                "category": inc.category,
                "impact": inc.impact,
                "urgency": inc.urgency,
                "priority": inc.priority,
                "status": inc.status,
                "assigned_to": inc.assigned_to,
                "is_historical": inc.is_historical,
                "created_at": inc.created_at.isoformat() if inc.created_at else None,
                "updated_at": inc.updated_at.isoformat() if inc.updated_at else None,
            }
            for inc, emp_code, emp_name in page
        ]
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@app.get("/incidents/{incident_id}")
def get_incident_detail(
    incident_id: int,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Retrieve complete incident details, timeline notes, tool logs, and approvals."""
    with db_session() as session:
        inc = session.get(Incident, incident_id)
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found.")
        emp = session.get(Employee, inc.employee_id)
        emp_code = emp.employee_code if emp else ""
        _check_incident_access(user, emp_code)

        notes = [
            {
                "id": n.id,
                "author_id": n.author_id,
                "author_type": n.author_type,
                "note_type": n.note_type,
                "content": n.content,
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in sorted(inc.notes, key=lambda x: x.id)
        ]
        tools = [
            {
                "id": t.id,
                "workflow_id": t.workflow_id,
                "node_name": t.node_name,
                "tool_name": t.tool_name,
                "args": json.loads(t.sanitized_args_json or "{}"),
                "status": t.status,
                "output": json.loads(t.output_json or "{}"),
                "duration_ms": t.duration_ms,
                "error_message": t.error_message,
                "executed_at": t.executed_at.isoformat() if t.executed_at else None,
            }
            for t in sorted(inc.tool_logs, key=lambda x: x.id)
        ]
        approvals = [
            {
                "id": a.id,
                "approval_code": a.approval_code,
                "action_name": a.action_name,
                "target_id": a.target_id,
                "risk_level": a.risk_level,
                "status": a.status,
                "reviewer_id": a.reviewer_id,
                "review_comment": a.review_comment,
                "executed": a.executed,
                "created_at": a.created_at.isoformat() if a.created_at else None,
                "expires_at": a.expires_at.isoformat() if a.expires_at else None,
            }
            for a in sorted(inc.approvals, key=lambda x: x.id)
        ]
        return {
            "id": inc.id,
            "incident_number": inc.incident_number,
            "session_id": inc.session_id,
            "employee_code": emp_code,
            "employee_name": emp.full_name if emp else None,
            "department": emp.department if emp else None,
            "title": inc.title,
            "description": inc.description,
            "category": inc.category,
            "impact": inc.impact,
            "urgency": inc.urgency,
            "priority": inc.priority,
            "status": inc.status,
            "assigned_to": inc.assigned_to,
            "root_cause": inc.root_cause,
            "proposed_action": inc.proposed_action,
            "resolution_summary": inc.resolution_summary,
            "escalation_reason": inc.escalation_reason,
            "created_at": inc.created_at.isoformat() if inc.created_at else None,
            "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
            "notes": notes,
            "tool_logs": tools,
            "approvals": approvals,
        }


@app.post("/incidents/{incident_id}/investigate")
def start_investigation(
    incident_id: int,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Start LangGraph agent investigation for an existing Open incident."""
    with db_session() as session:
        inc = session.get(Incident, incident_id)
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found.")
        emp = session.get(Employee, inc.employee_id)
        _check_incident_access(user, emp.employee_code if emp else "")

    res = start_workflow_for_incident(incident_id=incident_id)
    return {
        "workflow_id": res["workflow_id"],
        "incident_id": res["incident_id"],
        "interrupted": res["interrupted"],
        "interrupt": res["interrupt"],
        "workflow_status": res["state"].get("workflow_status"),
        "latency_ms": res["latency_ms"],
    }


@app.post("/incidents/{incident_id}/clarify")
def submit_clarification(
    incident_id: int,
    body: ClarificationRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Submit employee clarification answer and resume interrupted workflow."""
    with db_session() as session:
        inc = session.get(Incident, incident_id)
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found.")
        emp = session.get(Employee, inc.employee_id)
        _check_incident_access(user, emp.employee_code if emp else "")
        active = session.scalar(select(WorkflowMetadata).where(WorkflowMetadata.incident_id == incident_id)
                                .order_by(desc(WorkflowMetadata.id)).limit(1))
        if not active or active.status != "awaiting_clarification":
            raise HTTPException(status_code=409, detail="The workflow is not waiting for clarification.")
        workflow_id = active.workflow_id

    res = resume_workflow(
        incident_id=incident_id,
        expected_workflow_id=workflow_id,
        resume_payload={"clarification": body.clarification.strip()},
    )
    return {
        "workflow_id": res["workflow_id"],
        "incident_id": incident_id,
        "interrupted": res["interrupted"],
        "interrupt": res["interrupt"],
        "workflow_status": res["state"].get("workflow_status"),
        "latency_ms": res["latency_ms"],
    }


@app.post("/incidents/{incident_id}/resume")
def resume_interrupted_workflow(
    incident_id: int,
    body: ResumeWorkflowRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Generic workflow resume endpoint protected by role/session checks."""
    with db_session() as session:
        inc = session.get(Incident, incident_id)
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found.")
        emp = session.get(Employee, inc.employee_id)
        _check_incident_access(user, emp.employee_code if emp else "")

    if "decision" in body.payload and not can_review_approvals(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only reviewers/admins may submit approval decisions.",
        )

    clarification = body.payload.get("clarification")
    if set(body.payload) != {"clarification"} or not isinstance(clarification, str) or not 2 <= len(clarification.strip()) <= 2000:
        raise HTTPException(status_code=422, detail="Submit an approval decision through its approval request, or provide only clarification.")
    return submit_clarification(incident_id, ClarificationRequest(clarification=clarification), user)


@app.get("/incidents/{incident_id}/workflow")
def get_workflow_status(
    incident_id: int,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Return latest workflow metadata and status for an incident."""
    with db_session() as session:
        inc = session.get(Incident, incident_id)
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found.")
        emp = session.get(Employee, inc.employee_id)
        _check_incident_access(user, emp.employee_code if emp else "")

        wf = session.scalar(
            select(WorkflowMetadata)
            .where(WorkflowMetadata.incident_id == incident_id)
            .order_by(desc(WorkflowMetadata.id))
        )
        if not wf:
            return {"incident_id": incident_id, "status": "not_started"}
        return {
            "workflow_id": wf.workflow_id,
            "incident_id": wf.incident_id,
            "thread_id": wf.thread_id,
            "llm_mode": wf.llm_mode,
            "current_node": wf.current_node,
            "status": wf.status,
            "retry_count": wf.retry_count,
            "rag_retry_count": wf.rag_retry_count,
            "total_latency_ms": wf.total_latency_ms,
            "total_tokens": wf.total_tokens,
            "started_at": wf.started_at.isoformat() if wf.started_at else None,
            "completed_at": wf.completed_at.isoformat() if wf.completed_at else None,
        }


@app.get("/incidents/{incident_id}/trace")
def get_execution_trace(
    incident_id: int,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Return structured agent execution trace, tool calls, and audit events."""
    with db_session() as session:
        inc = session.get(Incident, incident_id)
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found.")
        emp = session.get(Employee, inc.employee_id)
        _check_incident_access(user, emp.employee_code if emp else "")

        wf = session.scalar(
            select(WorkflowMetadata)
            .where(WorkflowMetadata.incident_id == incident_id)
            .order_by(desc(WorkflowMetadata.id))
        )
        tools = [
            {
                "node_name": t.node_name,
                "tool_name": t.tool_name,
                "args": json.loads(t.sanitized_args_json or "{}"),
                "status": t.status,
                "duration_ms": t.duration_ms,
                "error_message": t.error_message,
                "executed_at": t.executed_at.isoformat() if t.executed_at else None,
            }
            for t in sorted(inc.tool_logs, key=lambda x: x.id)
        ]
        audits = list(
            session.scalars(
                select(AuditLog).where(AuditLog.incident_id == incident_id).order_by(AuditLog.id)
            ).all()
        )
        approval_timings = [
            {"approval_id": row.id, "decision": row.status, "executed": row.executed,
             "wait_seconds": round((row.decided_at - row.created_at).total_seconds(), 2) if row.decided_at else None,
             "resume_completed_at": row.resume_completed_at.isoformat() if row.resume_completed_at else None}
            for row in inc.approvals
        ]
        kb = next((json.loads(row.output_json or "{}") for row in reversed(sorted(inc.tool_logs, key=lambda row: row.id))
                   if row.tool_name == "search_knowledge_base"), {})
        return {
            "incident_id": incident_id,
            "incident_number": inc.incident_number,
            "workflow_id": wf.workflow_id if wf else None,
            "llm_mode": wf.llm_mode if wf else None,
            "workflow_status": wf.status if wf else None,
            "retrieval_strategy": kb.get("strategy"),
            "embedding_backend": kb.get("embedding_backend"),
            "escalation_reason": inc.escalation_reason,
            "approval_timings": approval_timings,
            "estimated_api_cost_usd": None,
            "total_latency_ms": wf.total_latency_ms if wf else 0.0,
            "total_tokens": wf.total_tokens if wf else 0,
            "node_trace": json.loads(wf.node_trace_json) if wf and wf.node_trace_json else [],
            "tool_logs": tools,
            "audit_events": [
                {
                    "event_type": a.event_type,
                    "actor_id": a.actor_id,
                    "action": a.action,
                    "target": a.target,
                    "decision": a.decision,
                    "created_at": a.created_at.isoformat() if a.created_at else None,
                }
                for a in audits
            ],
        }


@app.get("/approvals")
def list_approvals(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    _user: AuthenticatedUser = Depends(require_reviewer),
) -> dict[str, Any]:
    """List approval requests for Human Approval Centre (reviewer/admin only)."""
    with db_session() as session:
        stmt = select(ApprovalRequest, Incident.incident_number, Incident.title).join(
            Incident, ApprovalRequest.incident_id == Incident.id
        )
        if status_filter:
            stmt = stmt.where(ApprovalRequest.status == status_filter)
        rows = session.execute(stmt.order_by(desc(ApprovalRequest.id))).all()
        items = [
            {
                "id": req.id,
                "approval_code": req.approval_code,
                "incident_id": req.incident_id,
                "incident_number": inc_num,
                "incident_title": inc_title,
                "workflow_id": req.workflow_id,
                "action_name": req.action_name,
                "target_id": req.target_id,
                "parameters": json.loads(req.parameters_json or "{}"),
                "action_hash": req.action_hash,
                "risk_level": req.risk_level,
                "evidence_summary": req.evidence_summary,
                "status": req.status,
                "reviewer_id": req.reviewer_id,
                "review_comment": req.review_comment,
                "executed": req.executed,
                "created_at": req.created_at.isoformat() if req.created_at else None,
                "decided_at": req.decided_at.isoformat() if req.decided_at else None,
            }
            for req, inc_num, inc_title in rows
        ]
    return {"total": len(items), "items": items}


@app.post("/approvals/{approval_id}/decide")
def decide_approval(
    approval_id: int,
    body: ApprovalDecisionRequest,
    reviewer: AuthenticatedUser = Depends(require_reviewer),
) -> dict[str, Any]:
    """Record human reviewer decision and resume the interrupted LangGraph workflow."""
    # SQLite returns DATETIME values without tzinfo even when the ORM column is timezone=True.
    # Keep comparisons/storage UTC-naive for this single-node backend.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with db_session() as session:
        req = session.get(ApprovalRequest, approval_id)
        if not req:
            raise HTTPException(status_code=404, detail="Approval request not found.")
        current = session.scalar(select(WorkflowMetadata).where(WorkflowMetadata.incident_id == req.incident_id)
                                 .order_by(desc(WorkflowMetadata.id)).limit(1))
        if not current or current.workflow_id != req.workflow_id or current.status != "awaiting_approval":
            raise HTTPException(status_code=409, detail="Approval does not belong to an active approval gate.")
        expired = bool(req.expires_at and req.expires_at <= now)
        # Compare-and-set makes duplicate reviewer requests fail deterministically.
        changed = session.execute(
            update(ApprovalRequest)
            .where(ApprovalRequest.id == approval_id, ApprovalRequest.status == "pending")
            .values(status="expired" if expired else body.decision, reviewer_id=reviewer.user_id,
                    review_comment=body.review_comment, decided_at=now)
        )
        if changed.rowcount != 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Approval {req.approval_code} is already '{req.status}'.",
            )
        incident_id = req.incident_id
    if expired:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Approval request has expired.")

    try:
        res = deliver_approval(approval_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="Approval cannot resume the current workflow.") from exc
    if res is None:
        raise HTTPException(status_code=409, detail="Approval was already reconciled.")
    return {
        "approval_id": approval_id,
        "decision": body.decision,
        "reviewer_id": reviewer.user_id,
        "incident_id": incident_id,
        "interrupted": res["interrupted"],
        "interrupt": res["interrupt"],
        "workflow_status": res["state"].get("workflow_status"),
        "final_resolution": res["state"].get("final_resolution"),
    }


@app.get("/analytics")
def get_analytics(
    include_historical: bool = True,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Return synthetic service desk KPIs and distributions."""
    with db_session() as session:
        stmt = select(Incident)
        if not include_historical:
            stmt = stmt.where(Incident.is_historical.is_(False))
        if user.role == "employee":
            stmt = stmt.join(Employee).where(Employee.employee_code == user.user_id)
        incidents = list(session.scalars(stmt).all())
        pending_stmt = select(func.count(ApprovalRequest.id)).where(
            ApprovalRequest.status == "pending",
            ApprovalRequest.incident_id.in_(select(stmt.subquery().c.id)),
        )
        pending_approvals = (
            session.scalar(pending_stmt)
            or 0
        )

    total = len(incidents)
    resolved_cnt = sum(1 for i in incidents if i.status in ("Resolved", "Closed"))
    escalated_cnt = sum(1 for i in incidents if i.status == "Escalated")
    open_cnt = total - resolved_cnt - escalated_cnt

    res_times_min = [
        (i.resolved_at - i.created_at).total_seconds() / 60.0
        for i in incidents
        if i.resolved_at and i.created_at
    ]
    avg_res_min = round(sum(res_times_min) / len(res_times_min), 2) if res_times_min else 0.0

    by_category: dict[str, int] = {}
    by_priority: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for inc in incidents:
        by_category[inc.category] = by_category.get(inc.category, 0) + 1
        by_priority[inc.priority] = by_priority.get(inc.priority, 0) + 1
        by_status[inc.status] = by_status.get(inc.status, 0) + 1

    return {
        "synthetic_data_notice": "All metrics reflect synthetic simulated ITSM records.",
        "total_incidents": total,
        "open_incidents": open_cnt,
        "resolved_incidents": resolved_cnt,
        "escalated_incidents": escalated_cnt,
        "pending_approvals": pending_approvals,
        "resolution_rate_pct": round((resolved_cnt / total) * 100, 1) if total else 0.0,
        "avg_resolution_time_minutes": avg_res_min,
        "by_category": by_category,
        "by_priority": by_priority,
        "by_status": by_status,
    }


@app.get("/environment")
def get_simulated_environment(_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    """Inspect current synthetic enterprise environment state (for UI & demo visibility)."""
    with db_session() as session:
        emps = [
            {
                "employee_code": e.employee_code,
                "full_name": e.full_name,
                "department": e.department,
                "role_title": e.role_title,
            }
            for e in session.scalars(select(Employee).order_by(Employee.employee_code)).all()
        ]
        services = [
            {
                "service_code": s.service_code,
                "name": s.name,
                "status": s.status,
                "affected_department": s.affected_department,
                "error_rate_pct": s.error_rate_pct,
            }
            for s in session.scalars(select(Service).order_by(Service.service_code)).all()
        ]
        accounts = [
            {
                "account_code": a.account_code,
                "username": a.username,
                "status": a.status,
                "failed_login_attempts": a.failed_login_attempts,
                "password_expired": a.password_expired,
            }
            for a in session.scalars(select(Account).order_by(Account.account_code)).all()
        ]
        devices = [
            {
                "device_code": d.device_code,
                "hostname": d.hostname,
                "vpn_profile_status": d.vpn_profile_status,
                "network_status": d.network_status,
                "compliance_status": d.compliance_status,
            }
            for d in session.scalars(select(Device).order_by(Device.device_code)).all()
        ]
        apps = [
            {
                "app_code": ap.app_code,
                "name": ap.name,
                "status": ap.status,
                "cache_health": ap.cache_health,
            }
            for ap in session.scalars(select(Application).order_by(Application.app_code)).all()
        ]
    return {
        "employees": emps,
        "services": services,
        "accounts": accounts,
        "devices": devices,
        "applications": apps,
    }


@app.post("/scenarios/{scenario_key}/run")
def run_demo_scenario(
    scenario_key: str,
    _reviewer: AuthenticatedUser = Depends(require_reviewer),
) -> dict[str, Any]:
    """Reset simulated state for a canonical demo scenario and run it."""
    if scenario_key not in DEMO_SCENARIOS:
        raise HTTPException(status_code=404, detail=f"Unknown scenario '{scenario_key}'.")
    sc = DEMO_SCENARIOS[scenario_key]
    apply_scenario_setup(sc.get("setup"))
    res = run_new_incident_workflow(
        employee_code=sc["employee_code"],
        complaint=sc["complaint"],
        session_id=f"demo-{uuid.uuid4().hex[:8]}",
        scenario_tag=scenario_key,
    )
    return {
        "scenario": sc["name"],
        "incident_id": res["incident_id"],
        "incident_number": res["incident_number"],
        "interrupted": res["interrupted"],
        "interrupt": res["interrupt"],
        "workflow_status": res["state"].get("workflow_status"),
        "final_resolution": res["state"].get("final_resolution"),
    }


@app.get("/evaluation/latest")
def get_latest_evaluation(_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    """Return latest saved evaluation results if available."""
    results_path = BASE_DIR / "evaluation" / "results_latest.json"
    if not results_path.exists():
        return {"available": False, "message": "No evaluation results saved yet."}
    return {"available": True, "results": json.loads(results_path.read_text(encoding="utf-8"))}
