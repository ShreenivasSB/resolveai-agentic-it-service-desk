"""Deterministic business rules: priority matrix, risk classification, and permission checks."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from core.security import (
    ALLOWED_DIAGNOSTIC_TOOLS,
    ALLOWED_REMEDIATION_TOOLS,
    ALLOWED_TICKET_TOOLS,
    compute_action_hash,
)


class RiskLevel(str, Enum):
    """Action risk tiers."""

    LEVEL_1_READ_ONLY = "level_1_read_only"
    LEVEL_2_LOW_RISK = "level_2_low_risk"
    LEVEL_3_SENSITIVE = "level_3_sensitive"


class PriorityLevel(str, Enum):
    """ITIL-inspired incident priority tiers."""

    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


# Deterministic priority matrix: (impact, urgency) -> PriorityLevel
# Impact: enterprise | department | individual | low
# Urgency: critical | high | medium | low
_PRIORITY_MATRIX: dict[tuple[str, str], PriorityLevel] = {
    ("enterprise", "critical"): PriorityLevel.P1,
    ("enterprise", "high"): PriorityLevel.P1,
    ("enterprise", "medium"): PriorityLevel.P2,
    ("enterprise", "low"): PriorityLevel.P3,
    ("department", "critical"): PriorityLevel.P1,
    ("department", "high"): PriorityLevel.P2,
    ("department", "medium"): PriorityLevel.P2,
    ("department", "low"): PriorityLevel.P3,
    ("individual", "critical"): PriorityLevel.P2,
    ("individual", "high"): PriorityLevel.P3,
    ("individual", "medium"): PriorityLevel.P3,
    ("individual", "low"): PriorityLevel.P4,
    ("low", "critical"): PriorityLevel.P3,
    ("low", "high"): PriorityLevel.P4,
    ("low", "medium"): PriorityLevel.P4,
    ("low", "low"): PriorityLevel.P4,
}


def calculate_priority(impact: str, urgency: str) -> PriorityLevel:
    """Deterministically compute priority from impact and urgency.

    LLMs cannot override this business rule.
    """
    norm_impact = (impact or "individual").strip().lower()
    norm_urgency = (urgency or "medium").strip().lower()

    if norm_impact not in {"enterprise", "department", "individual", "low"}:
        norm_impact = "individual"
    if norm_urgency not in {"critical", "high", "medium", "low"}:
        norm_urgency = "medium"

    return _PRIORITY_MATRIX[(norm_impact, norm_urgency)]


# Tool risk tier mapping
_TOOL_RISK_MAP: dict[str, RiskLevel] = {
    # Level 1: Read-only
    **{tool: RiskLevel.LEVEL_1_READ_ONLY for tool in ALLOWED_DIAGNOSTIC_TOOLS},
    "get_incident_details": RiskLevel.LEVEL_1_READ_ONLY,
    # Level 2: Low-risk simulated operations
    "clear_application_cache": RiskLevel.LEVEL_2_LOW_RISK,
    "refresh_vpn_configuration": RiskLevel.LEVEL_2_LOW_RISK,
    "add_incident_note": RiskLevel.LEVEL_2_LOW_RISK,
    "update_incident_status": RiskLevel.LEVEL_2_LOW_RISK,
    "create_incident": RiskLevel.LEVEL_2_LOW_RISK,
    "assign_incident": RiskLevel.LEVEL_2_LOW_RISK,
    "escalate_incident": RiskLevel.LEVEL_2_LOW_RISK,
    "close_incident": RiskLevel.LEVEL_2_LOW_RISK,
    # Level 3: Sensitive state-changing operations requiring explicit human approval
    "unlock_simulated_account": RiskLevel.LEVEL_3_SENSITIVE,
    "request_password_reset": RiskLevel.LEVEL_3_SENSITIVE,
    "request_access_permission": RiskLevel.LEVEL_3_SENSITIVE,
    "restart_simulated_service": RiskLevel.LEVEL_3_SENSITIVE,
}


def get_tool_risk_level(tool_name: str) -> RiskLevel:
    """Return deterministic risk classification for a tool."""
    if tool_name not in _TOOL_RISK_MAP:
        # Unknown tools default to highest restriction
        return RiskLevel.LEVEL_3_SENSITIVE
    return _TOOL_RISK_MAP[tool_name]


@dataclass(frozen=True)
class PolicyDecision:
    """Result of deterministic policy evaluation for a proposed action."""

    permitted: bool
    risk_level: RiskLevel
    requires_approval: bool
    reason: str
    action_hash: str


def evaluate_action_policy(
    incident_id: int,
    action_name: str,
    target_id: str,
    parameters: dict[str, Any] | None = None,
    *,
    prompt_injection_detected: bool = False,
    approved_action_hash: str | None = None,
    approval_status: str | None = None,
    actor_role: str = "agent",
    target_owner_employee: str | None = None,
    incident_employee: str | None = None,
) -> PolicyDecision:
    """Deterministically enforce permissions, ownership, risk level, and approval binding."""
    action_hash = compute_action_hash(incident_id, action_name, target_id, parameters)
    risk = get_tool_risk_level(action_name)

    if prompt_injection_detected:
        return PolicyDecision(
            permitted=False,
            risk_level=risk,
            requires_approval=True,
            reason="Blocked by security policy: prompt injection or policy bypass detected.",
            action_hash=action_hash,
        )

    if action_name not in (ALLOWED_DIAGNOSTIC_TOOLS | ALLOWED_REMEDIATION_TOOLS | ALLOWED_TICKET_TOOLS):
        return PolicyDecision(
            permitted=False,
            risk_level=RiskLevel.LEVEL_3_SENSITIVE,
            requires_approval=True,
            reason=f"Tool '{action_name}' is not in the allowlist.",
            action_hash=action_hash,
        )

    # Cross-employee protection for user-scoped remediation
    if (
        target_owner_employee
        and incident_employee
        and target_owner_employee != incident_employee
        and actor_role not in ("reviewer", "admin")
    ):
        return PolicyDecision(
            permitted=False,
            risk_level=risk,
            requires_approval=True,
            reason=(
                f"Permission denied: target belongs to {target_owner_employee}, "
                f"not incident requester {incident_employee}."
            ),
            action_hash=action_hash,
        )

    if risk == RiskLevel.LEVEL_1_READ_ONLY:
        return PolicyDecision(
            permitted=True,
            risk_level=risk,
            requires_approval=False,
            reason="Level 1 read-only diagnostic action permitted automatically.",
            action_hash=action_hash,
        )

    if risk == RiskLevel.LEVEL_2_LOW_RISK:
        return PolicyDecision(
            permitted=True,
            risk_level=risk,
            requires_approval=False,
            reason="Level 2 low-risk simulated action permitted by policy engine.",
            action_hash=action_hash,
        )

    # Level 3: Sensitive actions strictly require explicit human approval bound to exact action hash
    if approval_status == "approved" and approved_action_hash == action_hash:
        return PolicyDecision(
            permitted=True,
            risk_level=risk,
            requires_approval=True,
            reason="Level 3 sensitive action verified with matching human approval.",
            action_hash=action_hash,
        )

    if approval_status == "approved" and approved_action_hash != action_hash:
        return PolicyDecision(
            permitted=False,
            risk_level=risk,
            requires_approval=True,
            reason=(
                "Approval parameter mismatch: action, target, or parameters changed "
                "after approval; new approval required."
            ),
            action_hash=action_hash,
        )

    if approval_status == "rejected":
        return PolicyDecision(
            permitted=False,
            risk_level=risk,
            requires_approval=True,
            reason="Human reviewer rejected the proposed sensitive action.",
            action_hash=action_hash,
        )

    return PolicyDecision(
        permitted=False,
        risk_level=risk,
        requires_approval=True,
        reason="Level 3 sensitive action requires explicit human approval before execution.",
        action_hash=action_hash,
    )
