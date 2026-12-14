"""SQLAlchemy ORM models for the ResolveAI synthetic IT environment and incident store."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base SQLAlchemy declarative class."""


class IncidentStatus(str, Enum):
    """Required ITSM incident lifecycle statuses."""

    OPEN = "Open"
    TRIAGED = "Triaged"
    INVESTIGATING = "Investigating"
    AWAITING_CLARIFICATION = "Awaiting Clarification"
    AWAITING_APPROVAL = "Awaiting Approval"
    IN_PROGRESS = "In Progress"
    RESOLVED = "Resolved"
    ESCALATED = "Escalated"
    CLOSED = "Closed"


class Employee(Base):
    """Synthetic enterprise employee directory record."""

    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    department: Mapped[str] = mapped_column(String(80), index=True)
    role_title: Mapped[str] = mapped_column(String(120))
    manager_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    location: Mapped[str] = mapped_column(String(80), default="Bengaluru-HQ")
    is_vip: Mapped[bool] = mapped_column(Boolean, default=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    devices: Mapped[list[Device]] = relationship(back_populates="employee")
    accounts: Mapped[list[Account]] = relationship(back_populates="employee")
    permissions: Mapped[list[Permission]] = relationship(back_populates="employee")
    incidents: Mapped[list[Incident]] = relationship(back_populates="employee")


class Device(Base):
    """Synthetic corporate endpoint device."""

    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    hostname: Mapped[str] = mapped_column(String(80), unique=True)
    os_name: Mapped[str] = mapped_column(String(64))
    os_version: Mapped[str] = mapped_column(String(64))
    compliance_status: Mapped[str] = mapped_column(String(32), default="compliant")
    vpn_profile_status: Mapped[str] = mapped_column(String(32), default="healthy")
    vpn_client_version: Mapped[str] = mapped_column(String(32), default="5.1.4")
    network_status: Mapped[str] = mapped_column(String(32), default="connected")
    dns_server: Mapped[str] = mapped_column(String(64), default="10.20.0.10")
    cpu_load_pct: Mapped[float] = mapped_column(Float, default=22.0)
    memory_used_pct: Mapped[float] = mapped_column(Float, default=48.0)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)

    employee: Mapped[Employee] = relationship(back_populates="devices")


class Service(Base):
    """Synthetic enterprise IT service (VPN Gateway, Email, SSO, File Share, etc.)."""

    __tablename__ = "services"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    service_code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(32), default="healthy")
    affected_department: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=25)
    error_rate_pct: Mapped[float] = mapped_column(Float, default=0.1)
    restart_supported: Mapped[bool] = mapped_column(Boolean, default=True)
    outage_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)

    applications: Mapped[list[Application]] = relationship(back_populates="service")


class Account(Base):
    """Synthetic corporate identity account."""

    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="active")  # active, locked, disabled
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0)
    mfa_status: Mapped[str] = mapped_column(String(32), default="enrolled")
    password_expired: Mapped[bool] = mapped_column(Boolean, default=False)
    password_reset_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    locked_reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    last_login_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)

    employee: Mapped[Employee] = relationship(back_populates="accounts")


class Application(Base):
    """Synthetic enterprise business application."""

    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    app_code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    category: Mapped[str] = mapped_column(String(64))
    service_id: Mapped[Optional[int]] = mapped_column(ForeignKey("services.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="healthy")  # healthy, degraded, down
    cache_health: Mapped[str] = mapped_column(String(32), default="clean")  # clean, corrupted
    remediation_mode: Mapped[str] = mapped_column(
        String(32), default="normal"
    )  # normal, unresolvable_cache_fail
    requires_admin_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[str] = mapped_column(String(32), default="2026.1")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)

    service: Mapped[Optional[Service]] = relationship(back_populates="applications")
    permissions: Mapped[list[Permission]] = relationship(back_populates="application")


class Permission(Base):
    """Employee application access entitlement."""

    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    access_level: Mapped[str] = mapped_column(String(32), default="standard")  # standard, admin, none
    status: Mapped[str] = mapped_column(String(32), default="active")  # active, revoked, pending
    granted_by: Mapped[str] = mapped_column(String(64), default="IT-IAM-SEED")
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)

    employee: Mapped[Employee] = relationship(back_populates="permissions")
    application: Mapped[Application] = relationship(back_populates="permissions")

    __table_args__ = (
        Index("ix_perm_emp_app", "employee_id", "application_id", unique=True),
    )


class Incident(Base):
    """ITSM Incident ticket record."""

    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_number: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(64), default="unclassified", index=True)
    impact: Mapped[str] = mapped_column(String(32), default="individual")
    urgency: Mapped[str] = mapped_column(String(32), default="medium")
    priority: Mapped[str] = mapped_column(String(8), default="P3", index=True)
    status: Mapped[str] = mapped_column(
        String(32), default=IncidentStatus.OPEN.value, index=True
    )
    assigned_to: Mapped[str] = mapped_column(String(64), default="ResolveAI-Agent")
    root_cause: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    proposed_action: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    resolution_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    escalation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_historical: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    scenario_tag: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    employee: Mapped[Employee] = relationship(back_populates="incidents")
    notes: Mapped[list[IncidentNote]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    tool_logs: Mapped[list[ToolExecutionLog]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    approvals: Mapped[list[ApprovalRequest]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    workflow_runs: Mapped[list[WorkflowMetadata]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )


class IncidentNote(Base):
    """Timeline comments, clarification Q&A, and diagnostic summaries on an incident."""

    __tablename__ = "incident_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), index=True)
    author_id: Mapped[str] = mapped_column(String(64))
    author_type: Mapped[str] = mapped_column(String(32))  # employee, agent, reviewer, system
    note_type: Mapped[str] = mapped_column(String(32), default="work_note")
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    incident: Mapped[Incident] = relationship(back_populates="notes")


class ToolExecutionLog(Base):
    """Structured audit record of every agent tool invocation."""

    __tablename__ = "tool_execution_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), index=True)
    workflow_id: Mapped[str] = mapped_column(String(64), index=True)
    node_name: Mapped[str] = mapped_column(String(64))
    tool_name: Mapped[str] = mapped_column(String(64), index=True)
    sanitized_args_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32))  # success, failed, blocked, timeout
    output_json: Mapped[str] = mapped_column(Text)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    incident: Mapped[Incident] = relationship(back_populates="tool_logs")


class ApprovalRequest(Base):
    """Persistent Human-in-the-Loop approval gate bound to action hash."""

    __tablename__ = "approval_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    approval_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), index=True)
    workflow_id: Mapped[str] = mapped_column(String(64), index=True)
    action_name: Mapped[str] = mapped_column(String(64))
    target_id: Mapped[str] = mapped_column(String(80))
    parameters_json: Mapped[str] = mapped_column(Text)
    action_hash: Mapped[str] = mapped_column(String(64), index=True)
    risk_level: Mapped[str] = mapped_column(String(32))
    evidence_summary: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(32), default="pending", index=True
    )  # pending, approved, rejected, investigate_more
    requested_by: Mapped[str] = mapped_column(String(64), default="ResolveAI-Agent")
    reviewer_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    review_comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    executed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    execution_claimed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resume_completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    governance_recorded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    incident: Mapped[Incident] = relationship(back_populates="approvals")


class AuditLog(Base):
    """Immutable security & governance audit trail."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    actor_id: Mapped[str] = mapped_column(String(64))
    actor_role: Mapped[str] = mapped_column(String(32))
    incident_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("incidents.id"), nullable=True, index=True
    )
    session_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(120))
    target: Mapped[str] = mapped_column(String(120))
    decision: Mapped[str] = mapped_column(String(32))  # allowed, blocked, approved, rejected
    details_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WorkflowMetadata(Base):
    """LangGraph workflow execution tracking and observability metrics."""

    __tablename__ = "workflow_metadata"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), index=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    thread_id: Mapped[str] = mapped_column(String(64), index=True)
    llm_mode: Mapped[str] = mapped_column(String(64))
    current_node: Mapped[str] = mapped_column(String(64), default="start")
    status: Mapped[str] = mapped_column(
        String(32), default="running", index=True
    )  # running, awaiting_clarification, awaiting_approval, completed, escalated, failed
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    rag_retry_count: Mapped[int] = mapped_column(Integer, default=0)
    total_latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    node_trace_json: Mapped[str] = mapped_column(Text, default="[]")
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    incident: Mapped[Incident] = relationship(back_populates="workflow_runs")
