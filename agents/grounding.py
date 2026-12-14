"""Bounded evidence views and a read-only predicate for confirmed VPN faults."""


def confirmed_vpn_fault(state, diagnostics):
    """Recognize a supported endpoint symptom using concordant tool observations."""
    vpn = diagnostics.get("check_vpn_status", {})
    net = diagnostics.get("check_network_connectivity", {})
    gateway = diagnostics.get("check_service_status", {})
    if (state.get("incident_classification") == "vpn" and not state.get("prompt_injection_detected")
            and vpn.get("employee_code") == state["employee_code"]
            and vpn.get("device_code") and vpn["device_code"] == net.get("device_code")
            and vpn.get("vpn_profile_status") in {"stale", "corrupted", "expired"}
            and vpn.get("gateway_status") == "healthy"
            and gateway.get("status", "healthy") == "healthy"
            and not gateway.get("_error")
            and vpn.get("compliance_status") == "compliant"
            and net.get("network_status") == "connected" and net.get("corporate_dns_valid") is True):
        return f"Endpoint {vpn['device_code']} has a {vpn['vpn_profile_status']} VPN profile."
    return None


def selected_evidence(chunks):
    """Expose at most two selected excerpts and their source identities."""
    return [{"id": chunk["doc_id"], "excerpt": chunk["content"][:520]}
            for chunk in chunks if chunk.get("is_relevant")][:2]


def confirmed_shared_outage(state, diagnostics):
    service = diagnostics.get("check_service_status", {})
    if (state.get("incident_classification") == "email" and service.get("service_code") == "SVC-EMAIL-EX"
            and service.get("status") in {"outage", "down"}):
        return f"Shared corporate email service SVC-EMAIL-EX reports {service['status']}."
    return None


def confirmed_account_condition(state, diagnostics):
    account = diagnostics.get("check_account_status", {})
    if (state.get("incident_classification") not in {"account", "password"}
            or account.get("employee_code") != state["employee_code"] or not account.get("account_code")):
        return None
    if account.get("status") == "disabled":
        return "The requester account is disabled. Identity Operations must review it."
    if account.get("status") == "locked" and not account.get("password_expired"):
        return "The requester account is locked."
    if account.get("status") == "active" and account.get("password_expired"):
        return "The requester password has expired."
    return None


def supported_actions(state, results):
    """User-scoped action parameters are derived from observed tool data."""
    choices = {}
    employee = state["employee_code"]
    vpn = confirmed_vpn_fault(state, results)
    if vpn:
        choices["refresh_vpn_configuration"] = employee, {"employee_code": employee}, vpn
    account = results.get("check_account_status", {})
    if account.get("account_code") and account.get("employee_code") == employee:
        code = account["account_code"]
        if account.get("status") == "locked" and not account.get("password_expired"):
            choices["unlock_simulated_account"] = code, {"account_code": code}, "Account is locked."
        if account.get("password_expired") and account.get("status") == "active":
            choices["request_password_reset"] = code, {"account_code": code}, "Password has expired."
    app = results.get("check_application_access", {})
    if app.get("employee_code") == employee and (code := app.get("app_code")):
        if app.get("cache_health") == "corrupted" and app.get("permission_status") == "active":
            choices["clear_application_cache"] = code, {"app_code": code}, "Application cache is corrupted."
        if (app.get("permission_status") in {"missing", "revoked"}
                and app.get("app_status") == "healthy" and app.get("backing_service_status") == "healthy"):
            choices["request_access_permission"] = (
                f"{employee}:{code}", {"employee_code": employee, "app_code": code, "access_level": "standard"},
                "Application access is missing or revoked.",
            )
    svc = results.get("check_service_status", {})
    if svc.get("status") == "degraded" and svc.get("restart_supported"):
        code = svc["service_code"]
        choices["restart_simulated_service"] = code, {"service_code": code}, "Service telemetry reports degradation."
    return choices


def compact_diagnostics(diagnostics):
    """Keep operational observations and omit duplicated KB bodies and closed historical tickets."""
    return {tool: {key: value[:180] if isinstance(value, str) else value
                   for key, value in result.items() if isinstance(value, (int, float, str, bool, type(None)))}
            for tool, result in diagnostics.items() if tool not in {"search_knowledge_base", "search_historical_incidents"}}


def validated_citations(references, chunks):
    """Resolve references only against the evidence supplied to the model."""
    allowed = {row["id"] for row in selected_evidence(chunks)}
    return list(dict.fromkeys(ref.split(" ", 1)[0] for ref in references if ref.split(" ", 1)[0] in allowed))


def validate_claims(claims, chunks):
    """Require an exact quote from a selected excerpt. Semantic entailment needs separate review."""
    sources = {row["id"]: " ".join(row["excerpt"].split()) for row in selected_evidence(chunks)}
    return [claim.model_dump() for claim in claims
            if len(quote := " ".join(claim.quote.split())) >= 16 and quote in sources.get(claim.source_id, "")]
