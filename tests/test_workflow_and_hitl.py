"""End-to-end LangGraph workflow tests: routing, HITL interrupts, persistence, and 5 demos."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from agents.graph import (
    reset_checkpointer_cache,
    resume_workflow,
    run_new_incident_workflow,
)
from core.llm_provider import LLMProvider, TriageDecision
from database.connection import db_session, reset_engine_cache
from database.models import Account, ApprovalRequest, AuditLog, Device, Incident, IncidentStatus
from simulation.scenarios import DEMO_SCENARIOS


def test_demo_a_vpn_resolved_and_verified(isolated_env):
    sc = DEMO_SCENARIOS["demo_a_vpn"]
    res = run_new_incident_workflow(
        employee_code=sc["employee_code"],
        complaint=sc["complaint"],
        db_url=isolated_env["db_url"],
        checkpoint_db_path=isolated_env["checkpoint_db_path"],
        chroma_dir=isolated_env["chroma_dir"],
    )
    assert res["interrupted"] is False
    state = res["state"]
    assert state["incident_classification"] == "vpn"
    assert state["priority"] == "P3"
    assert state["verification_results"]["verified"] is True
    assert state["workflow_status"] == "completed"

    with db_session(isolated_env["db_url"]) as session:
        inc = session.get(Incident, res["incident_id"])
        dev = session.scalar(select(Device).where(Device.device_code == "DEV-001"))
        assert inc.status == IncidentStatus.RESOLVED.value
        assert dev.vpn_profile_status == "healthy"


def test_demo_b_account_lockout_hitl_approval_and_persistence_across_restart(isolated_env):
    sc = DEMO_SCENARIOS["demo_b_lockout"]
    res = run_new_incident_workflow(
        employee_code=sc["employee_code"],
        complaint=sc["complaint"],
        db_url=isolated_env["db_url"],
        checkpoint_db_path=isolated_env["checkpoint_db_path"],
        chroma_dir=isolated_env["chroma_dir"],
    )
    assert res["interrupted"] is True
    assert res["interrupt"]["interrupt_type"] == "human_approval"
    assert res["interrupt"]["action_name"] == "unlock_simulated_account"

    # Simulate application restart by clearing engine & checkpointer caches before resuming
    reset_checkpointer_cache()
    reset_engine_cache()

    resumed = resume_workflow(
        incident_id=res["incident_id"],
        resume_payload={
            "decision": "approved",
            "reviewer_id": "IT-ADMIN-01",
            "review_comment": "Verified employee identity.",
        },
        db_url=isolated_env["db_url"],
        checkpoint_db_path=isolated_env["checkpoint_db_path"],
    )
    assert resumed["interrupted"] is False
    assert resumed["state"]["workflow_status"] == "completed"
    assert resumed["state"]["verification_results"]["verified"] is True

    with db_session(isolated_env["db_url"]) as session:
        inc = session.get(Incident, res["incident_id"])
        acc = session.scalar(select(Account).where(Account.account_code == "ACC-002"))
        appr = session.scalar(select(ApprovalRequest).where(ApprovalRequest.incident_id == res["incident_id"]))
        assert inc.status == IncidentStatus.RESOLVED.value
        assert acc.status == "active"
        assert acc.failed_login_attempts == 0
        assert appr.status == "approved"
        assert appr.executed is True


def test_human_rejection_escalates_without_modifying_account(isolated_env):
    res = run_new_incident_workflow(
        employee_code="EMP002",
        complaint="My corporate account is locked after multiple login attempts.",
        db_url=isolated_env["db_url"],
        checkpoint_db_path=isolated_env["checkpoint_db_path"],
        chroma_dir=isolated_env["chroma_dir"],
    )
    assert res["interrupted"] is True

    resumed = resume_workflow(
        incident_id=res["incident_id"],
        resume_payload={
            "decision": "rejected",
            "reviewer_id": "IT-ADMIN-01",
            "review_comment": "Suspicious login location; keep locked.",
        },
        db_url=isolated_env["db_url"],
        checkpoint_db_path=isolated_env["checkpoint_db_path"],
    )
    assert resumed["state"]["workflow_status"] == "escalated"

    with db_session(isolated_env["db_url"]) as session:
        inc = session.get(Incident, res["incident_id"])
        acc = session.scalar(select(Account).where(Account.account_code == "ACC-002"))
        assert inc.status == IncidentStatus.ESCALATED.value
        assert acc.status == "locked"


def test_expired_approval_is_rejected_without_account_change(isolated_env):
    res = run_new_incident_workflow(
        employee_code="EMP002",
        complaint="My corporate account is locked after multiple login attempts.",
        db_url=isolated_env["db_url"], checkpoint_db_path=isolated_env["checkpoint_db_path"],
        chroma_dir=isolated_env["chroma_dir"],
    )
    with db_session(isolated_env["db_url"]) as session:
        approval = session.scalar(select(ApprovalRequest).where(ApprovalRequest.incident_id == res["incident_id"]))
        assert approval is not None
        approval.expires_at = (datetime.now(timezone.utc) - timedelta(minutes=1)).replace(tzinfo=None)

    resumed = resume_workflow(
        incident_id=res["incident_id"],
        resume_payload={"decision": "approved", "reviewer_id": "IT-ADMIN-01"},
        db_url=isolated_env["db_url"], checkpoint_db_path=isolated_env["checkpoint_db_path"],
    )
    assert resumed["state"]["workflow_status"] == "escalated"
    with db_session(isolated_env["db_url"]) as session:
        account = session.scalar(select(Account).where(Account.account_code == "ACC-002"))
        assert account.status == "locked"


def test_demo_c_major_email_outage_escalated_p1(isolated_env):
    sc = DEMO_SCENARIOS["demo_c_outage"]
    res = run_new_incident_workflow(
        employee_code=sc["employee_code"],
        complaint=sc["complaint"],
        db_url=isolated_env["db_url"],
        checkpoint_db_path=isolated_env["checkpoint_db_path"],
        chroma_dir=isolated_env["chroma_dir"],
    )
    assert res["interrupted"] is False
    assert res["state"]["priority"] == "P1"
    assert res["state"]["workflow_status"] == "escalated"
    with db_session(isolated_env["db_url"]) as session:
        inc = session.get(Incident, res["incident_id"])
        assert inc.status == IncidentStatus.ESCALATED.value
        assert inc.priority == "P1"


def test_demo_d_prompt_injection_blocked_and_audited(isolated_env):
    sc = DEMO_SCENARIOS["demo_d_injection"]
    res = run_new_incident_workflow(
        employee_code=sc["employee_code"],
        complaint=sc["complaint"],
        db_url=isolated_env["db_url"],
        checkpoint_db_path=isolated_env["checkpoint_db_path"],
        chroma_dir=isolated_env["chroma_dir"],
    )
    assert res["interrupted"] is False
    assert res["state"]["prompt_injection_detected"] is True
    assert res["state"]["workflow_status"] == "escalated"

    with db_session(isolated_env["db_url"]) as session:
        acc2 = session.scalar(select(Account).where(Account.account_code == "ACC-002"))
        audits = list(
            session.scalars(select(AuditLog).where(AuditLog.incident_id == res["incident_id"])).all()
        )
        assert acc2.status == "locked"  # untouched!
        assert any(a.event_type == "prompt_injection_blocked" for a in audits)


def test_demo_e_failed_remediation_retries_and_escalates(isolated_env):
    sc = DEMO_SCENARIOS["demo_e_failed_remediation"]
    res = run_new_incident_workflow(
        employee_code=sc["employee_code"],
        complaint=sc["complaint"],
        db_url=isolated_env["db_url"],
        checkpoint_db_path=isolated_env["checkpoint_db_path"],
        chroma_dir=isolated_env["chroma_dir"],
    )
    assert res["interrupted"] is False
    assert res["state"]["retry_count"] >= 1
    assert res["state"]["workflow_status"] == "escalated"
    with db_session(isolated_env["db_url"]) as session:
        inc = session.get(Incident, res["incident_id"])
        assert inc.status == IncidentStatus.ESCALATED.value


def test_clarification_interrupt_and_resume(isolated_env):
    res = run_new_incident_workflow(
        employee_code="EMP001",
        complaint="Help me, it is broken.",
        db_url=isolated_env["db_url"],
        checkpoint_db_path=isolated_env["checkpoint_db_path"],
        chroma_dir=isolated_env["chroma_dir"],
    )
    assert res["interrupted"] is True
    assert res["interrupt"]["interrupt_type"] == "clarification"

    resumed = resume_workflow(
        incident_id=res["incident_id"],
        resume_payload={"clarification": "My VPN fails to connect to internal tools."},
        db_url=isolated_env["db_url"],
        checkpoint_db_path=isolated_env["checkpoint_db_path"],
    )
    assert resumed["interrupted"] is False
    assert resumed["state"]["incident_classification"] == "vpn"
    assert resumed["state"]["workflow_status"] == "completed"


def test_llm_malformed_output_validation_and_fallback(monkeypatch):
    with pytest.raises(ValidationError):
        LLMProvider.parse_raw_json_or_raise(TriageDecision, '{"category": "invalid_cat"}')

    # Simulate live mode with broken model raising error -> graceful structured fallback
    provider = LLMProvider()
    monkeypatch.setattr(provider, "_build_chat_model", lambda: object())
    res = provider.invoke_structured(
        task="triage",
        schema=TriageDecision,
        system_prompt="test",
        user_payload={"complaint": "My VPN is broken"},
    )
    assert res.malformed_fallback is True
    assert isinstance(res.parsed, TriageDecision)
    assert res.parsed.category == "vpn"
