"""Idempotent synthetic database seeding script for ResolveAI."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.connection import db_session, init_db
from database.models import (
    Account,
    Application,
    Base,
    Device,
    Employee,
    Incident,
    IncidentNote,
    IncidentStatus,
    Permission,
    Service,
)


def _ts_days_ago(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


SYNTHETIC_EMPLOYEES = [
    ("EMP001", "Aarav Sharma", "aarav.sharma@resolveai.sim", "Engineering", "Senior Backend Engineer", "EMP010", "Bengaluru-HQ", False),
    ("EMP002", "Priya Nair", "priya.nair@resolveai.sim", "Finance", "Financial Analyst", "EMP011", "Mumbai-Hub", False),
    ("EMP003", "Rohan Verma", "rohan.verma@resolveai.sim", "Sales", "Regional Sales Lead", "EMP012", "Delhi-Office", False),
    ("EMP004", "Meera Iyer", "meera.iyer@resolveai.sim", "Operations", "Supply Chain Coordinator", "EMP010", "Bengaluru-HQ", False),
    ("EMP005", "Kabir Patel", "kabir.patel@resolveai.sim", "Engineering", "DevOps Engineer", "EMP010", "Remote-IN", False),
    ("EMP006", "Ananya Reddy", "ananya.reddy@resolveai.sim", "HR", "HR Business Partner", "EMP011", "Hyderabad-Hub", False),
    ("EMP007", "Vikram Joshi", "vikram.joshi@resolveai.sim", "Finance", "Payroll Specialist", "EMP011", "Mumbai-Hub", False),
    ("EMP008", "Sneha Kulkarni", "sneha.kulkarni@resolveai.sim", "Security", "Security Analyst", "EMP012", "Pune-Hub", False),
    ("EMP009", "Arjun Menon", "arjun.menon@resolveai.sim", "Sales", "Account Executive", "EMP012", "Remote-IN", False),
    ("EMP010", "Divya Krishnan", "divya.krishnan@resolveai.sim", "Engineering", "VP Engineering", None, "Bengaluru-HQ", True),
    ("EMP011", "Siddharth Rao", "siddharth.rao@resolveai.sim", "Finance", "Finance Director", None, "Mumbai-Hub", True),
    ("EMP012", "Neha Gupta", "neha.gupta@resolveai.sim", "Sales", "VP Sales", None, "Delhi-Office", True),
]

SYNTHETIC_SERVICES = [
    ("SVC-VPN-GW", "Enterprise VPN Gateway", "vpn", "healthy", None, 28, 0.2, True, None),
    ("SVC-EMAIL-EX", "Corporate Exchange Email", "email", "outage", "Sales", 1850, 98.4, False, "Simulated storage quorum failure impacting Sales mailbox shard"),
    ("SVC-SSO-AUTH", "Enterprise SSO Identity Provider", "access", "healthy", None, 32, 0.1, True, None),
    ("SVC-CORE-DNS", "Corporate Internal DNS", "network", "healthy", None, 14, 0.0, True, None),
    ("SVC-CORP-NET", "Corporate Backbone Network", "network", "healthy", None, 19, 0.1, True, None),
    ("SVC-ERP-CORE", "Enterprise ERP Core Backend", "application", "degraded", "Operations", 940, 42.0, True, "Simulated worker pool saturation requiring engineering intervention"),
    ("SVC-BI-PORTAL", "Analytics BI Platform", "application", "healthy", None, 44, 0.3, True, None),
    ("SVC-HRIS", "HR Self-Service Portal", "application", "healthy", None, 35, 0.1, True, None),
    ("SVC-FILE-SHARE", "Corporate Cloud Drive", "application", "healthy", None, 29, 0.2, True, None),
    ("SVC-CRM", "Enterprise CRM Cloud", "application", "degraded", None, 410, 18.5, True, "Simulated API connector cache stall (restartable)"),
]

# (device_code, employee_code, hostname, os_name, os_version, compliance, vpn_profile, vpn_ver, net_status, dns_server, cpu, mem)
SYNTHETIC_DEVICES = [
    ("DEV-001", "EMP001", "BLR-LPT-001", "Windows 11", "23H2", "compliant", "stale", "5.1.4", "connected", "10.20.0.10", 24.5, 51.0),
    ("DEV-002", "EMP002", "MUM-LPT-002", "Windows 11", "23H2", "compliant", "healthy", "5.1.4", "connected", "10.20.0.10", 19.0, 44.0),
    ("DEV-003", "EMP003", "DEL-LPT-003", "Windows 11", "24H2", "compliant", "healthy", "5.1.4", "connected", "10.20.0.10", 31.0, 56.0),
    ("DEV-004", "EMP004", "BLR-LPT-004", "Windows 11", "23H2", "compliant", "healthy", "5.1.4", "connected", "10.20.0.10", 42.0, 63.0),
    ("DEV-005", "EMP005", "REM-LPT-005", "Ubuntu Linux", "24.04", "compliant", "corrupted", "5.1.2", "limited", "8.8.8.8", 28.0, 49.0),
    ("DEV-006", "EMP006", "HYD-LPT-006", "macOS", "15.1", "compliant", "healthy", "5.1.4", "connected", "10.20.0.10", 15.0, 38.0),
    ("DEV-007", "EMP007", "MUM-LPT-007", "Windows 11", "23H2", "non_compliant", "expired", "4.8.1", "connected", "10.20.0.10", 88.0, 92.0),
    ("DEV-008", "EMP008", "PUN-LPT-008", "Windows 11", "24H2", "compliant", "healthy", "5.1.4", "connected", "10.20.0.10", 22.0, 45.0),
    ("DEV-009", "EMP009", "REM-LPT-009", "Windows 11", "23H2", "compliant", "healthy", "5.1.4", "disconnected", "192.168.1.1", 18.0, 41.0),
    ("DEV-010", "EMP010", "BLR-LPT-010", "macOS", "15.2", "compliant", "healthy", "5.1.4", "connected", "10.20.0.10", 20.0, 47.0),
    ("DEV-011", "EMP011", "MUM-LPT-011", "Windows 11", "24H2", "compliant", "stale", "5.1.4", "connected", "10.20.0.10", 94.5, 93.2),
    ("DEV-012", "EMP012", "DEL-LPT-012", "macOS", "15.1", "compliant", "healthy", "5.1.4", "connected", "10.20.0.10", 25.0, 50.0),
]

# (account_code, emp_code, username, status, failed_attempts, mfa_status, pwd_expired, locked_reason)
SYNTHETIC_ACCOUNTS = [
    ("ACC-001", "EMP001", "aarav.sharma", "active", 0, "enrolled", False, None),
    ("ACC-002", "EMP002", "priya.nair", "locked", 6, "enrolled", False, "Exceeded 5 consecutive failed SSO login attempts"),
    ("ACC-003", "EMP003", "rohan.verma", "active", 0, "enrolled", False, None),
    ("ACC-004", "EMP004", "meera.iyer", "active", 1, "enrolled", False, None),
    ("ACC-005", "EMP005", "kabir.patel", "active", 0, "enrolled", True, None),
    ("ACC-006", "EMP006", "ananya.reddy", "active", 0, "reset_required", False, None),
    ("ACC-007", "EMP007", "vikram.joshi", "locked", 5, "enrolled", False, "Brute-force lockout on Payroll SSO"),
    ("ACC-008", "EMP008", "sneha.kulkarni", "active", 0, "enrolled", False, None),
    ("ACC-009", "EMP009", "arjun.menon", "active", 0, "enrolled", False, None),
    ("ACC-010", "EMP010", "divya.krishnan", "active", 0, "enrolled", False, None),
    ("ACC-011", "EMP011", "siddharth.rao", "active", 0, "enrolled", False, None),
    ("ACC-012", "EMP012", "neha.gupta", "disabled", 0, "enrolled", False, "Administrative security hold"),
]

# (app_code, name, category, service_code, status, cache_health, remediation_mode, requires_admin_approval)
SYNTHETIC_APPLICATIONS = [
    ("APP-OUTLOOK", "Corporate Outlook Web & Desktop", "email", "SVC-EMAIL-EX", "outage", "clean", "normal", False),
    ("APP-ERP", "Enterprise ERP Portal", "application", "SVC-ERP-CORE", "degraded", "corrupted", "unresolvable_cache_fail", True),
    ("APP-BI", "Analytics BI Dashboard", "application", "SVC-BI-PORTAL", "healthy", "clean", "normal", True),
    ("APP-HRIS", "WorkLife HRIS Portal", "application", "SVC-HRIS", "healthy", "corrupted", "normal", False),
    ("APP-CRM", "Enterprise CRM Cloud", "application", "SVC-CRM", "degraded", "corrupted", "normal", True),
    ("APP-JIRA", "Engineering Issue Tracker", "application", "SVC-SSO-AUTH", "healthy", "clean", "normal", True),
    ("APP-DRIVE", "Corporate Cloud Drive", "application", "SVC-FILE-SHARE", "healthy", "clean", "normal", False),
]

# Historical incidents (50 synthetic tickets across all 10 categories)
_HIST_TEMPLATES = [
    ("vpn", "VPN tunnel disconnects every 10 minutes", "individual", "medium", "P3", "Stale VPN split-tunnel certificate", "Refreshed simulated VPN profile and verified connectivity", "Closed"),
    ("account", "Account locked after password change on mobile", "individual", "high", "P3", "Cached credentials triggered 5 failed attempts", "Human-approved account unlock completed and verified", "Closed"),
    ("password", "Corporate SSO password expired while traveling", "individual", "medium", "P3", "90-day password expiration policy", "Human-approved password reset issued", "Resolved"),
    ("email", "Outlook fails to sync inbox for Sales team", "department", "critical", "P1", "Exchange shard quorum degradation", "Escalated to Messaging SRE team", "Escalated"),
    ("access", "Missing Analytics BI Dashboard viewer role", "individual", "medium", "P3", "Department transfer removed BI entitlement", "Approved standard BI viewer permission grant", "Closed"),
    ("network", "Internal wiki hostname failing DNS lookup", "individual", "medium", "P3", "Endpoint DNS pointing to public resolver", "Refreshed VPN split-DNS configuration", "Resolved"),
    ("software", "Request to install licensed IDE plugin", "individual", "low", "P4", "Requires Software Asset Management license allocation", "Escalated to SAM team per policy", "Escalated"),
    ("outage", "Corporate SSO login timeouts across Engineering", "department", "critical", "P1", "SSO token signing node memory exhaustion", "Escalated to Major Incident Management", "Escalated"),
    ("performance", "Workstation CPU pinned at 96% during builds", "individual", "medium", "P3", "Background indexer and corrupted app cache", "Cleared application cache and provided reboot guidance", "Resolved"),
    ("application", "HRIS portal throws stale session token error", "individual", "medium", "P3", "Corrupted local application cache", "Cleared simulated application cache and verified", "Closed"),
]


def seed_database(db_url: str | None = None, *, force_reset: bool = False) -> dict[str, int]:
    """Populate database with deterministic synthetic enterprise data.

    Idempotent by default; existing rows are preserved unless force_reset=True.
    """
    engine = init_db(db_url)
    if force_reset:
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)

    counts = {
        "employees": 0,
        "services": 0,
        "devices": 0,
        "accounts": 0,
        "applications": 0,
        "permissions": 0,
        "historical_incidents": 0,
    }

    with db_session(db_url) as session:
        emp_map = _seed_employees(session, counts)
        svc_map = _seed_services(session, counts)
        _seed_devices(session, emp_map, counts)
        _seed_accounts(session, emp_map, counts)
        app_map = _seed_applications(session, svc_map, counts)
        _seed_permissions(session, emp_map, app_map, counts)
        _seed_historical_incidents(session, emp_map, counts)

    return counts


def _seed_employees(session: Session, counts: dict[str, int]) -> dict[str, Employee]:
    emp_map: dict[str, Employee] = {}
    for code, name, email, dept, role, mgr, loc, vip in SYNTHETIC_EMPLOYEES:
        existing = session.scalar(select(Employee).where(Employee.employee_code == code))
        if existing is None:
            existing = Employee(
                employee_code=code,
                full_name=name,
                email=email,
                department=dept,
                role_title=role,
                manager_code=mgr,
                location=loc,
                is_vip=vip,
                is_synthetic=True,
            )
            session.add(existing)
            session.flush()
            counts["employees"] += 1
        emp_map[code] = existing
    return emp_map


def _seed_services(session: Session, counts: dict[str, int]) -> dict[str, Service]:
    svc_map: dict[str, Service] = {}
    for code, name, cat, status, aff_dept, lat, err, restart_ok, reason in SYNTHETIC_SERVICES:
        existing = session.scalar(select(Service).where(Service.service_code == code))
        if existing is None:
            existing = Service(
                service_code=code,
                name=name,
                category=cat,
                status=status,
                affected_department=aff_dept,
                latency_ms=lat,
                error_rate_pct=err,
                restart_supported=restart_ok,
                outage_reason=reason,
                is_synthetic=True,
            )
            session.add(existing)
            session.flush()
            counts["services"] += 1
        svc_map[code] = existing
    return svc_map


def _seed_devices(
    session: Session, emp_map: dict[str, Employee], counts: dict[str, int]
) -> None:
    for d_code, e_code, host, os_n, os_v, comp, vpn_p, vpn_v, net_s, dns, cpu, mem in SYNTHETIC_DEVICES:
        existing = session.scalar(select(Device).where(Device.device_code == d_code))
        if existing is None:
            session.add(
                Device(
                    device_code=d_code,
                    employee_id=emp_map[e_code].id,
                    hostname=host,
                    os_name=os_n,
                    os_version=os_v,
                    compliance_status=comp,
                    vpn_profile_status=vpn_p,
                    vpn_client_version=vpn_v,
                    network_status=net_s,
                    dns_server=dns,
                    cpu_load_pct=cpu,
                    memory_used_pct=mem,
                    is_synthetic=True,
                )
            )
            counts["devices"] += 1


def _seed_accounts(
    session: Session, emp_map: dict[str, Employee], counts: dict[str, int]
) -> None:
    for a_code, e_code, uname, status, fails, mfa, pwd_exp, reason in SYNTHETIC_ACCOUNTS:
        existing = session.scalar(select(Account).where(Account.account_code == a_code))
        if existing is None:
            session.add(
                Account(
                    account_code=a_code,
                    employee_id=emp_map[e_code].id,
                    username=uname,
                    status=status,
                    failed_login_attempts=fails,
                    mfa_status=mfa,
                    password_expired=pwd_exp,
                    locked_reason=reason,
                    is_synthetic=True,
                )
            )
            counts["accounts"] += 1


def _seed_applications(
    session: Session, svc_map: dict[str, Service], counts: dict[str, int]
) -> dict[str, Application]:
    app_map: dict[str, Application] = {}
    for code, name, cat, svc_code, status, cache, rem_mode, req_adm in SYNTHETIC_APPLICATIONS:
        existing = session.scalar(select(Application).where(Application.app_code == code))
        if existing is None:
            existing = Application(
                app_code=code,
                name=name,
                category=cat,
                service_id=svc_map[svc_code].id if svc_code in svc_map else None,
                status=status,
                cache_health=cache,
                remediation_mode=rem_mode,
                requires_admin_approval=req_adm,
                is_synthetic=True,
            )
            session.add(existing)
            session.flush()
            counts["applications"] += 1
        app_map[code] = existing
    return app_map


def _seed_permissions(
    session: Session,
    emp_map: dict[str, Employee],
    app_map: dict[str, Application],
    counts: dict[str, int],
) -> None:
    # Deterministic permission matrix: deliberately omit APP-BI for EMP001 & EMP006 (access request scenarios)
    for e_code, emp in emp_map.items():
        for app_code, app in app_map.items():
            if e_code in ("EMP001", "EMP006") and app_code == "APP-BI":
                continue
            if e_code == "EMP002" and app_code == "APP-JIRA":
                # Revoked permission scenario
                perm_status = "revoked"
            else:
                perm_status = "active"
            existing = session.scalar(
                select(Permission).where(
                    Permission.employee_id == emp.id,
                    Permission.application_id == app.id,
                )
            )
            if existing is None:
                session.add(
                    Permission(
                        employee_id=emp.id,
                        application_id=app.id,
                        access_level="standard",
                        status=perm_status,
                        granted_by="IT-IAM-SEED",
                        is_synthetic=True,
                    )
                )
                counts["permissions"] += 1


def _seed_historical_incidents(
    session: Session, emp_map: dict[str, Employee], counts: dict[str, int]
) -> None:
    emp_codes = list(emp_map.keys())
    for idx in range(1, 51):
        inc_num = f"INC-HIST-{idx:03d}"
        existing = session.scalar(select(Incident).where(Incident.incident_number == inc_num))
        if existing is not None:
            continue
        tmpl = _HIST_TEMPLATES[(idx - 1) % len(_HIST_TEMPLATES)]
        cat, title, impact, urgency, prio, root_cause, res_summary, status = tmpl
        e_code = emp_codes[(idx - 1) % len(emp_codes)]
        created_at = _ts_days_ago(60 - idx)
        resolved_at = created_at + timedelta(hours=2) if status in ("Resolved", "Closed") else None

        inc = Incident(
            incident_number=inc_num,
            session_id=f"hist-session-{idx:03d}",
            employee_id=emp_map[e_code].id,
            title=f"[Historical #{idx:02d}] {title}",
            description=f"Synthetic historical incident {inc_num}: {title} reported by {e_code}.",
            category=cat,
            impact=impact,
            urgency=urgency,
            priority=prio,
            status=status,
            assigned_to="ResolveAI-Historical",
            root_cause=root_cause,
            resolution_summary=res_summary if status != IncidentStatus.ESCALATED.value else None,
            escalation_reason=res_summary if status == IncidentStatus.ESCALATED.value else None,
            is_historical=True,
            scenario_tag="historical_seed",
            is_synthetic=True,
            created_at=created_at,
            updated_at=resolved_at or created_at,
            resolved_at=resolved_at,
        )
        session.add(inc)
        session.flush()
        session.add(
            IncidentNote(
                incident_id=inc.id,
                author_id="IT-HIST-SEED",
                author_type="system",
                note_type="resolution",
                content=f"Root cause: {root_cause}. Outcome: {res_summary}.",
                created_at=resolved_at or created_at,
            )
        )
        counts["historical_incidents"] += 1


def main() -> None:
    """CLI entrypoint for initializing and seeding the ResolveAI synthetic database."""
    parser = argparse.ArgumentParser(description="Initialize and seed ResolveAI SQLite DB.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop and recreate all tables before seeding (destructive).",
    )
    args = parser.parse_args()
    counts = seed_database(force_reset=args.reset)
    print(f"Database seeded successfully (reset={args.reset}): {counts}")


if __name__ == "__main__":
    main()
