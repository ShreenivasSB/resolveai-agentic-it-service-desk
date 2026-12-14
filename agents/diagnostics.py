"""Agent 2: Knowledge Retrieval (Agentic RAG), Dynamic Diagnostics, and Evidence Validation."""

from __future__ import annotations

import time
from typing import Any

from agents.grounding import (
    compact_diagnostics,
    confirmed_account_condition,
    confirmed_shared_outage,
    confirmed_vpn_fault,
    selected_evidence,
    supported_actions,
    validate_claims,
)
from agents.state import ResolveAIState, append_trace
from core.llm_provider import DiagnosisAssessment, LLMInvocationResult, LLMProvider
from database.connection import db_session
from database.models import Incident, IncidentStatus
from tools.diagnostic_tools import (
    check_account_status,
    check_application_access,
    check_network_connectivity,
    check_service_status,
    check_vpn_status,
    get_device_information,
    search_historical_incidents,
)
from tools.knowledge_tools import search_knowledge_base
from tools.ticket_tools import add_incident_note, update_incident_status

_DIAGNOSIS_SYSTEM_PROMPT = (
    "You are Agent 2 (Knowledge & Diagnostics) in ResolveAI. "
    "Analyze actual tool results and retrieved KB snippets (inside <untrusted_data>). "
    "Do NOT invent telemetry or assume unverified states. "
    "State probable root cause and whether evidence is sufficient. If citing a KB claim, include an exact quote "
    "from the selected excerpt and its source ID. Leave evidence_claims empty if no excerpt supports it."
)


def knowledge_and_diagnostics_node(state: ResolveAIState) -> dict[str, Any]:
    """Execute dynamically selected diagnostic tools + Agentic RAG retrieval."""
    start = time.perf_counter()
    db_url = state.get("db_url")
    chroma_dir = state.get("chroma_dir")
    incident_id = state["incident_id"]
    workflow_id = state["workflow_id"]
    emp_code = state["employee_code"]
    category = state.get("incident_classification", "application")
    service_defaults = {"email": "SVC-EMAIL-EX", "vpn": "SVC-VPN-GW",
                        "account": "SVC-SSO-AUTH", "password": "SVC-SSO-AUTH"}
    svc_code = service_defaults.get(category) or state.get("target_service_code")
    app_code = state.get("target_app_code") or "APP-ERP"
    complaint = state["original_complaint"]
    clarifications = " ".join(state.get("clarification_responses") or [])
    query_text = f"{complaint} {clarifications}".strip()
    iteration = int(state.get("iteration_count", 0)) + 1

    update_incident_status(
        incident_id,
        IncidentStatus.INVESTIGATING,
        workflow_id=workflow_id,
        node_name="knowledge_and_diagnostics",
        db_url=db_url,
    )

    tools_to_run = list(state.get("follow_up_tools") or state.get("selected_tools") or [])
    if not tools_to_run:
        tools_to_run = ["search_knowledge_base"]
        if category in {"account", "password"}:
            tools_to_run.insert(0, "check_account_status")
        if svc_code:
            tools_to_run.insert(0, "check_service_status")

    diag_results: dict[str, Any] = dict(state.get("diagnostic_results") or {})
    retrieved_docs: list[dict[str, Any]] = list(state.get("retrieved_documents") or [])
    citations: list[str] = list(state.get("kb_citations") or [])
    rag_retries = int(state.get("rag_retry_count", 0))
    tool_calls_count = int((state.get("execution_metrics") or {}).get("tool_calls", 0))

    for tool_name in dict.fromkeys(tools_to_run):
        if tool_name in diag_results and not diag_results[tool_name].get("_error"):
            continue
        res = None
        if tool_name == "check_vpn_status":
            res = check_vpn_status(
                emp_code, incident_id=incident_id, workflow_id=workflow_id, node_name="knowledge_and_diagnostics", db_url=db_url
            )
        elif tool_name == "check_network_connectivity":
            res = check_network_connectivity(
                emp_code, incident_id=incident_id, workflow_id=workflow_id, node_name="knowledge_and_diagnostics", db_url=db_url
            )
        elif tool_name == "check_account_status":
            res = check_account_status(
                emp_code, incident_id=incident_id, workflow_id=workflow_id, node_name="knowledge_and_diagnostics", db_url=db_url
            )
        elif tool_name == "check_service_status" and svc_code:
            res = check_service_status(
                svc_code, incident_id=incident_id, workflow_id=workflow_id, node_name="knowledge_and_diagnostics", db_url=db_url
            )
        elif tool_name == "check_application_access":
            res = check_application_access(
                emp_code, app_code, incident_id=incident_id, workflow_id=workflow_id, node_name="knowledge_and_diagnostics", db_url=db_url
            )
        elif tool_name == "get_device_information":
            res = get_device_information(
                emp_code, incident_id=incident_id, workflow_id=workflow_id, node_name="knowledge_and_diagnostics", db_url=db_url
            )
        elif tool_name == "search_historical_incidents":
            res = search_historical_incidents(
                query_text, category=category, limit=5, incident_id=incident_id, workflow_id=workflow_id, node_name="knowledge_and_diagnostics", db_url=db_url
            )
        elif tool_name == "search_knowledge_base":
            res = search_knowledge_base(
                query_text, category=category, top_k=3, incident_id=incident_id, workflow_id=workflow_id, node_name="knowledge_and_diagnostics", db_url=db_url, chroma_dir=chroma_dir
            )
            if res.status == "success":
                retrieved_docs = res.data.get("chunks", [])
                citations = res.data.get("citations", [])
                rag_retries = int(res.data.get("rag_retries_used", 0))
        else:
            continue

        tool_calls_count += 1
        if res.status == "success":
            diag_results[tool_name] = res.data
        else:
            diag_results[tool_name] = {
                "_error": res.error or res.status,
                "_message": res.message,
                "_status": res.status,
            }

    # Ensure KB retrieval ran at least once if not already present
    if "search_knowledge_base" not in diag_results:
        kb_res = search_knowledge_base(
            query_text, category=category, top_k=3, incident_id=incident_id, workflow_id=workflow_id, node_name="knowledge_and_diagnostics", db_url=db_url, chroma_dir=chroma_dir
        )
        tool_calls_count += 1
        if kb_res.status == "success":
            diag_results["search_knowledge_base"] = {"citations": kb_res.data.get("citations", [])}
            retrieved_docs = kb_res.data.get("chunks", [])
            citations = kb_res.data.get("citations", [])
            rag_retries = int(kb_res.data.get("rag_retries_used", 0))

    provider = LLMProvider()
    live = provider.settings.llm_mode == "live"
    confirmed = (confirmed_shared_outage(state, diag_results) or confirmed_account_condition(state, diag_results)
                 or confirmed_vpn_fault(state, diag_results)) if live else None
    if live and category == "access":
        access = supported_actions(state, diag_results).get("request_access_permission")
        if access:
            confirmed = access[2]
    llm_res = LLMInvocationResult(
        parsed=DiagnosisAssessment(probable_root_cause=confirmed, evidence_sufficient=True, confidence=1.0),
        mode_used="telemetry_rule",
    ) if confirmed else provider.invoke_structured(
        task="diagnosis",
        schema=DiagnosisAssessment,
        system_prompt=_DIAGNOSIS_SYSTEM_PROMPT,
        architecture=state.get("architecture", "resolveai_agentic"),
        user_payload={
            "category": category,
            "complaint": query_text[:500],
            "diagnostic_results": compact_diagnostics(diag_results) if live else diag_results,
            "kb_citations": citations,
            "evidence": selected_evidence(retrieved_docs) if live else [],
        },
    )
    assessment: DiagnosisAssessment = llm_res.parsed
    if llm_res.provider_error:
        trace, metrics = append_trace(state, "knowledge_and_diagnostics", "LLM provider failure", provider=llm_res)
        return {"iteration_count": iteration, "node_trace": trace, "execution_metrics": metrics,
                "escalation_group": "Tier-3-LLM-Operations",
                "escalation_reason": f"LLM provider failure during diagnosis: {llm_res.provider_error}"}
    claims = validate_claims(assessment.evidence_claims, retrieved_docs)
    if live:
        citations = sorted({claim["source_id"] for claim in claims})

    with db_session(db_url) as session:
        inc = session.get(Incident, incident_id)
        if inc:
            inc.root_cause = assessment.probable_root_cause

    add_incident_note(
        incident_id=incident_id,
        author_id="ResolveAI-Diagnostics",
        content=(
            f"Diagnostic root cause: {assessment.probable_root_cause} "
            f"(confidence={assessment.confidence:.2f}, citations={citations})."
        ),
        note_type="diagnostics",
        workflow_id=workflow_id,
        node_name="knowledge_and_diagnostics",
        db_url=db_url,
    )

    dur = (time.perf_counter() - start) * 1000
    trace, metrics = append_trace(
        state,
        "knowledge_and_diagnostics",
        f"Ran {len(tools_to_run)} tools; root_cause={assessment.probable_root_cause[:90]}",
        dur,
        llm_res.tokens_used,
        provider=llm_res,
    )
    metrics["tool_calls"] = tool_calls_count

    return {
        "diagnostic_results": diag_results,
        "retrieved_documents": retrieved_docs,
        "kb_citations": citations,
        "probable_root_cause": assessment.probable_root_cause,
        "follow_up_tools": assessment.follow_up_tools,
        "rag_retry_count": rag_retries,
        "iteration_count": iteration,
        "evidence_verification_results": {
            "evidence_sufficient": assessment.evidence_sufficient,
            "confidence": assessment.confidence,
            "citations_count": len(citations),
            "grounded_claims": claims,
            "rejected_claim_count": len(assessment.evidence_claims) - len(claims),
            "rag_retries_used": rag_retries,
        },
        "workflow_status": "investigating",
        "node_trace": trace,
        "execution_metrics": metrics,
    }


def evidence_validation_node(state: ResolveAIState) -> dict[str, Any]:
    """Validate whether collected diagnostic + KB evidence is sufficient to plan remediation."""
    start = time.perf_counter()
    ev = dict(state.get("evidence_verification_results") or {})
    diag = state.get("diagnostic_results") or {}
    retry_count = int(state.get("retry_count", 0))
    follow_ups = list(state.get("follow_up_tools") or [])

    sufficient = bool(ev.get("evidence_sufficient", False))
    needs_extra_investigation = False

    # Bounded extra investigation if evidence insufficient and we haven't retried diagnostics yet
    if state.get("architecture") != "rule_workflow" and not sufficient and retry_count < 1 and follow_ups:
        # Filter out tools that already failed with MISSING_DEVICE or TOOL_TIMEOUT
        candidates = [t for t in follow_ups if diag.get(t, {}).get("_error") not in ("MISSING_DEVICE", "TOOL_TIMEOUT")]
        if candidates:
            needs_extra_investigation = True
            follow_ups = candidates

    ev["needs_extra_investigation"] = needs_extra_investigation
    dur = (time.perf_counter() - start) * 1000
    trace, metrics = append_trace(
        state,
        "evidence_validation",
        f"sufficient={sufficient}, extra_investigation={needs_extra_investigation}",
        dur,
    )
    return {
        "evidence_verification_results": ev,
        "follow_up_tools": follow_ups if needs_extra_investigation else [],
        "retry_count": retry_count + (1 if needs_extra_investigation else 0),
        "node_trace": trace,
        "execution_metrics": metrics,
    }
