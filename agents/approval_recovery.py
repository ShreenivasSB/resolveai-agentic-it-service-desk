"""Deliver persisted reviewer decisions to LangGraph with restart recovery."""

import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from sqlalchemy import select

from agents.graph import resume_workflow
from core.config import get_settings
from core.logging_config import get_logger
from database.connection import db_session
from database.models import ApprovalRequest, WorkflowMetadata

logger = get_logger("resolveai.approval_recovery")
DECIDED = ("approved", "rejected", "investigate_more", "expired")


def deliver_approval(approval_id, *, db_url=None, checkpoint_db_path=None):
    """Retry delivery. A separate SQLite writer lock is released on process exit."""
    checkpoint = checkpoint_db_path or get_settings().checkpoint_sqlite_path
    with closing(sqlite3.connect(f"{checkpoint}.delivery.sqlite", timeout=5)) as mutex:
        mutex.execute("BEGIN IMMEDIATE")
        with db_session(db_url) as session:
            approval = session.get(ApprovalRequest, approval_id)
            if not approval or approval.resume_completed_at is not None:
                return None
            if approval.status not in DECIDED or not approval.reviewer_id or not approval.decided_at:
                return None
            incident_id, workflow_id = approval.incident_id, approval.workflow_id
            payload = {"decision": "rejected" if approval.status == "expired" else approval.status,
                       "reviewer_id": approval.reviewer_id, "review_comment": approval.review_comment or ""}
        result = resume_workflow(
            incident_id=incident_id, expected_workflow_id=workflow_id, resume_payload=payload,
            reconcile_approval_id=approval_id, db_url=db_url, checkpoint_db_path=checkpoint,
        )
        with db_session(db_url) as session:
            session.get(ApprovalRequest, approval_id).resume_completed_at = datetime.now(timezone.utc)
        logger.info("Reconciled reviewer decision", extra={"structured": {"approval_id": approval_id}})
        return result


def recover_pending_approvals(*, db_url=None, checkpoint_db_path=None):
    """Sweep decisions stranded between the application transaction and graph delivery."""
    with db_session(db_url) as session:
        pending = list(session.scalars(
            select(ApprovalRequest.id).join(WorkflowMetadata, WorkflowMetadata.workflow_id == ApprovalRequest.workflow_id)
            .where(ApprovalRequest.resume_completed_at.is_(None), ApprovalRequest.decided_at.is_not(None),
                   ApprovalRequest.status.in_(DECIDED), WorkflowMetadata.status == "awaiting_approval")
            .order_by(ApprovalRequest.id.desc())
        ))
    for approval_id in pending:
        try:
            deliver_approval(approval_id, db_url=db_url, checkpoint_db_path=checkpoint_db_path)
        except Exception as exc:
            logger.warning("Approval delivery remains pending",
                           extra={"structured": {"approval_id": approval_id, "kind": type(exc).__name__}})
