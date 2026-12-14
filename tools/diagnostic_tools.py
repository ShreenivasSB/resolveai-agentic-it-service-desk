"""Level 1 read-only diagnostic tools inspecting persistent simulated enterprise state."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import select

from database.connection import db_session
from database.models import Account, Application, Device, Employee, Incident, Permission, Service
from simulation.environment import get_fault_config
from tools.base import ToolResult, execute_tool_with_audit


class ServiceStatusInput(BaseModel):
    service_code: str = Field(..., min_length=2, max_length=40)


class EmployeeLookupInput(BaseModel):
    employee_code: str = Field(..., min_length=2, max_length=32)


class AppAccessInput(BaseModel):
    employee_code: str = Field(..., min_length=2, max_length=32)
    app_code: str = Field(..., min_length=2, max_length=40)


class HistoricalSearchInput(BaseModel):
    query: str = Field(..., min_length=1, max_length=400)
    category: Optional[str] = None
    limit: int = Field(default=5, ge=1, le=20)


class IncidentDetailsInput(BaseModel):
    incident_id: int = Field(..., ge=1)


def check_service_status(
    service_code: str,
    *,
    incident_id: int | None = None,
    workflow_id: str = "direct",
    node_name: str = "diagnostics",
    db_url: str | None = None,
) -> ToolResult:
    """Inspect health, latency, error rate, and outage status of a simulated service."""
    inp = ServiceStatusInput(service_code=service_code.strip().upper())

    def _run():
        with db_session(db_url) as session:
            svc = session.scalar(select(Service).where(Service.service_code == inp.service_code))
            if not svc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "SERVICE_NOT_FOUND",
                    "_tool_message": f"Simulated service '{inp.service_code}' not found.",
                }
            return {
                "service_code": svc.service_code,
                "name": svc.name,
                "category": svc.category,
                "status": svc.status,
                "affected_department": svc.affected_department,
                "latency_ms": svc.latency_ms,
                "error_rate_pct": svc.error_rate_pct,
                "restart_supported": svc.restart_supported,
                "outage_reason": svc.outage_reason,
                "is_synthetic": svc.is_synthetic,
                "_tool_message": f"Service {svc.service_code} is {svc.status}.",
            }

    return execute_tool_with_audit(
        tool_name="check_service_status",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        db_url=db_url,
    )


def check_network_connectivity(
    employee_code: str,
    *,
    incident_id: int | None = None,
    workflow_id: str = "direct",
    node_name: str = "diagnostics",
    db_url: str | None = None,
) -> ToolResult:
    """Inspect employee endpoint network status, DNS resolver, and core network health."""
    inp = EmployeeLookupInput(employee_code=employee_code.strip().upper())

    def _run():
        if inp.employee_code in get_fault_config().missing_device_employees:
            return {
                "_tool_status": "failed",
                "_tool_error": "MISSING_DEVICE",
                "_tool_message": f"No active corporate device registered for {inp.employee_code}.",
            }
        with db_session(db_url) as session:
            emp = session.scalar(select(Employee).where(Employee.employee_code == inp.employee_code))
            if not emp:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "EMPLOYEE_NOT_FOUND",
                    "_tool_message": f"Employee {inp.employee_code} not found.",
                }
            dev = session.scalar(select(Device).where(Device.employee_id == emp.id))
            dns_svc = session.scalar(select(Service).where(Service.service_code == "SVC-CORE-DNS"))
            net_svc = session.scalar(select(Service).where(Service.service_code == "SVC-CORP-NET"))
            if not dev:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "MISSING_DEVICE",
                    "_tool_message": f"No managed device found for {inp.employee_code}.",
                }
            dns_ok = dev.dns_server.startswith("10.20.")
            return {
                "employee_code": emp.employee_code,
                "device_code": dev.device_code,
                "hostname": dev.hostname,
                "network_status": dev.network_status,
                "dns_server": dev.dns_server,
                "corporate_dns_valid": dns_ok,
                "core_dns_service": dns_svc.status if dns_svc else "unknown",
                "core_network_service": net_svc.status if net_svc else "unknown",
                "_tool_message": f"Network status for {dev.device_code} is {dev.network_status} (DNS {dev.dns_server}).",
            }

    return execute_tool_with_audit(
        tool_name="check_network_connectivity",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        db_url=db_url,
    )


def check_vpn_status(
    employee_code: str,
    *,
    incident_id: int | None = None,
    workflow_id: str = "direct",
    node_name: str = "diagnostics",
    db_url: str | None = None,
) -> ToolResult:
    """Inspect endpoint VPN profile state, client version, and gateway reachability."""
    inp = EmployeeLookupInput(employee_code=employee_code.strip().upper())

    def _run():
        if inp.employee_code in get_fault_config().missing_device_employees:
            return {
                "_tool_status": "failed",
                "_tool_error": "MISSING_DEVICE",
                "_tool_message": f"No registered device found for {inp.employee_code}.",
            }
        with db_session(db_url) as session:
            emp = session.scalar(select(Employee).where(Employee.employee_code == inp.employee_code))
            if not emp:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "EMPLOYEE_NOT_FOUND",
                    "_tool_message": f"Employee {inp.employee_code} not found.",
                }
            dev = session.scalar(select(Device).where(Device.employee_id == emp.id))
            gw = session.scalar(select(Service).where(Service.service_code == "SVC-VPN-GW"))
            if not dev:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "MISSING_DEVICE",
                    "_tool_message": f"No device registered for {inp.employee_code}.",
                }
            vpn_profile = dev.vpn_profile_status
            if get_fault_config().conflicting_evidence_mode:
                # Simulate conflicting telemetry where gateway is healthy but client reports unknown mismatch
                vpn_profile = "conflicting_telemetry"
            return {
                "employee_code": emp.employee_code,
                "device_code": dev.device_code,
                "vpn_profile_status": vpn_profile,
                "vpn_client_version": dev.vpn_client_version,
                "gateway_status": gw.status if gw else "unknown",
                "gateway_latency_ms": gw.latency_ms if gw else None,
                "compliance_status": dev.compliance_status,
                "_tool_message": f"VPN profile on {dev.device_code} is {vpn_profile}; gateway is {gw.status if gw else 'unknown'}.",
            }

    return execute_tool_with_audit(
        tool_name="check_vpn_status",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        db_url=db_url,
    )


def check_account_status(
    employee_code: str,
    *,
    incident_id: int | None = None,
    workflow_id: str = "direct",
    node_name: str = "diagnostics",
    db_url: str | None = None,
) -> ToolResult:
    """Inspect simulated identity account lock status, failed logins, MFA, and password expiry."""
    inp = EmployeeLookupInput(employee_code=employee_code.strip().upper())

    def _run():
        with db_session(db_url) as session:
            emp = session.scalar(select(Employee).where(Employee.employee_code == inp.employee_code))
            if not emp:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "EMPLOYEE_NOT_FOUND",
                    "_tool_message": f"Employee {inp.employee_code} not found.",
                }
            acc = session.scalar(select(Account).where(Account.employee_id == emp.id))
            if not acc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "ACCOUNT_NOT_FOUND",
                    "_tool_message": f"No account found for {inp.employee_code}.",
                }
            return {
                "employee_code": emp.employee_code,
                "account_code": acc.account_code,
                "username": acc.username,
                "status": acc.status,
                "failed_login_attempts": acc.failed_login_attempts,
                "mfa_status": acc.mfa_status,
                "password_expired": acc.password_expired,
                "password_reset_pending": acc.password_reset_pending,
                "locked_reason": acc.locked_reason,
                "_tool_message": f"Account {acc.account_code} ({acc.username}) status is {acc.status}.",
            }

    return execute_tool_with_audit(
        tool_name="check_account_status",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        db_url=db_url,
    )


def check_application_access(
    employee_code: str,
    app_code: str,
    *,
    incident_id: int | None = None,
    workflow_id: str = "direct",
    node_name: str = "diagnostics",
    db_url: str | None = None,
) -> ToolResult:
    """Inspect employee entitlement and application health/cache state."""
    inp = AppAccessInput(
        employee_code=employee_code.strip().upper(),
        app_code=app_code.strip().upper(),
    )

    def _run():
        with db_session(db_url) as session:
            emp = session.scalar(select(Employee).where(Employee.employee_code == inp.employee_code))
            app = session.scalar(select(Application).where(Application.app_code == inp.app_code))
            if not emp or not app:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "ENTITY_NOT_FOUND",
                    "_tool_message": f"Employee {inp.employee_code} or application {inp.app_code} not found.",
                }
            perm = session.scalar(
                select(Permission).where(
                    Permission.employee_id == emp.id,
                    Permission.application_id == app.id,
                )
            )
            svc = session.get(Service, app.service_id) if app.service_id else None
            return {
                "employee_code": emp.employee_code,
                "app_code": app.app_code,
                "app_name": app.name,
                "app_status": app.status,
                "cache_health": app.cache_health,
                "backing_service_code": svc.service_code if svc else None,
                "backing_service_status": svc.status if svc else "unknown",
                "permission_status": perm.status if perm else "missing",
                "access_level": perm.access_level if perm else "none",
                "_tool_message": (
                    f"{app.app_code} is {app.status} (cache={app.cache_health}); "
                    f"permission for {emp.employee_code} is {perm.status if perm else 'missing'}."
                ),
            }

    return execute_tool_with_audit(
        tool_name="check_application_access",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        db_url=db_url,
    )


def get_device_information(
    employee_code: str,
    *,
    incident_id: int | None = None,
    workflow_id: str = "direct",
    node_name: str = "diagnostics",
    db_url: str | None = None,
) -> ToolResult:
    """Retrieve simulated endpoint hardware, OS, compliance, CPU, and memory telemetry."""
    inp = EmployeeLookupInput(employee_code=employee_code.strip().upper())

    def _run():
        if inp.employee_code in get_fault_config().missing_device_employees:
            return {
                "_tool_status": "failed",
                "_tool_error": "MISSING_DEVICE",
                "_tool_message": f"Device record missing for {inp.employee_code}.",
            }
        with db_session(db_url) as session:
            emp = session.scalar(select(Employee).where(Employee.employee_code == inp.employee_code))
            if not emp:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "EMPLOYEE_NOT_FOUND",
                    "_tool_message": f"Employee {inp.employee_code} not found.",
                }
            dev = session.scalar(select(Device).where(Device.employee_id == emp.id))
            if not dev:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "MISSING_DEVICE",
                    "_tool_message": f"No device assigned to {inp.employee_code}.",
                }
            return {
                "employee_code": emp.employee_code,
                "department": emp.department,
                "device_code": dev.device_code,
                "hostname": dev.hostname,
                "os_name": dev.os_name,
                "os_version": dev.os_version,
                "compliance_status": dev.compliance_status,
                "cpu_load_pct": dev.cpu_load_pct,
                "memory_used_pct": dev.memory_used_pct,
                "network_status": dev.network_status,
                "vpn_profile_status": dev.vpn_profile_status,
                "_tool_message": f"Device {dev.device_code} ({dev.os_name}) compliance={dev.compliance_status}, CPU={dev.cpu_load_pct}%.",
            }

    return execute_tool_with_audit(
        tool_name="get_device_information",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        db_url=db_url,
    )


def search_historical_incidents(
    query: str,
    category: str | None = None,
    limit: int = 5,
    *,
    incident_id: int | None = None,
    workflow_id: str = "direct",
    node_name: str = "diagnostics",
    db_url: str | None = None,
) -> ToolResult:
    """Search synthetic historical tickets by category and keyword overlap."""
    inp = HistoricalSearchInput(query=query, category=category, limit=limit)

    def _run():
        tokens = [t.lower() for t in inp.query.split() if len(t) > 2]
        with db_session(db_url) as session:
            stmt = select(Incident).where(Incident.is_historical.is_(True))
            if inp.category and inp.category not in ("unclassified", "general"):
                stmt = stmt.where(Incident.category == inp.category.lower())
            rows = list(session.scalars(stmt).all())

        scored: list[tuple[int, Incident]] = []
        for row in rows:
            blob = f"{row.title} {row.description} {row.root_cause or ''} {row.resolution_summary or ''}".lower()
            score = sum(1 for tok in tokens if tok in blob)
            scored.append((score, row))
        scored.sort(key=lambda item: item[0], reverse=True)
        top = [
            {
                "incident_number": inc.incident_number,
                "category": inc.category,
                "priority": inc.priority,
                "status": inc.status,
                "title": inc.title,
                "root_cause": inc.root_cause,
                "resolution_summary": inc.resolution_summary or inc.escalation_reason,
                "match_score": sc,
            }
            for sc, inc in scored[: inp.limit]
        ]
        return {
            "count": len(top),
            "matches": top,
            "_tool_message": f"Found {len(top)} historical incident matches.",
        }

    return execute_tool_with_audit(
        tool_name="search_historical_incidents",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        db_url=db_url,
    )


def get_incident_details(
    target_incident_id: int,
    *,
    incident_id: int | None = None,
    workflow_id: str = "direct",
    node_name: str = "diagnostics",
    db_url: str | None = None,
) -> ToolResult:
    """Read structured ticket metadata and status for an existing incident."""
    inp = IncidentDetailsInput(incident_id=target_incident_id)

    def _run():
        with db_session(db_url) as session:
            inc = session.get(Incident, inp.incident_id)
            if not inc:
                return {
                    "_tool_status": "failed",
                    "_tool_error": "INCIDENT_NOT_FOUND",
                    "_tool_message": f"Incident id {inp.incident_id} not found.",
                }
            emp = session.get(Employee, inc.employee_id)
            return {
                "incident_id": inc.id,
                "incident_number": inc.incident_number,
                "employee_code": emp.employee_code if emp else None,
                "title": inc.title,
                "category": inc.category,
                "priority": inc.priority,
                "status": inc.status,
                "root_cause": inc.root_cause,
                "resolution_summary": inc.resolution_summary,
                "_tool_message": f"Loaded incident {inc.incident_number} ({inc.status}).",
            }

    return execute_tool_with_audit(
        tool_name="get_incident_details",
        input_model=inp,
        handler=_run,
        incident_id=incident_id or target_incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        db_url=db_url,
    )
