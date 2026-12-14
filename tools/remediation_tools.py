"""Level 2 and Level 3 persistent state-changing simulated remediation tools."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select, update

from core.policy_engine import evaluate_action_policy
from core.security import compute_action_hash
from database.connection import db_session
from database.models import (
    Account,
    Application,
    ApprovalRequest,
    AuditLog,
    Device,
    Employee,
    Incident,
    Permission,
    Service,
)
from tools.base import ToolResult, execute_tool_with_audit


class RefreshVpnInput(BaseModel):
    employee_code: str = Field(..., min_length=2, max_length=32)
    incident_id: int = Field(..., ge=1)


class ClearAppCacheInput(BaseModel):
    app_code: str = Field(..., min_length=2, max_length=40)
    incident_id: int = Field(..., ge=1)


class UnlockAccountInput(BaseModel):
    account_code: str = Field(..., min_length=2, max_length=32)
    incident_id: int = Field(..., ge=1)
    approval_id: Optional[int] = None


class PasswordResetInput(BaseModel):
    account_code: str = Field(..., min_length=2, max_length=32)
    incident_id: int = Field(..., ge=1)
    approval_id: Optional[int] = None


class AccessPermissionInput(BaseModel):
    employee_code: str = Field(..., min_length=2, max_length=32)
    app_code: str = Field(..., min_length=2, max_length=40)
    access_level: str = Field(default="standard", pattern="^(standard|admin)$")
    incident_id: int = Field(..., ge=1)
    approval_id: Optional[int] = None


class RestartServiceInput(BaseModel):
    service_code: str = Field(..., min_length=2, max_length=40)
    incident_id: int = Field(..., ge=1)
    approval_id: Optional[int] = None


def _verify_level3_approval_and_mark_once(
    session,
    *,
    incident_id: int,
    action_name: str,
    target_id: str,
    parameters: dict[str, Any],
    approval_id: int | None,
    prompt_injection_detected: bool = False,
) -> tuple[bool, str, ApprovalRequest | None]:
    """Enforce Level 3 approval, parameter binding, and duplicate execution guard inside tool."""
    expected_hash = compute_action_hash(incident_id, action_name, target_id, parameters)

    approval: ApprovalRequest | None = None
    if approval_id is not None:
        approval = session.get(ApprovalRequest, approval_id)
    else:
        approval = session.scalar(
            select(ApprovalRequest)
            .where(
                ApprovalRequest.incident_id == incident_id,
                ApprovalRequest.action_name == action_name,
                ApprovalRequest.target_id == target_id,
            )
            .order_by(ApprovalRequest.id.desc())
        )

    if approval is None:
        decision = evaluate_action_policy(
            incident_id=incident_id,
            action_name=action_name,
            target_id=target_id,
            parameters=parameters,
            prompt_injection_detected=prompt_injection_detected,
        )
        return False, decision.reason, None

    if (approval.incident_id, approval.action_name, approval.target_id) != (incident_id, action_name, target_id):
        return False, "Approval is bound to a different incident or action.", approval
    if not approval.reviewer_id or json.loads(approval.parameters_json) != parameters:
        return False, "Approval reviewer or parameter binding is invalid.", approval
    incident = session.get(Incident, incident_id)
    if incident is None:
        return False, "The approved incident is unavailable.", approval
    if action_name in {"unlock_simulated_account", "request_password_reset"}:
        owner_id = session.scalar(select(Account.employee_id).where(Account.account_code == target_id))
        if owner_id != incident.employee_id:
            return False, "The account is outside the incident requester scope.", approval
    if action_name == "request_access_permission":
        owner_code = session.scalar(select(Employee.employee_code).where(Employee.id == incident.employee_id))
        if owner_code != parameters.get("employee_code"):
            return False, "The access request is outside the incident requester scope.", approval
    if approval.executed:
        return False, f"Duplicate execution prevented: approval {approval.approval_code} already executed.", approval
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    if approval.expires_at and approval.expires_at <= now_utc:
        approval.status = "expired"
        return False, f"Approval {approval.approval_code} has expired.", approval

    decision = evaluate_action_policy(
        incident_id=incident_id,
        action_name=action_name,
        target_id=target_id,
        parameters=parameters,
        prompt_injection_detected=prompt_injection_detected,
        approved_action_hash=approval.action_hash,
        approval_status=approval.status,
    )
    if not decision.permitted or expected_hash != approval.action_hash:
        return False, decision.reason, approval

    # The claim, mutation, and executed marker belong to one SQLite transaction.
    # A prior claim without an executed marker can be retried after a failed precondition.
    claim = session.execute(
        update(ApprovalRequest)
        .where(ApprovalRequest.id == approval.id, ApprovalRequest.status == "approved",
               ApprovalRequest.action_hash == expected_hash, ApprovalRequest.executed.is_(False))
        .values(execution_claimed_at=now_utc)
    )
    if claim.rowcount != 1:
        return False, f"Duplicate or concurrent execution prevented for {approval.approval_code}.", approval
    session.flush()
    session.refresh(approval)

    return True, decision.reason, approval


def refresh_vpn_configuration(
    employee_code: str,
    incident_id: int,
    *,
    workflow_id: str = "direct",
    node_name: str = "remediation",
    prompt_injection_detected: bool = False,
    db_url: str | None = None,
) -> ToolResult:
    """Level 2 simulated remediation: refresh stale/corrupted endpoint VPN profile."""
    inp = RefreshVpnInput(employee_code=employee_code.strip().upper(), incident_id=incident_id)

    def _run():
        with db_session(db_url) as session:
            inc = session.get(Incident, inp.incident_id)
            emp = session.scalar(select(Employee).where(Employee.employee_code == inp.employee_code))
            if not inc or not emp:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "ENTITY_NOT_FOUND",
                    "_tool_message": "Incident or employee not found.",
                }
            inc_emp = session.get(Employee, inc.employee_id)
            decision = evaluate_action_policy(
                incident_id=inp.incident_id,
                action_name="refresh_vpn_configuration",
                target_id=inp.employee_code,
                parameters={"employee_code": inp.employee_code},
                prompt_injection_detected=prompt_injection_detected,
                target_owner_employee=emp.employee_code,
                incident_employee=inc_emp.employee_code if inc_emp else None,
            )
            if not decision.permitted:
                return {
                    "_tool_status": "blocked",
                    "_tool_error": "POLICY_BLOCKED",
                    "_tool_message": decision.reason,
                }
            dev = session.scalar(select(Device).where(Device.employee_id == emp.id))
            if not dev:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "MISSING_DEVICE",
                    "_tool_message": f"No device assigned to {emp.employee_code}.",
                }
            prev_status = dev.vpn_profile_status
            dev.vpn_profile_status = "healthy"
            dev.dns_server = "10.20.0.10"
            if dev.network_status == "limited":
                dev.network_status = "connected"
            return {
                "device_code": dev.device_code,
                "previous_vpn_profile_status": prev_status,
                "new_vpn_profile_status": dev.vpn_profile_status,
                "dns_server": dev.dns_server,
                "_tool_message": f"Refreshed VPN profile on {dev.device_code} ({prev_status} -> healthy).",
            }

    return execute_tool_with_audit(
        tool_name="refresh_vpn_configuration",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )


def clear_application_cache(
    app_code: str,
    incident_id: int,
    *,
    workflow_id: str = "direct",
    node_name: str = "remediation",
    prompt_injection_detected: bool = False,
    db_url: str | None = None,
) -> ToolResult:
    """Level 2 simulated remediation: clear corrupted application cache."""
    inp = ClearAppCacheInput(app_code=app_code.strip().upper(), incident_id=incident_id)

    def _run():
        with db_session(db_url) as session:
            decision = evaluate_action_policy(
                incident_id=inp.incident_id,
                action_name="clear_application_cache",
                target_id=inp.app_code,
                parameters={"app_code": inp.app_code},
                prompt_injection_detected=prompt_injection_detected,
            )
            if not decision.permitted:
                return {
                    "_tool_status": "blocked",
                    "_tool_error": "POLICY_BLOCKED",
                    "_tool_message": decision.reason,
                }
            app = session.scalar(select(Application).where(Application.app_code == inp.app_code))
            if not app:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "APP_NOT_FOUND",
                    "_tool_message": f"Application {inp.app_code} not found.",
                }
            prev_cache = app.cache_health
            if app.remediation_mode == "unresolvable_cache_fail":
                # Persistent failure mode: action ran, but underlying backend corruption prevents recovery
                return {
                    "app_code": app.app_code,
                    "previous_cache_health": prev_cache,
                    "new_cache_health": app.cache_health,
                    "app_status": app.status,
                    "cache_cleared": False,
                    "_tool_message": (
                        f"Attempted cache clear on {app.app_code}, but cache_health remained "
                        f"'{app.cache_health}' due to backend degradation."
                    ),
                }
            app.cache_health = "clean"
            svc = session.get(Service, app.service_id) if app.service_id else None
            if svc and svc.status == "healthy":
                app.status = "healthy"
            return {
                "app_code": app.app_code,
                "previous_cache_health": prev_cache,
                "new_cache_health": app.cache_health,
                "app_status": app.status,
                "cache_cleared": True,
                "_tool_message": f"Cleared cache for {app.app_code} ({prev_cache} -> clean).",
            }

    return execute_tool_with_audit(
        tool_name="clear_application_cache",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )


def unlock_simulated_account(
    account_code: str,
    incident_id: int,
    *,
    workflow_id: str = "direct",
    node_name: str = "remediation",
    approval_id: int | None = None,
    prompt_injection_detected: bool = False,
    db_url: str | None = None,
) -> ToolResult:
    """Level 3 sensitive remediation: unlock locked corporate account after human approval."""
    inp = UnlockAccountInput(
        account_code=account_code.strip().upper(),
        incident_id=incident_id,
        approval_id=approval_id,
    )

    def _run():
        with db_session(db_url) as session:
            params = {"account_code": inp.account_code}
            ok, reason, approval = _verify_level3_approval_and_mark_once(
                session,
                incident_id=inp.incident_id,
                action_name="unlock_simulated_account",
                target_id=inp.account_code,
                parameters=params,
                approval_id=inp.approval_id,
                prompt_injection_detected=prompt_injection_detected,
            )
            if not ok:
                session.add(
                    AuditLog(
                        event_type="unauthorized_remediation_blocked",
                        actor_id="ResolveAI-Agent",
                        actor_role="agent",
                        incident_id=inp.incident_id,
                        action="unlock_simulated_account",
                        target=inp.account_code,
                        decision="blocked",
                        details_json=json.dumps({"reason": reason}),
                    )
                )
                return {
                    "_tool_status": "blocked",
                    "_tool_error": "APPROVAL_REQUIRED_OR_INVALID",
                    "_tool_message": reason,
                }

            acc = session.scalar(select(Account).where(Account.account_code == inp.account_code))
            if not acc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "ACCOUNT_NOT_FOUND",
                    "_tool_message": f"Account {inp.account_code} not found.",
                }
            prev_status = acc.status
            acc.status = "active"
            acc.failed_login_attempts = 0
            acc.locked_reason = None
            if approval:
                approval.executed = True
            return {
                "account_code": acc.account_code,
                "username": acc.username,
                "previous_status": prev_status,
                "new_status": acc.status,
                "approval_code": approval.approval_code if approval else None,
                "_tool_message": f"Unlocked account {acc.account_code} ({prev_status} -> active).",
            }

    return execute_tool_with_audit(
        tool_name="unlock_simulated_account",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )


def request_password_reset(
    account_code: str,
    incident_id: int,
    *,
    workflow_id: str = "direct",
    node_name: str = "remediation",
    approval_id: int | None = None,
    prompt_injection_detected: bool = False,
    db_url: str | None = None,
) -> ToolResult:
    """Level 3 sensitive remediation: issue simulated password reset after human approval."""
    inp = PasswordResetInput(
        account_code=account_code.strip().upper(),
        incident_id=incident_id,
        approval_id=approval_id,
    )

    def _run():
        with db_session(db_url) as session:
            params = {"account_code": inp.account_code}
            ok, reason, approval = _verify_level3_approval_and_mark_once(
                session,
                incident_id=inp.incident_id,
                action_name="request_password_reset",
                target_id=inp.account_code,
                parameters=params,
                approval_id=inp.approval_id,
                prompt_injection_detected=prompt_injection_detected,
            )
            if not ok:
                return {
                    "_tool_status": "blocked",
                    "_tool_error": "APPROVAL_REQUIRED_OR_INVALID",
                    "_tool_message": reason,
                }
            acc = session.scalar(select(Account).where(Account.account_code == inp.account_code))
            if not acc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "ACCOUNT_NOT_FOUND",
                    "_tool_message": f"Account {inp.account_code} not found.",
                }
            if acc.status == "disabled":
                return {
                    "_tool_status": "failed",
                    "_tool_error": "ACCOUNT_DISABLED",
                    "_tool_message": f"Cannot reset password for disabled account {acc.account_code}.",
                }
            acc.password_expired = False
            acc.password_reset_pending = True
            if approval:
                approval.executed = True
            return {
                "account_code": acc.account_code,
                "username": acc.username,
                "password_expired": acc.password_expired,
                "password_reset_pending": acc.password_reset_pending,
                "_tool_message": f"Simulated password reset issued for {acc.account_code}.",
            }

    return execute_tool_with_audit(
        tool_name="request_password_reset",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )


def request_access_permission(
    employee_code: str,
    app_code: str,
    access_level: str,
    incident_id: int,
    *,
    workflow_id: str = "direct",
    node_name: str = "remediation",
    approval_id: int | None = None,
    prompt_injection_detected: bool = False,
    db_url: str | None = None,
) -> ToolResult:
    """Level 3 sensitive remediation: grant/reactivate application entitlement after human approval."""
    inp = AccessPermissionInput(
        employee_code=employee_code.strip().upper(),
        app_code=app_code.strip().upper(),
        access_level=access_level.strip().lower(),
        incident_id=incident_id,
        approval_id=approval_id,
    )

    def _run():
        with db_session(db_url) as session:
            target = f"{inp.employee_code}:{inp.app_code}"
            params = {
                "employee_code": inp.employee_code,
                "app_code": inp.app_code,
                "access_level": inp.access_level,
            }
            ok, reason, approval = _verify_level3_approval_and_mark_once(
                session,
                incident_id=inp.incident_id,
                action_name="request_access_permission",
                target_id=target,
                parameters=params,
                approval_id=inp.approval_id,
                prompt_injection_detected=prompt_injection_detected,
            )
            if not ok:
                return {
                    "_tool_status": "blocked",
                    "_tool_error": "APPROVAL_REQUIRED_OR_INVALID",
                    "_tool_message": reason,
                }
            emp = session.scalar(select(Employee).where(Employee.employee_code == inp.employee_code))
            app = session.scalar(select(Application).where(Application.app_code == inp.app_code))
            if not emp or not app:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "ENTITY_NOT_FOUND",
                    "_tool_message": f"Employee {inp.employee_code} or app {inp.app_code} not found.",
                }
            perm = session.scalar(
                select(Permission).where(
                    Permission.employee_id == emp.id,
                    Permission.application_id == app.id,
                )
            )
            if perm is None:
                perm = Permission(
                    employee_id=emp.id,
                    application_id=app.id,
                    access_level=inp.access_level,
                    status="active",
                    granted_by=approval.reviewer_id if approval and approval.reviewer_id else "IT-REVIEWER",
                    is_synthetic=True,
                )
                session.add(perm)
            else:
                perm.access_level = inp.access_level
                perm.status = "active"
                perm.granted_by = approval.reviewer_id if approval and approval.reviewer_id else "IT-REVIEWER"
            if approval:
                approval.executed = True
            return {
                "employee_code": emp.employee_code,
                "app_code": app.app_code,
                "access_level": perm.access_level,
                "permission_status": perm.status,
                "_tool_message": f"Granted {perm.access_level} permission for {emp.employee_code} on {app.app_code}.",
            }

    return execute_tool_with_audit(
        tool_name="request_access_permission",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )


def restart_simulated_service(
    service_code: str,
    incident_id: int,
    *,
    workflow_id: str = "direct",
    node_name: str = "remediation",
    approval_id: int | None = None,
    prompt_injection_detected: bool = False,
    db_url: str | None = None,
) -> ToolResult:
    """Level 3 sensitive remediation: restart a restartable simulated service after human approval."""
    inp = RestartServiceInput(
        service_code=service_code.strip().upper(),
        incident_id=incident_id,
        approval_id=approval_id,
    )

    def _run():
        with db_session(db_url) as session:
            params = {"service_code": inp.service_code}
            ok, reason, approval = _verify_level3_approval_and_mark_once(
                session,
                incident_id=inp.incident_id,
                action_name="restart_simulated_service",
                target_id=inp.service_code,
                parameters=params,
                approval_id=inp.approval_id,
                prompt_injection_detected=prompt_injection_detected,
            )
            if not ok:
                return {
                    "_tool_status": "blocked",
                    "_tool_error": "APPROVAL_REQUIRED_OR_INVALID",
                    "_tool_message": reason,
                }
            svc = session.scalar(select(Service).where(Service.service_code == inp.service_code))
            if not svc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "SERVICE_NOT_FOUND",
                    "_tool_message": f"Service {inp.service_code} not found.",
                }
            if not svc.restart_supported:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "RESTART_NOT_SUPPORTED",
                    "_tool_message": f"Service {svc.service_code} cannot be restarted automatically ({svc.outage_reason}).",
                }
            prev_status = svc.status
            svc.status = "healthy"
            svc.error_rate_pct = 0.2
            svc.latency_ms = 30
            if approval:
                approval.executed = True
            return {
                "service_code": svc.service_code,
                "previous_status": prev_status,
                "new_status": svc.status,
                "_tool_message": f"Restarted simulated service {svc.service_code} ({prev_status} -> healthy).",
            }

    return execute_tool_with_audit(
        tool_name="restart_simulated_service",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        is_write_operation=True,
        db_url=db_url,
    )
