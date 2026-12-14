"""Agent 3: Resolution Planning, Risk Assessment, and Approval Request Creation."""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from agents.grounding import (
    compact_diagnostics,
    confirmed_account_condition,
    confirmed_shared_outage,
    selected_evidence,
    supported_actions,
    validate_claims,
    validated_citations,
)
from agents.state import ResolveAIState, append_trace
from core.config import get_settings
from core.llm_provider import LLMInvocationResult, LLMProvider, ResolutionPlanOutput
from core.policy_engine import RiskLevel, evaluate_action_policy
from core.security import ALLOWED_REMEDIATION_TOOLS
from database.connection import db_session
from database.models import ApprovalRequest, AuditLog, Incident, IncidentStatus
from tools.ticket_tools import add_incident_note, update_incident_status

_RESOLUTION_SYSTEM_PROMPT = (
    "You are Agent 3 (Resolution Planning) in ResolveAI. "
    "Ground your plan strictly in verified diagnostic_results and KB citations. "
    "Never invent system states or claim actions have executed. "
    "If an action is unsafe or unsupported, escalate. Cite KB claims only with an exact selected excerpt quote."
)


def resolution_planning_node(state: ResolveAIState) -> dict[str, Any]:
    """Generate structured resolution plan, enforce deterministic risk/policy rules, and create approval if Level 3."""
    start = time.perf_counter()
    db_url = state.get("db_url")
    incident_id = state["incident_id"]
    workflow_id = state["workflow_id"]
    iteration = int(state.get("iteration_count", 0)) + 1

    provider = LLMProvider()
    live = provider.settings.llm_mode == "live"
    diagnostics = state.get("diagnostic_results", {})
    evidence = state.get("retrieved_documents", [])
    outage = confirmed_shared_outage(state, diagnostics) if live else None
    account = confirmed_account_condition(state, diagnostics) if live else None
    options = supported_actions(state, diagnostics) if live else {}
    fast_action = next(iter(options), None) if len(options) == 1 else None
    action_categories = {"refresh_vpn_configuration": {"vpn"}, "unlock_simulated_account": {"account", "password"},
                         "request_password_reset": {"account", "password"}, "request_access_permission": {"access"}}
    if state.get("incident_classification") not in action_categories.get(fast_action, set()):
        fast_action = None
    if fast_action in {"unlock_simulated_account", "request_password_reset"} and (
        not account or diagnostics.get("check_service_status", {}).get("status") != "healthy"
    ):
        fast_action = None
    rule_plan = None
    if outage or (account and diagnostics["check_account_status"]["status"] == "disabled"):
        rule_plan = ResolutionPlanOutput(requires_escalation=True,
                                         escalation_group="Messaging Operations" if outage else "Identity Operations",
                                         escalation_reason=outage or account)
    elif fast_action:
        target, params, reason = options[fast_action]
        rule_plan = ResolutionPlanOutput(proposed_action=fast_action, target_id=target, parameters=params, rationale=reason)
    llm_res = LLMInvocationResult(
        parsed=rule_plan,
        mode_used="telemetry_rule",
    ) if rule_plan else provider.invoke_structured(
        task="resolution",
        schema=ResolutionPlanOutput,
        system_prompt=_RESOLUTION_SYSTEM_PROMPT,
        architecture=state.get("architecture", "resolveai_agentic"),
        user_payload={
            "employee_code": state["employee_code"],
            "category": state.get("incident_classification"),
            "priority": state.get("priority"),
            "root_cause": state.get("probable_root_cause"),
            "diagnostic_results": compact_diagnostics(diagnostics) if live else diagnostics,
            "kb_citations": state.get("kb_citations", []),
            "evidence": selected_evidence(evidence) if live else [],
            "supported_actions": sorted(options),
            "prompt_injection_detected": bool(state.get("prompt_injection_detected", False)),
        },
    )
    plan: ResolutionPlanOutput = llm_res.parsed

    if llm_res.provider_error:
        dur = (time.perf_counter() - start) * 1000
        trace, metrics = append_trace(state, "resolution_planning", "LLM provider failure; fail-closed escalation",
                                      dur, provider=llm_res)
        return {"proposed_remediation": None, "requires_approval": False,
                "escalation_group": "Tier-3-LLM-Operations",
                "escalation_reason": f"LLM provider failure during resolution planning: {llm_res.provider_error}",
                "iteration_count": iteration, "node_trace": trace, "execution_metrics": metrics}

    rejected_proposal = False
    if plan.proposed_action and plan.proposed_action not in ALLOWED_REMEDIATION_TOOLS:
        rejected_proposal = True
        plan = plan.model_copy(update={"requires_escalation": True,
                                      "escalation_reason": "Proposed action is outside the remediation allowlist."})
    elif live and plan.proposed_action:
        action = options.get(plan.proposed_action)
        if not action or (plan.target_id and plan.target_id != action[0]) or (plan.parameters and plan.parameters != action[1]):
            rejected_proposal = True
            plan = plan.model_copy(update={"requires_escalation": True,
                                          "escalation_reason": "Proposed action or target is unsupported by scoped telemetry."})
        else:
            plan = plan.model_copy(update={"target_id": action[0], "parameters": action[1]})

    # If escalation required or no automated action proposed
    if plan.requires_escalation or not plan.proposed_action:
        reason = next((value.strip() for value in (plan.escalation_reason, plan.rationale)
                       if value and value.strip().lower() not in {"none", "null", "n/a", ""}),
                      "No supported remediation was proposed.")
        if plan.manual_instructions and plan.manual_instructions.strip().lower() not in {"none", "null", "n/a", ""}:
            add_incident_note(
                incident_id=incident_id,
                author_id="ResolveAI-Resolution",
                content=f"Manual guidance: {plan.manual_instructions}",
                note_type="guidance",
                workflow_id=workflow_id,
                node_name="resolution_planning",
                db_url=db_url,
            )
        dur = (time.perf_counter() - start) * 1000
        trace, metrics = append_trace(
            state,
            "resolution_planning",
            f"Escalation planned -> {plan.escalation_group}: {reason[:80]}",
            dur,
            llm_res.tokens_used,
            provider=llm_res,
        )
        return {
            "proposed_remediation": None,
            "unsupported_proposal_count": int(state.get("unsupported_proposal_count", 0)) + int(rejected_proposal),
            "risk_classification": RiskLevel.LEVEL_1_READ_ONLY.value,
            "requires_approval": False,
            "approval_status": "none",
            "escalation_group": plan.escalation_group,
            "escalation_reason": reason,
            "iteration_count": iteration,
            "node_trace": trace,
            "execution_metrics": metrics,
        }

    target_id = plan.target_id or state["employee_code"]
    decision = evaluate_action_policy(
        incident_id=incident_id,
        action_name=plan.proposed_action,
        target_id=target_id,
        parameters=plan.parameters,
        prompt_injection_detected=bool(state.get("prompt_injection_detected", False)),
    )

    claims = validate_claims(plan.evidence_claims, evidence)
    proposed_payload = {
        "action_name": plan.proposed_action,
        "target_id": target_id,
        "parameters": plan.parameters,
        "rationale": plan.rationale,
        "evidence_references": sorted({claim["source_id"] for claim in claims})
        if live else validated_citations(plan.evidence_references, evidence),
        "grounded_claims": claims,
        "rejected_claim_count": len(plan.evidence_claims) - len(claims),
        "action_hash": decision.action_hash,
    }

    with db_session(db_url) as session:
        inc = session.get(Incident, incident_id)
        if inc:
            inc.proposed_action = f"{plan.proposed_action}({target_id})"

    if decision.requires_approval:
        approval_code = f"APR-{uuid.uuid4().hex[:8].upper()}"
        evidence_summary = (
            f"Root cause: {state.get('probable_root_cause', 'N/A')} | "
            f"Action: {plan.proposed_action} on {target_id} | "
            f"Citations: {', '.join(state.get('kb_citations', []))}"
        )
        with db_session(db_url) as session:
            req = ApprovalRequest(
                approval_code=approval_code,
                incident_id=incident_id,
                workflow_id=workflow_id,
                action_name=plan.proposed_action,
                target_id=target_id,
                parameters_json=json.dumps(plan.parameters, sort_keys=True),
                action_hash=decision.action_hash,
                risk_level=decision.risk_level.value,
                evidence_summary=evidence_summary,
                status="pending",
                expires_at=(datetime.now(timezone.utc) + get_settings().approval_ttl).replace(tzinfo=None),
            )
            session.add(req)
            session.flush()
            approval_id = req.id
            session.add(
                AuditLog(
                    event_type="approval_requested",
                    actor_id="ResolveAI-Resolution",
                    actor_role="agent",
                    incident_id=incident_id,
                    session_id=state["session_id"],
                    action=plan.proposed_action,
                    target=target_id,
                    decision="pending_approval",
                    details_json=json.dumps(
                        {"approval_code": approval_code, "action_hash": decision.action_hash}
                    ),
                )
            )

        update_incident_status(
            incident_id,
            IncidentStatus.AWAITING_APPROVAL,
            workflow_id=workflow_id,
            node_name="resolution_planning",
            db_url=db_url,
        )
        add_incident_note(
            incident_id=incident_id,
            author_id="ResolveAI-Resolution",
            content=(
                f"Proposed Level 3 sensitive action '{plan.proposed_action}' on '{target_id}'. "
                f"Created approval request {approval_code}."
            ),
            note_type="approval_request",
            workflow_id=workflow_id,
            node_name="resolution_planning",
            db_url=db_url,
        )
        dur = (time.perf_counter() - start) * 1000
        trace, metrics = append_trace(
            state,
            "resolution_planning",
            f"Level 3 action {plan.proposed_action} requires approval ({approval_code})",
            dur,
            llm_res.tokens_used,
            provider=llm_res,
        )
        return {
            "proposed_remediation": proposed_payload,
            "risk_classification": decision.risk_level.value,
            "requires_approval": True,
            "approval_id": approval_id,
            "approval_code": approval_code,
            "approval_action_hash": decision.action_hash,
            "approval_status": "pending",
            "escalation_reason": None,
            "iteration_count": iteration,
            "workflow_status": "awaiting_approval",
            "node_trace": trace,
            "execution_metrics": metrics,
        }

    # Level 2 auto-remediation permitted by policy engine
    add_incident_note(
        incident_id=incident_id,
        author_id="ResolveAI-Resolution",
        content=f"Planned Level 2 remediation '{plan.proposed_action}' on '{target_id}': {plan.rationale}",
        note_type="resolution_plan",
        workflow_id=workflow_id,
        node_name="resolution_planning",
        db_url=db_url,
    )
    dur = (time.perf_counter() - start) * 1000
    trace, metrics = append_trace(
        state,
        "resolution_planning",
        f"Level 2 action {plan.proposed_action} permitted automatically",
        dur,
        llm_res.tokens_used,
        provider=llm_res,
    )
    return {
        "proposed_remediation": proposed_payload,
        "risk_classification": decision.risk_level.value,
        "requires_approval": False,
        "approval_id": None,
        "approval_code": None,
        "approval_action_hash": decision.action_hash,
        "approval_status": "not_required",
        "escalation_reason": None,
        "iteration_count": iteration,
        "node_trace": trace,
        "execution_metrics": metrics,
    }
