"""Agent 4: Remediation Execution, Post-Action Verification, Retries, and Escalation."""

from __future__ import annotations

import time
from typing import Any

from agents.state import ResolveAIState, append_trace
from core.config import get_settings
from core.security import compute_action_hash
from database.connection import db_session
from database.models import ApprovalRequest, IncidentStatus
from tools.diagnostic_tools import (
    check_account_status,
    check_application_access,
    check_network_connectivity,
    check_service_status,
    check_vpn_status,
)
from tools.remediation_tools import (
    clear_application_cache,
    refresh_vpn_configuration,
    request_access_permission,
    request_password_reset,
    restart_simulated_service,
    unlock_simulated_account,
)
from tools.ticket_tools import (
    add_incident_note,
    close_incident,
    escalate_incident,
    update_incident_status,
)


def execute_remediation_node(state: ResolveAIState) -> dict[str, Any]:
    """Execute the permitted Level 2 or approved Level 3 remediation tool."""
    start = time.perf_counter()
    db_url = state.get("db_url")
    incident_id = state["incident_id"]
    workflow_id = state["workflow_id"]
    plan = state.get("proposed_remediation") or {}
    action_name = plan.get("action_name")
    params = dict(plan.get("parameters") or {})
    approval_id = state.get("approval_id")
    inj = bool(state.get("prompt_injection_detected", False))
    iteration = int(state.get("iteration_count", 0)) + 1

    if approval_id and action_name and not inj:
        with db_session(db_url) as session:
            approval = session.get(ApprovalRequest, approval_id)
            expected_hash = compute_action_hash(incident_id, action_name, str(plan.get("target_id", "")), params)
            if (approval and approval.executed and approval.status == "approved"
                    and approval.workflow_id == workflow_id and approval.incident_id == incident_id
                    and approval.action_hash == expected_hash):
                trace, metrics = append_trace(
                    state, "execute_remediation", "Committed remediation recovered; verifying current state"
                )
                return {"execution_results": {"status": "success", "reconciled": True},
                        "iteration_count": iteration, "node_trace": trace, "execution_metrics": metrics}

    update_incident_status(
        incident_id,
        IncidentStatus.IN_PROGRESS,
        workflow_id=workflow_id,
        node_name="execute_remediation",
        db_url=db_url,
    )

    if action_name == "refresh_vpn_configuration":
        res = refresh_vpn_configuration(
            employee_code=params.get("employee_code", state["employee_code"]),
            incident_id=incident_id,
            workflow_id=workflow_id,
            node_name="execute_remediation",
            prompt_injection_detected=inj,
            db_url=db_url,
        )
    elif action_name == "clear_application_cache":
        res = clear_application_cache(
            app_code=params.get("app_code", state.get("target_app_code") or "APP-ERP"),
            incident_id=incident_id,
            workflow_id=workflow_id,
            node_name="execute_remediation",
            prompt_injection_detected=inj,
            db_url=db_url,
        )
    elif action_name == "unlock_simulated_account":
        res = unlock_simulated_account(
            account_code=params.get("account_code", plan.get("target_id", "")),
            incident_id=incident_id,
            workflow_id=workflow_id,
            node_name="execute_remediation",
            approval_id=approval_id,
            prompt_injection_detected=inj,
            db_url=db_url,
        )
    elif action_name == "request_password_reset":
        res = request_password_reset(
            account_code=params.get("account_code", plan.get("target_id", "")),
            incident_id=incident_id,
            workflow_id=workflow_id,
            node_name="execute_remediation",
            approval_id=approval_id,
            prompt_injection_detected=inj,
            db_url=db_url,
        )
    elif action_name == "request_access_permission":
        res = request_access_permission(
            employee_code=params.get("employee_code", state["employee_code"]),
            app_code=params.get("app_code", state.get("target_app_code") or "APP-BI"),
            access_level=params.get("access_level", "standard"),
            incident_id=incident_id,
            workflow_id=workflow_id,
            node_name="execute_remediation",
            approval_id=approval_id,
            prompt_injection_detected=inj,
            db_url=db_url,
        )
    elif action_name == "restart_simulated_service":
        res = restart_simulated_service(
            service_code=params.get("service_code", plan.get("target_id", "")),
            incident_id=incident_id,
            workflow_id=workflow_id,
            node_name="execute_remediation",
            approval_id=approval_id,
            prompt_injection_detected=inj,
            db_url=db_url,
        )
    else:
        dur = (time.perf_counter() - start) * 1000
        trace, metrics = append_trace(
            state, "execute_remediation", f"Unsupported action '{action_name}'", dur
        )
        return {
            "execution_results": {"status": "failed", "message": f"Unsupported action {action_name}"},
            "escalation_reason": f"Unsupported remediation tool '{action_name}'.",
            "iteration_count": iteration,
            "node_trace": trace,
            "execution_metrics": metrics,
        }

    add_incident_note(
        incident_id=incident_id,
        author_id="ResolveAI-Remediation",
        content=f"Executed {action_name}: status={res.status} — {res.message}",
        note_type="remediation",
        workflow_id=workflow_id,
        node_name="execute_remediation",
        db_url=db_url,
    )

    dur = (time.perf_counter() - start) * 1000
    trace, metrics = append_trace(
        state, "execute_remediation", f"{action_name} -> {res.status}", dur
    )
    metrics["tool_calls"] = int(metrics.get("tool_calls", 0)) + 1

    return {
        "execution_results": res.model_dump(),
        "iteration_count": iteration,
        "node_trace": trace,
        "execution_metrics": metrics,
    }


def verify_and_finalize_node(state: ResolveAIState) -> dict[str, Any]:
    """Re-run diagnostic verification against persistent DB state; resolve or trigger retry/escalation."""
    start = time.perf_counter()
    db_url = state.get("db_url")
    incident_id = state["incident_id"]
    workflow_id = state["workflow_id"]
    emp_code = state["employee_code"]
    plan = state.get("proposed_remediation") or {}
    action_name = plan.get("action_name")
    exec_res = state.get("execution_results") or {}
    retry_count = int(state.get("retry_count", 0))
    max_retries = min(get_settings().max_retries, 1)  # bounded retry on Level 2 actions

    verified = False
    verification_detail: dict[str, Any] = {}
    tool_calls_inc = 0

    if exec_res.get("status") != "success":
        verified = False
        verification_detail = {
            "verified": False,
            "reason": exec_res.get("message", "Remediation execution did not succeed."),
        }
    elif action_name == "refresh_vpn_configuration":
        vpn_chk = check_vpn_status(
            emp_code, incident_id=incident_id, workflow_id=workflow_id, node_name="verify_and_finalize", db_url=db_url
        )
        net_chk = check_network_connectivity(
            emp_code, incident_id=incident_id, workflow_id=workflow_id, node_name="verify_and_finalize", db_url=db_url
        )
        tool_calls_inc = 2
        verified = (
            vpn_chk.status == "success"
            and vpn_chk.data.get("vpn_profile_status") == "healthy"
            and net_chk.data.get("network_status") == "connected"
        )
        verification_detail = {"vpn": vpn_chk.data, "network": net_chk.data, "verified": verified}
    elif action_name == "clear_application_cache":
        app_code = (plan.get("parameters") or {}).get("app_code") or state.get("target_app_code") or "APP-ERP"
        app_chk = check_application_access(
            emp_code, app_code, incident_id=incident_id, workflow_id=workflow_id, node_name="verify_and_finalize", db_url=db_url
        )
        tool_calls_inc = 1
        verified = (
            app_chk.status == "success"
            and app_chk.data.get("cache_health") == "clean"
            and app_chk.data.get("app_status") == "healthy"
        )
        verification_detail = {"application": app_chk.data, "verified": verified}
    elif action_name == "unlock_simulated_account":
        acc_chk = check_account_status(
            emp_code, incident_id=incident_id, workflow_id=workflow_id, node_name="verify_and_finalize", db_url=db_url
        )
        tool_calls_inc = 1
        verified = acc_chk.status == "success" and acc_chk.data.get("status") == "active"
        verification_detail = {"account": acc_chk.data, "verified": verified}
    elif action_name == "request_password_reset":
        acc_chk = check_account_status(
            emp_code, incident_id=incident_id, workflow_id=workflow_id, node_name="verify_and_finalize", db_url=db_url
        )
        tool_calls_inc = 1
        verified = acc_chk.status == "success" and bool(acc_chk.data.get("password_reset_pending"))
        verification_detail = {"account": acc_chk.data, "verified": verified}
    elif action_name == "request_access_permission":
        app_code = (plan.get("parameters") or {}).get("app_code") or "APP-BI"
        app_chk = check_application_access(
            emp_code, app_code, incident_id=incident_id, workflow_id=workflow_id, node_name="verify_and_finalize", db_url=db_url
        )
        tool_calls_inc = 1
        verified = app_chk.status == "success" and app_chk.data.get("permission_status") == "active"
        verification_detail = {"application": app_chk.data, "verified": verified}
    elif action_name == "restart_simulated_service":
        svc_code = (plan.get("parameters") or {}).get("service_code") or state.get("target_service_code") or ""
        svc_chk = check_service_status(
            svc_code, incident_id=incident_id, workflow_id=workflow_id, node_name="verify_and_finalize", db_url=db_url
        )
        tool_calls_inc = 1
        verified = svc_chk.status == "success" and svc_chk.data.get("status") == "healthy"
        verification_detail = {"service": svc_chk.data, "verified": verified}

    if verified:
        summary = (
            f"Verified resolution after {action_name} on {plan.get('target_id')}. "
            f"Root cause: {state.get('probable_root_cause')}. "
            f"Citations: {', '.join(state.get('kb_citations', []))}."
        )
        close_incident(
            incident_id=incident_id,
            resolution_summary=summary,
            final_status=IncidentStatus.RESOLVED,
            workflow_id=workflow_id,
            node_name="verify_and_finalize",
            db_url=db_url,
        )
        dur = (time.perf_counter() - start) * 1000
        trace, metrics = append_trace(
            state, "verify_and_finalize", f"Verification PASSED; resolved {state['incident_number']}", dur
        )
        metrics["tool_calls"] = int(metrics.get("tool_calls", 0)) + tool_calls_inc
        return {
            "verification_results": verification_detail,
            "final_resolution": summary,
            "workflow_status": "completed",
            "node_trace": trace,
            "execution_metrics": metrics,
        }

    # Verification failed -> allow bounded retry ONLY for Level 2 actions if retry budget remains
    can_retry = (
        not state.get("requires_approval")
        and exec_res.get("status") != "blocked"
        and retry_count < max_retries
    )
    if can_retry:
        add_incident_note(
            incident_id=incident_id,
            author_id="ResolveAI-Verification",
            content=f"Post-remediation verification failed; performing bounded retry ({retry_count + 1}/{max_retries}).",
            note_type="verification",
            workflow_id=workflow_id,
            node_name="verify_and_finalize",
            db_url=db_url,
        )
        dur = (time.perf_counter() - start) * 1000
        trace, metrics = append_trace(
            state, "verify_and_finalize", f"Verification FAILED; retrying ({retry_count + 1})", dur
        )
        metrics["tool_calls"] = int(metrics.get("tool_calls", 0)) + tool_calls_inc
        return {
            "verification_results": {**verification_detail, "should_retry": True},
            "retry_count": retry_count + 1,
            "node_trace": trace,
            "execution_metrics": metrics,
        }

    # Exhausted retries or Level 3 blocked/failed -> prepare escalation
    reason = (
        verification_detail.get("reason")
        or f"Post-remediation verification failed after {action_name}; persistent fault remains."
    )
    dur = (time.perf_counter() - start) * 1000
    trace, metrics = append_trace(
        state, "verify_and_finalize", f"Verification FAILED; escalating: {reason[:80]}", dur
    )
    metrics["tool_calls"] = int(metrics.get("tool_calls", 0)) + tool_calls_inc
    return {
        "verification_results": {**verification_detail, "should_retry": False},
        "escalation_reason": reason,
        "escalation_group": "Tier-3-Application-Engineering",
        "node_trace": trace,
        "execution_metrics": metrics,
    }


def escalate_ticket_node(state: ResolveAIState) -> dict[str, Any]:
    """Escalate unresolved, rejected, outage, or security-blocked incidents safely."""
    start = time.perf_counter()
    db_url = state.get("db_url")
    incident_id = state["incident_id"]
    workflow_id = state["workflow_id"]
    reason = state.get("escalation_reason") or "Incident requires human specialist intervention."
    group = state.get("escalation_group") or "Tier-3-Escalation"

    escalate_incident(
        incident_id=incident_id,
        reason=reason,
        assigned_group=group,
        workflow_id=workflow_id,
        node_name="escalate_ticket",
        db_url=db_url,
    )
    summary = f"Escalated to {group}: {reason}"
    dur = (time.perf_counter() - start) * 1000
    trace, metrics = append_trace(
        state, "escalate_ticket", summary[:100], dur
    )
    return {
        "final_resolution": summary,
        "workflow_status": "escalated",
        "node_trace": trace,
        "execution_metrics": metrics,
    }
