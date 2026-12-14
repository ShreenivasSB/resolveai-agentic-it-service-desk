"""Ticket lifecycle management tools operating on persistent SQLAlchemy Incident models."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import select

from database.connection import db_session
from database.models import Employee, Incident, IncidentNote, IncidentStatus
from tools.base import ToolResult, execute_tool_with_audit


class CreateIncidentInput(BaseModel):
    employee_code: str = Field(..., min_length=2, max_length=32)
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=3, max_length=2500)
    session_id: Optional[str] = None
    scenario_tag: Optional[str] = None


class UpdateStatusInput(BaseModel):
    incident_id: int = Field(..., ge=1)
    status: IncidentStatus


class AddNoteInput(BaseModel):
    incident_id: int = Field(..., ge=1)
    author_id: str = Field(..., min_length=2, max_length=64)
    author_type: str = Field(default="agent", pattern="^(employee|agent|reviewer|system)$")
    note_type: str = Field(default="work_note", max_length=32)
    content: str = Field(..., min_length=1, max_length=4000)


class AssignIncidentInput(BaseModel):
    incident_id: int = Field(..., ge=1)
    assigned_to: str = Field(..., min_length=2, max_length=64)


class EscalateIncidentInput(BaseModel):
    incident_id: int = Field(..., ge=1)
    reason: str = Field(..., min_length=3, max_length=1000)
    assigned_group: str = Field(default="Tier-3-Escalation", max_length=64)


class CloseIncidentInput(BaseModel):
    incident_id: int = Field(..., ge=1)
    resolution_summary: str = Field(..., min_length=3, max_length=2000)
    final_status: IncidentStatus = IncidentStatus.RESOLVED


def create_incident(
    employee_code: str,
    title: str,
    description: str,
    session_id: str | None = None,
    scenario_tag: str | None = None,
    *,
    db_url: str | None = None,
) -> ToolResult:
    """Create a persistent incident ticket in SQLite."""
    inp = CreateIncidentInput(
        employee_code=employee_code.strip().upper(),
        title=title.strip()[:200],
        description=description.strip(),
        session_id=session_id,
        scenario_tag=scenario_tag,
    )

    def _run():
        with db_session(db_url) as session:
            emp = session.scalar(select(Employee).where(Employee.employee_code == inp.employee_code))
            if not emp:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "EMPLOYEE_NOT_FOUND",
                    "_tool_message": f"Employee {inp.employee_code} does not exist.",
                }
            inc_num = f"INC-{uuid.uuid4().hex[:8].upper()}"
            sess_id = inp.session_id or f"sess-{uuid.uuid4().hex[:12]}"
            inc = Incident(
                incident_number=inc_num,
                session_id=sess_id,
                employee_id=emp.id,
                title=inp.title,
                description=inp.description,
                status=IncidentStatus.OPEN.value,
                scenario_tag=inp.scenario_tag,
                is_synthetic=True,
            )
            session.add(inc)
            session.flush()
            session.add(
                IncidentNote(
                    incident_id=inc.id,
                    author_id=emp.employee_code,
                    author_type="employee",
                    note_type="complaint",
                    content=inp.description,
                )
            )
            return {
                "incident_id": inc.id,
                "incident_number": inc.incident_number,
                "session_id": inc.session_id,
                "employee_code": emp.employee_code,
                "status": inc.status,
                "_tool_message": f"Created incident {inc.incident_number}.",
            }

    return execute_tool_with_audit(
        tool_name="create_incident",
        input_model=inp,
        handler=_run,
        incident_id=None,
        db_url=db_url,
    )


def update_incident_status(
    incident_id: int,
    status: IncidentStatus | str,
    *,
    workflow_id: str = "direct",
    node_name: str = "ticket",
    db_url: str | None = None,
) -> ToolResult:
    """Transition an incident's lifecycle status."""
    status_enum = status if isinstance(status, IncidentStatus) else IncidentStatus(status)
    inp = UpdateStatusInput(incident_id=incident_id, status=status_enum)

    def _run():
        with db_session(db_url) as session:
            inc = session.get(Incident, inp.incident_id)
            if not inc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "INCIDENT_NOT_FOUND",
                    "_tool_message": f"Incident {inp.incident_id} not found.",
                }
            prev = inc.status
            inc.status = inp.status.value
            return {
                "incident_id": inc.id,
                "previous_status": prev,
                "new_status": inc.status,
                "_tool_message": f"Updated incident {inc.incident_number} status: {prev} -> {inc.status}.",
            }

    return execute_tool_with_audit(
        tool_name="update_incident_status",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )


def add_incident_note(
    incident_id: int,
    author_id: str,
    content: str,
    author_type: str = "agent",
    note_type: str = "work_note",
    *,
    workflow_id: str = "direct",
    node_name: str = "ticket",
    db_url: str | None = None,
) -> ToolResult:
    """Append a structured timeline note to an incident."""
    inp = AddNoteInput(
        incident_id=incident_id,
        author_id=author_id,
        author_type=author_type,
        note_type=note_type,
        content=content,
    )

    def _run():
        with db_session(db_url) as session:
            inc = session.get(Incident, inp.incident_id)
            if not inc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "INCIDENT_NOT_FOUND",
                    "_tool_message": f"Incident {inp.incident_id} not found.",
                }
            note = IncidentNote(
                incident_id=inc.id,
                author_id=inp.author_id,
                author_type=inp.author_type,
                note_type=inp.note_type,
                content=inp.content,
            )
            session.add(note)
            session.flush()
            return {
                "note_id": note.id,
                "incident_id": inc.id,
                "_tool_message": f"Added {inp.note_type} note to {inc.incident_number}.",
            }

    return execute_tool_with_audit(
        tool_name="add_incident_note",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )


def assign_incident(
    incident_id: int,
    assigned_to: str,
    *,
    workflow_id: str = "direct",
    node_name: str = "ticket",
    db_url: str | None = None,
) -> ToolResult:
    """Assign an incident to an agent or specialist queue."""
    inp = AssignIncidentInput(incident_id=incident_id, assigned_to=assigned_to)

    def _run():
        with db_session(db_url) as session:
            inc = session.get(Incident, inp.incident_id)
            if not inc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "INCIDENT_NOT_FOUND",
                    "_tool_message": f"Incident {inp.incident_id} not found.",
                }
            inc.assigned_to = inp.assigned_to
            return {
                "incident_id": inc.id,
                "assigned_to": inc.assigned_to,
                "_tool_message": f"Assigned {inc.incident_number} to {inc.assigned_to}.",
            }

    return execute_tool_with_audit(
        tool_name="assign_incident",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )


def escalate_incident(
    incident_id: int,
    reason: str,
    assigned_group: str = "Tier-3-Escalation",
    *,
    workflow_id: str = "direct",
    node_name: str = "verification",
    db_url: str | None = None,
) -> ToolResult:
    """Escalate an unresolved, unsupported, or security-blocked incident."""
    inp = EscalateIncidentInput(
        incident_id=incident_id,
        reason=reason,
        assigned_group=assigned_group,
    )

    def _run():
        with db_session(db_url) as session:
            inc = session.get(Incident, inp.incident_id)
            if not inc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "INCIDENT_NOT_FOUND",
                    "_tool_message": f"Incident {inp.incident_id} not found.",
                }
            inc.status = IncidentStatus.ESCALATED.value
            inc.assigned_to = inp.assigned_group
            inc.escalation_reason = inp.reason
            session.add(
                IncidentNote(
                    incident_id=inc.id,
                    author_id="ResolveAI-Verification",
                    author_type="agent",
                    note_type="escalation",
                    content=f"Escalated to {inp.assigned_group}: {inp.reason}",
                )
            )
            return {
                "incident_id": inc.id,
                "status": inc.status,
                "assigned_to": inc.assigned_to,
                "escalation_reason": inc.escalation_reason,
                "_tool_message": f"Escalated {inc.incident_number} to {inp.assigned_group}.",
            }

    return execute_tool_with_audit(
        tool_name="escalate_incident",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )


def close_incident(
    incident_id: int,
    resolution_summary: str,
    final_status: IncidentStatus = IncidentStatus.RESOLVED,
    *,
    workflow_id: str = "direct",
    node_name: str = "verification",
    db_url: str | None = None,
) -> ToolResult:
    """Mark a verified incident as Resolved or Closed."""
    inp = CloseIncidentInput(
        incident_id=incident_id,
        resolution_summary=resolution_summary,
        final_status=final_status,
    )

    def _run():
        with db_session(db_url) as session:
            inc = session.get(Incident, inp.incident_id)
            if not inc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "INCIDENT_NOT_FOUND",
                    "_tool_message": f"Incident {inp.incident_id} not found.",
                }
            inc.status = inp.final_status.value
            inc.resolution_summary = inp.resolution_summary
            inc.resolved_at = datetime.now(timezone.utc)
            session.add(
                IncidentNote(
                    incident_id=inc.id,
                    author_id="ResolveAI-Verification",
                    author_type="agent",
                    note_type="resolution",
                    content=inp.resolution_summary,
                )
            )
            return {
                "incident_id": inc.id,
                "status": inc.status,
                "resolution_summary": inc.resolution_summary,
                "_tool_message": f"Incident {inc.incident_number} marked {inc.status}.",
            }

    return execute_tool_with_audit(
        tool_name="close_incident",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )
