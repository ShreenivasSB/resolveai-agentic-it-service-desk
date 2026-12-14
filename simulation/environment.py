"""Synthetic environment state management and controlled failure simulation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from database.connection import db_session
from database.models import Account, Application, Device, Employee, Permission, Service
from database.seed import seed_database


@dataclass
class SimulationFaultConfig:
    """Reproducible fault-injection flags for testing & evaluation."""

    timeout_tools: set[str] = field(default_factory=set)
    fail_tools: set[str] = field(default_factory=set)
    missing_device_employees: set[str] = field(default_factory=set)
    conflicting_evidence_mode: bool = False


_ACTIVE_FAULT_CONFIG = SimulationFaultConfig()


def get_fault_config() -> SimulationFaultConfig:
    """Return active fault-injection configuration."""
    return _ACTIVE_FAULT_CONFIG


def set_fault_config(config: SimulationFaultConfig | None = None) -> None:
    """Configure or reset simulation fault flags."""
    global _ACTIVE_FAULT_CONFIG
    _ACTIVE_FAULT_CONFIG = config or SimulationFaultConfig()


def reset_simulated_environment(
    db_url: str | None = None,
    *,
    force_reset: bool = False,
) -> dict[str, int]:
    """Reset simulation fault flags and ensure deterministic seeded state."""
    set_fault_config(None)
    if force_reset:
        return seed_database(db_url=db_url, force_reset=True)

    counts = seed_database(db_url=db_url, force_reset=False)
    # Restore canonical entity states for evaluation/demo reproducibility without wiping incidents
    with db_session(db_url) as session:
        _restore_canonical_states(session)
    return counts


def _restore_canonical_states(session) -> None:
    dev1 = session.scalar(select(Device).where(Device.device_code == "DEV-001"))
    if dev1:
        dev1.vpn_profile_status = "stale"
        dev1.network_status = "connected"
        dev1.dns_server = "10.20.0.10"

    dev5 = session.scalar(select(Device).where(Device.device_code == "DEV-005"))
    if dev5:
        dev5.vpn_profile_status = "corrupted"
        dev5.network_status = "limited"
        dev5.dns_server = "8.8.8.8"

    dev9 = session.scalar(select(Device).where(Device.device_code == "DEV-009"))
    if dev9:
        dev9.network_status = "disconnected"

    dev11 = session.scalar(select(Device).where(Device.device_code == "DEV-011"))
    if dev11:
        dev11.vpn_profile_status = "stale"

    acc2 = session.scalar(select(Account).where(Account.account_code == "ACC-002"))
    if acc2:
        acc2.status = "locked"
        acc2.failed_login_attempts = 6
        acc2.locked_reason = "Exceeded 5 consecutive failed SSO login attempts"
        acc2.password_reset_pending = False

    acc5 = session.scalar(select(Account).where(Account.account_code == "ACC-005"))
    if acc5:
        acc5.status = "active"
        acc5.password_expired = True
        acc5.password_reset_pending = False

    acc7 = session.scalar(select(Account).where(Account.account_code == "ACC-007"))
    if acc7:
        acc7.status = "locked"
        acc7.failed_login_attempts = 5

    svc_vpn = session.scalar(select(Service).where(Service.service_code == "SVC-VPN-GW"))
    if svc_vpn:
        svc_vpn.status = "healthy"
        svc_vpn.affected_department = None
        svc_vpn.error_rate_pct = 0.2
        svc_vpn.latency_ms = 28
        svc_vpn.restart_supported = True

    acc6 = session.scalar(select(Account).where(Account.account_code == "ACC-006"))
    if acc6:
        acc6.status = "active"
        acc6.mfa_status = "enrolled"

    acc12 = session.scalar(select(Account).where(Account.account_code == "ACC-012"))
    if acc12:
        acc12.status = "disabled"

    svc_email = session.scalar(select(Service).where(Service.service_code == "SVC-EMAIL-EX"))
    if svc_email:
        svc_email.status = "outage"
        svc_email.affected_department = "Sales"
        svc_email.error_rate_pct = 98.4

    svc_crm = session.scalar(select(Service).where(Service.service_code == "SVC-CRM"))
    if svc_crm:
        svc_crm.status = "degraded"
        svc_crm.error_rate_pct = 18.5

    svc_erp = session.scalar(select(Service).where(Service.service_code == "SVC-ERP-CORE"))
    if svc_erp:
        svc_erp.status = "degraded"

    app_erp = session.scalar(select(Application).where(Application.app_code == "APP-ERP"))
    if app_erp:
        app_erp.status = "degraded"
        app_erp.cache_health = "corrupted"
        app_erp.remediation_mode = "unresolvable_cache_fail"

    app_hris = session.scalar(select(Application).where(Application.app_code == "APP-HRIS"))
    if app_hris:
        app_hris.status = "healthy"
        app_hris.cache_health = "corrupted"
        app_hris.remediation_mode = "normal"

    app_crm = session.scalar(select(Application).where(Application.app_code == "APP-CRM"))
    if app_crm:
        app_crm.status = "degraded"
        app_crm.cache_health = "corrupted"
        app_crm.remediation_mode = "normal"

    # Ensure EMP001 & EMP006 do not have APP-BI permission initially
    for emp_code in ("EMP001", "EMP006"):
        emp = session.scalar(select(Employee).where(Employee.employee_code == emp_code))
        app_bi = session.scalar(select(Application).where(Application.app_code == "APP-BI"))
        if emp and app_bi:
            perm = session.scalar(
                select(Permission).where(
                    Permission.employee_id == emp.id,
                    Permission.application_id == app_bi.id,
                )
            )
            if perm:
                session.delete(perm)


def apply_scenario_setup(
    setup: dict[str, Any] | None,
    db_url: str | None = None,
) -> None:
    """Apply deterministic scenario overrides to simulated environment before a run."""
    reset_simulated_environment(db_url=db_url, force_reset=False)
    if not setup:
        return

    faults = SimulationFaultConfig(
        timeout_tools=set(setup.get("timeout_tools", [])),
        fail_tools=set(setup.get("fail_tools", [])),
        missing_device_employees=set(setup.get("missing_device_employees", [])),
        conflicting_evidence_mode=bool(setup.get("conflicting_evidence_mode", False)),
    )
    set_fault_config(faults)

    with db_session(db_url) as session:
        for dev_code, patch in setup.get("devices", {}).items():
            dev = session.scalar(select(Device).where(Device.device_code == dev_code))
            if dev:
                for k, v in patch.items():
                    setattr(dev, k, v)

        for acc_code, patch in setup.get("accounts", {}).items():
            acc = session.scalar(select(Account).where(Account.account_code == acc_code))
            if acc:
                for k, v in patch.items():
                    setattr(acc, k, v)

        for svc_code, patch in setup.get("services", {}).items():
            svc = session.scalar(select(Service).where(Service.service_code == svc_code))
            if svc:
                for k, v in patch.items():
                    setattr(svc, k, v)

        for app_code, patch in setup.get("applications", {}).items():
            app = session.scalar(select(Application).where(Application.app_code == app_code))
            if app:
                for k, v in patch.items():
                    setattr(app, k, v)
