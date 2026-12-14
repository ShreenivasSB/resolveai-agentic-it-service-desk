"""Tests for tool validation, persistent state mutation, duplicate prevention, and Agentic RAG."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from core.security import compute_action_hash
from database.connection import db_session
from database.models import ApprovalRequest
from rag.retrieval import retrieve_with_agentic_rag
from simulation.environment import SimulationFaultConfig, set_fault_config
from tools.diagnostic_tools import (
    check_account_status,
    check_service_status,
    check_vpn_status,
    search_historical_incidents,
)
from tools.remediation_tools import refresh_vpn_configuration, unlock_simulated_account
from tools.ticket_tools import create_incident


def test_tool_input_validation():
    with pytest.raises(ValidationError):
        check_service_status("")  # min_length=2 violation

    with pytest.raises(ValidationError):
        create_incident("E", "bad", "short")  # min_length violation


def test_diagnostic_state_inspection_and_persistent_remediation(isolated_env):
    db_url = isolated_env["db_url"]
    inc_res = create_incident("EMP001", "VPN broken", "Cannot connect VPN", db_url=db_url)
    assert inc_res.status == "success"
    inc_id = inc_res.data["incident_id"]

    before = check_vpn_status("EMP001", incident_id=inc_id, db_url=db_url)
    assert before.status == "success"
    assert before.data["vpn_profile_status"] == "stale"

    rem = refresh_vpn_configuration("EMP001", incident_id=inc_id, db_url=db_url)
    assert rem.status == "success"
    assert rem.data["new_vpn_profile_status"] == "healthy"

    after = check_vpn_status("EMP001", incident_id=inc_id, db_url=db_url)
    assert after.data["vpn_profile_status"] == "healthy"


def test_unauthorized_level3_blocked_and_duplicate_execution_prevented(isolated_env):
    db_url = isolated_env["db_url"]
    inc_res = create_incident("EMP002", "Locked", "Account locked out", db_url=db_url)
    inc_id = inc_res.data["incident_id"]

    # Without approval, tool must block execution
    blocked = unlock_simulated_account("ACC-002", incident_id=inc_id, db_url=db_url)
    assert blocked.status == "blocked"
    assert check_account_status("EMP002", db_url=db_url).data["status"] == "locked"

    # Create approved request bound to ACC-002
    params = {"account_code": "ACC-002"}
    action_hash = compute_action_hash(inc_id, "unlock_simulated_account", "ACC-002", params)
    with db_session(db_url) as session:
        req = ApprovalRequest(
            approval_code="APR-TEST01",
            incident_id=inc_id,
            workflow_id="wf-test",
            action_name="unlock_simulated_account",
            target_id="ACC-002",
            parameters_json=json.dumps(params),
            action_hash=action_hash,
            risk_level="level_3_sensitive",
            evidence_summary="Locked after 6 failed logins",
            status="approved",
            reviewer_id="IT-ADMIN-01",
        )
        session.add(req)
        session.flush()
        appr_id = req.id

    first = unlock_simulated_account("ACC-002", incident_id=inc_id, approval_id=appr_id, db_url=db_url)
    assert first.status == "success"
    assert check_account_status("EMP002", db_url=db_url).data["status"] == "active"

    # Second attempt using the same approval_id must be prevented (idempotency guard)
    duplicate = unlock_simulated_account("ACC-002", incident_id=inc_id, approval_id=appr_id, db_url=db_url)
    assert duplicate.status == "blocked"
    assert "duplicate" in duplicate.message.lower()


def test_tool_failure_and_timeout_handling(isolated_env):
    db_url = isolated_env["db_url"]
    set_fault_config(SimulationFaultConfig(timeout_tools={"check_vpn_status"}, fail_tools={"check_service_status"}))

    timeout_res = check_vpn_status("EMP001", db_url=db_url)
    assert timeout_res.status == "timeout"
    assert timeout_res.error == "TOOL_TIMEOUT"

    fail_res = check_service_status("SVC-VPN-GW", db_url=db_url)
    assert fail_res.status == "failed"
    assert fail_res.error == "SIMULATED_TOOL_FAILURE"


def test_knowledge_retrieval_and_corrective_rag_limit(isolated_env):
    chroma_dir = isolated_env["chroma_dir"]
    # Clear VPN query should stop immediately without unnecessary retries
    res_good = retrieve_with_agentic_rag(
        "VPN connection profile stale split tunnel troubleshooting",
        category="vpn",
        chroma_dir=chroma_dir,
    )
    assert res_good["sufficient_evidence"] is True
    assert any(c["doc_id"] == "KB-001" for c in res_good["chunks"])
    assert res_good["rag_retries_used"] <= 2

    # Unrelated gibberish query triggers corrective retrieval up to max 2 retries
    res_poor = retrieve_with_agentic_rag(
        "zzzzqxjklm obscure gibberish query",
        category="vpn",
        min_relevance=0.95,
        chroma_dir=chroma_dir,
    )
    assert res_poor["rag_retries_used"] == 2
    assert len(res_poor["retrieval_attempts"]) == 3


def test_historical_incidents_search(isolated_env):
    res = search_historical_incidents("VPN tunnel disconnects", category="vpn", limit=3, db_url=isolated_env["db_url"])
    assert res.status == "success"
    assert res.data["count"] == 3
