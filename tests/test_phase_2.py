"""Regression coverage for approval persistence and embedding identity."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest
from sqlalchemy import inspect, select, text

from agents.graph import reset_checkpointer_cache, resume_workflow, run_new_incident_workflow
from core.llm_provider import LLMProvider
from core.security import compute_action_hash
from database.connection import db_session, get_engine, init_db, reset_engine_cache
from database.models import Account, ApprovalRequest
from rag import ingestion
from tools.remediation_tools import unlock_simulated_account
from tools.ticket_tools import create_incident


def test_approval_migration_preserves_legacy_rows(tmp_path):
    url = f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}"
    engine = get_engine(url)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE approval_requests (id INTEGER PRIMARY KEY, status TEXT)"))
        conn.execute(text("INSERT INTO approval_requests VALUES (1, 'approved')"))
    init_db(url)
    init_db(url)
    assert {"expires_at", "execution_claimed_at"} <= {
        column["name"] for column in inspect(engine).get_columns("approval_requests")
    }
    with engine.connect() as conn:
        assert conn.execute(text("SELECT status FROM approval_requests")).scalar_one() == "approved"


def test_remediation_claim_recovery_race_and_replay(isolated_env):
    url = isolated_env["db_url"]
    def new():
        return create_incident(employee_code="EMP002", title="Account locked", description="Account locked",
                               db_url=url).data["incident_id"]
    incident, other = new(), new()
    params = {"account_code": "ACC-002"}
    with db_session(url) as session:
        row = ApprovalRequest(approval_code="APR-RACE", incident_id=incident, workflow_id="wf-race",
                              action_name="unlock_simulated_account", target_id="ACC-002",
                              action_hash=compute_action_hash(incident, "unlock_simulated_account", "ACC-002", params),
                              parameters_json=json.dumps(params), risk_level="level_3_sensitive",
                              reviewer_id="IT-ADMIN-01", evidence_summary="Account locked", status="approved",
                              execution_claimed_at=datetime.now(timezone.utc))
        session.add(row)
        session.flush()
        approval = row.id

    def execute(incident_id=incident, account="ACC-002"):
        return unlock_simulated_account(account, incident_id=incident_id, approval_id=approval, db_url=url).status

    assert execute(other) == "blocked"
    assert execute(account="ACC-007") == "blocked"
    with db_session(url) as session:
        row = session.get(ApprovalRequest, approval)
        row.parameters_json = '{"account_code": "ACC-007"}'
    assert execute() == "blocked"
    with db_session(url) as session:
        row = session.get(ApprovalRequest, approval)
        row.parameters_json = json.dumps(params)
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    assert execute() == "blocked"
    with db_session(url) as session:
        row = session.get(ApprovalRequest, approval)
        assert row.status == "expired"
        row.status = "approved"
        row.expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
        assert session.scalar(select(Account).where(Account.account_code == "ACC-002")).status == "locked"
    reset_engine_cache()
    barrier = Barrier(2, timeout=5)

    def concurrent_execute():
        barrier.wait()
        return execute()

    with ThreadPoolExecutor(max_workers=2) as workers:
        attempts = [workers.submit(concurrent_execute) for _ in range(2)]
        assert sorted(task.result(timeout=10) for task in attempts) == ["blocked", "success"]
    reset_engine_cache()
    assert execute() == "blocked"
    with db_session(url) as session:
        assert session.get(ApprovalRequest, approval).executed
        assert session.scalar(select(Account).where(Account.account_code == "ACC-002")).status == "active"


def test_resume_verifies_committed_action_without_repeating_it(isolated_env):
    result = run_new_incident_workflow(employee_code="EMP002", complaint="My corporate account is locked.",
                                      db_url=isolated_env["db_url"], chroma_dir=isolated_env["chroma_dir"],
                                      checkpoint_db_path=isolated_env["checkpoint_db_path"])
    approval_id = result["interrupt"]["approval_id"]
    incident_id = result["incident_id"]
    with db_session(isolated_env["db_url"]) as session:
        approval = session.get(ApprovalRequest, approval_id)
        approval.status = "approved"
        approval.reviewer_id = "IT-ADMIN-01"
    action = unlock_simulated_account("ACC-002", incident_id=incident_id, approval_id=approval_id,
                                      workflow_id=result["workflow_id"], db_url=isolated_env["db_url"])
    assert action.status == "success"
    reset_engine_cache()
    reset_checkpointer_cache()
    resumed = resume_workflow(incident_id=incident_id,
                              resume_payload={"decision": "approved", "reviewer_id": "IT-ADMIN-01"},
                              db_url=isolated_env["db_url"], checkpoint_db_path=isolated_env["checkpoint_db_path"])
    assert resumed["state"]["execution_results"]["reconciled"]
    assert resumed["state"]["verification_results"]["verified"]
    assert resumed["state"]["workflow_status"] == "completed"


def test_embedding_identity_rejects_equal_dimension_model_switch(isolated_env, monkeypatch):
    actual = ingestion.get_embedding_provider()

    class OtherEmbedding:
        identity = dict(actual.identity, embedding_model="minilm-test-double", embedding_revision="2")

    monkeypatch.setattr(ingestion, "get_embedding_provider", OtherEmbedding)
    with pytest.raises(RuntimeError, match="Incompatible knowledge index"):
        ingestion.get_chroma_collection(isolated_env["chroma_dir"])


@pytest.mark.parametrize("failed_stage", ["triage", "diagnosis", "resolution"])
def test_provider_failure_never_changes_vpn(isolated_env, monkeypatch, failed_stage):
    from database.models import Device

    invoke = LLMProvider.invoke_structured

    def fail_stage(self, **kwargs):
        result = invoke(self, **kwargs)
        if kwargs["task"] == failed_stage:
            result.provider_error = "SimulatedProviderError"
        return result

    monkeypatch.setattr(LLMProvider, "invoke_structured", fail_stage)
    result = run_new_incident_workflow(employee_code="EMP001", complaint="My VPN tunnel is not connecting.",
                                      db_url=isolated_env["db_url"], chroma_dir=isolated_env["chroma_dir"],
                                      checkpoint_db_path=isolated_env["checkpoint_db_path"])
    assert result["state"]["workflow_status"] == "escalated"
    with db_session(isolated_env["db_url"]) as session:
        device = session.scalar(select(Device).where(Device.device_code == "DEV-001"))
        assert device.vpn_profile_status == "stale"
