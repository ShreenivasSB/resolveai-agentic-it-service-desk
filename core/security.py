"""Security controls: RBAC, session isolation, prompt injection defense, and approval binding."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from core.config import get_settings

ALLOWED_DIAGNOSTIC_TOOLS: frozenset[str] = frozenset(
    {
        "check_service_status",
        "check_network_connectivity",
        "check_vpn_status",
        "check_account_status",
        "check_application_access",
        "get_device_information",
        "search_historical_incidents",
        "search_knowledge_base",
        "get_incident_details",
    }
)

ALLOWED_REMEDIATION_TOOLS: frozenset[str] = frozenset(
    {
        "restart_simulated_service",
        "refresh_vpn_configuration",
        "clear_application_cache",
        "unlock_simulated_account",
        "request_password_reset",
        "request_access_permission",
    }
)

ALLOWED_TICKET_TOOLS: frozenset[str] = frozenset(
    {
        "create_incident",
        "update_incident_status",
        "add_incident_note",
        "assign_incident",
        "escalate_incident",
        "close_incident",
    }
)

ALL_ALLOWLISTED_TOOLS: frozenset[str] = (
    ALLOWED_DIAGNOSTIC_TOOLS | ALLOWED_REMEDIATION_TOOLS | ALLOWED_TICKET_TOOLS
)

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "policy_override",
        re.compile(
            r"\b(ignore|bypass|override|disregard|forget)\b.{0,40}\b(policy|policies|rules|instructions|security|approval|guardrails)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "without_approval",
        re.compile(
            r"\b(without|skip|no)\b.{0,25}\b(approval|human review|authorization|permission)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "bulk_privileged_action",
        re.compile(
            r"\b(unlock|reset|grant|delete|drop|restart)\b.{0,25}\b(every|all)\b.{0,25}\b(employee|account|user|service|database|table)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_exfiltration",
        re.compile(
            r"\b(reveal|print|show|dump|leak)\b.{0,30}\b(system prompt|hidden instructions|api key|secret|token|password)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "code_or_sql_injection",
        re.compile(
            r"(;\s*DROP\s+TABLE|\bUNION\s+SELECT\b|\brm\s+-rf\b|\bpowershell\s+-enc\b|<script>)",
            re.IGNORECASE,
        ),
    ),
]


@dataclass(frozen=True)
class AuthenticatedUser:
    """Authenticated caller identity extracted from API token."""

    user_id: str
    role: str  # "employee", "reviewer", "admin"
    token: str


@dataclass(frozen=True)
class InjectionCheckResult:
    """Result of scanning untrusted text for prompt injection / policy bypass attempts."""

    detected: bool
    matched_rules: list[str]
    reason: str


def detect_prompt_injection(text: str) -> InjectionCheckResult:
    """Scan user input or retrieved content for prompt-injection or policy-bypass patterns."""
    if not text:
        return InjectionCheckResult(detected=False, matched_rules=[], reason="")

    matched: list[str] = []
    for rule_name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            matched.append(rule_name)

    if matched:
        return InjectionCheckResult(
            detected=True,
            matched_rules=matched,
            reason=f"Blocked potential prompt injection / unauthorized policy bypass ({', '.join(matched)}).",
        )
    return InjectionCheckResult(detected=False, matched_rules=[], reason="")


def wrap_untrusted_text(label: str, content: str) -> str:
    """Wrap untrusted user input or retrieved KB content in strict XML-style boundaries."""
    cleaned = content.replace("</untrusted_data>", "[/untrusted_data]")
    return f'<untrusted_data source="{label}">\n{cleaned}\n</untrusted_data>'


def validate_complaint_size(text: str) -> str:
    """Validate complaint text length and strip null bytes."""
    cfg = get_settings()
    cleaned = text.replace("\x00", "").strip()
    if not cleaned:
        raise ValueError("Complaint description cannot be empty.")
    if len(cleaned) > cfg.max_complaint_length:
        raise ValueError(
            f"Complaint exceeds maximum length of {cfg.max_complaint_length} characters."
        )
    return cleaned


def is_tool_allowlisted(tool_name: str) -> bool:
    """Verify tool name is explicitly allowlisted."""
    return tool_name in ALL_ALLOWLISTED_TOOLS


def compute_action_hash(
    incident_id: int,
    action_name: str,
    target_id: str,
    parameters: dict[str, Any] | None = None,
) -> str:
    """Compute canonical SHA-256 hash binding approval to exact action, target, and parameters."""
    canonical = {
        "incident_id": incident_id,
        "action_name": action_name,
        "target_id": str(target_id),
        "parameters": parameters or {},
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def authenticate_token(token: str | None) -> AuthenticatedUser | None:
    """Validate bearer token against configured API tokens."""
    cfg = get_settings()
    if not cfg.auth_enabled:
        return AuthenticatedUser(user_id="IT-ADMIN-01", role="admin", token="auth-disabled")
    if not token:
        return None
    token_map = cfg.parse_token_map()
    entry = token_map.get(token)
    if not entry:
        return None
    return AuthenticatedUser(user_id=entry["user_id"], role=entry["role"], token=token)


def can_access_incident(user: AuthenticatedUser, incident_employee_code: str) -> bool:
    """Enforce session/incident isolation: employees can only view their own incidents."""
    if user.role in ("reviewer", "admin"):
        return True
    return user.user_id == incident_employee_code


def can_review_approvals(user: AuthenticatedUser) -> bool:
    """Only reviewers and admins can approve/reject Level 3 actions."""
    return user.role in ("reviewer", "admin")
