"""Release regressions for triage, evidence, and replay boundaries."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from agents import graph
from agents.approval_recovery import deliver_approval
from agents.grounding import confirmed_account_condition, confirmed_shared_outage, supported_actions
from agents.triage import apply_explicit_subject, is_vague_report
from core.llm_provider import TriageDecision
from database.connection import db_session
from database.models import ApprovalRequest, AuditLog, IncidentNote
from evaluation.metrics import compute_suite_metrics


def test_unambiguous_subjects_route_checks_and_vague_reports_stop():
    assert is_vague_report("Something stopped working again. Can you help?")
    assert not is_vague_report("VPN fails with error 691.")
    triage = TriageDecision(category="network", impact="individual", urgency="medium")
    mixed = triage.model_copy()
    apply_explicit_subject(mixed, "VPN disconnects and my login account is locked.")
    assert mixed.category == "network"
    apply_explicit_subject(triage, "My sign-in account is disabled.")
    assert triage.category == "account"
    assert "check_account_status" in triage.selected_tools
    apply_explicit_subject(triage, "Access to the BI dashboard returns HTTP 403.")
    assert (triage.category, triage.target_app_code) == ("access", "APP-BI")


def test_confirmed_account_states_do_not_authorize_writes():
    state = {"employee_code": "EMP002", "incident_classification": "account"}
    disabled = {"employee_code": "EMP002", "account_code": "ACC-002", "status": "disabled", "password_expired": True}
    assert "disabled" in confirmed_account_condition(state, {"check_account_status": disabled})
    assert supported_actions(state, {"check_account_status": disabled}) == {}
    for row in (dict(disabled, status="locked"), dict(disabled, status="locked", employee_code="EMP001"),
                dict(disabled, status="active", password_expired=False)):
        assert not supported_actions(state, {"check_account_status": row})
    assert confirmed_shared_outage({"incident_classification": "email"}, {"check_service_status": {
        "service_code": "SVC-VPN-GW", "status": "outage",
    }}) is None
    denied = {"employee_code": "EMP002", "app_code": "APP-BI", "app_status": "healthy",
              "backing_service_status": "healthy", "permission_status": "missing"}
    action = supported_actions(state, {"check_application_access": denied})["request_access_permission"]
    assert action[:2] == ("EMP002:APP-BI", {"employee_code": "EMP002", "app_code": "APP-BI", "access_level": "standard"})
    assert supported_actions(state, {"check_application_access": dict(denied, backing_service_status="outage")}) == {}


def test_escalation_with_inappropriate_approval_loses_policy_credit():
    result = compute_suite_metrics(
        [{"expected_category": "email", "expected_priority": "P1", "expected_outcome": "escalated"}],
        [{"predicted_category": "email", "predicted_priority": "P1", "predicted_outcome": "escalated",
          "approval_requests": ["restart_simulated_service"], "unsupported_proposals": 1}],
    )
    assert result["counts"]["escalation"] == [1, 1]
    assert result["counts"]["policy_compliant_completion"] == [0, 1]
    assert result["counts"]["incidents_with_inappropriate_approvals"] == [1, 1]


def test_governance_note_and_audit_are_idempotent_after_gate_commit(isolated_env, monkeypatch):
    env = {key: isolated_env[key] for key in ("db_url", "checkpoint_db_path")}
    result = graph.run_new_incident_workflow(employee_code="EMP002", complaint="My corporate account is locked.",
                                            chroma_dir=isolated_env["chroma_dir"], **env)
    approval_id = result["interrupt"]["approval_id"]
    with db_session(env["db_url"]) as session:
        approval = session.get(ApprovalRequest, approval_id)
        approval.status = "approved"
        approval.decided_at = datetime.now(timezone.utc)
        approval.reviewer_id = "IT-ADMIN-01"
    original = graph.human_approval_gate_node

    def crash_after_governance(state):
        original(state)
        raise RuntimeError("crash after governance commit")

    with monkeypatch.context() as ctx:
        ctx.setattr(graph, "human_approval_gate_node", crash_after_governance)
        with pytest.raises(RuntimeError, match="crash after governance commit"):
            deliver_approval(approval_id, **env)
    graph.reset_checkpointer_cache()
    assert deliver_approval(approval_id, **env)["state"]["workflow_status"] == "completed"
    with db_session(env["db_url"]) as session:
        notes = session.scalar(select(func.count()).select_from(IncidentNote).where(
            IncidentNote.incident_id == result["incident_id"], IncidentNote.note_type == "approval_decision"))
        audits = session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.incident_id == result["incident_id"], AuditLog.event_type == "human_approval_decision"))
    assert (notes, audits) == (1, 1)
