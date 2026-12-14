"""FastAPI backend tests: authentication, RBAC, session isolation, and workflow endpoints."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient
from sqlalchemy import select

from api import app
from database.connection import db_session
from database.models import Account, ApprovalRequest


def test_api_health_and_auth_enforcement(isolated_env):
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "healthy"
        assert health.json()["synthetic_environment"] is True

        # Missing auth token must return 401
        unauth = client.get("/incidents")
        assert unauth.status_code == 401


def test_api_rbac_session_isolation_and_hitl_approval_flow(isolated_env):
    emp1_headers = {"Authorization": "Bearer dev-employee-token"}      # EMP001
    emp2_headers = {"Authorization": "Bearer dev-employee2-token"}     # EMP002
    rev_headers = {"Authorization": "Bearer dev-reviewer-token"}       # IT-ADMIN-01

    with TestClient(app) as client:
        # EMP002 cannot submit incident pretending to be EMP001
        spoof = client.post(
            "/incidents",
            headers=emp2_headers,
            json={"employee_code": "EMP001", "complaint": "My VPN is broken"},
        )
        assert spoof.status_code == 403

        # EMP002 submits locked account incident -> interrupts for approval
        created = client.post(
            "/incidents",
            headers=emp2_headers,
            json={
                "employee_code": "EMP002",
                "complaint": "My corporate account is locked after multiple login attempts.",
            },
        )
        assert created.status_code == 201
        inc_id = created.json()["incident_id"]
        assert created.json()["interrupted"] is True

        # Session isolation: EMP001 cannot read EMP002's incident or trace
        cross_read = client.get(f"/incidents/{inc_id}", headers=emp1_headers)
        assert cross_read.status_code == 403

        # Employee cannot list approvals or decide approvals
        emp_approvals = client.get("/approvals", headers=emp2_headers)
        assert emp_approvals.status_code == 403

        # Reviewer lists pending approvals and approves
        pending = client.get("/approvals", headers=rev_headers, params={"status": "pending"})
        assert pending.status_code == 200
        appr_id = pending.json()["items"][0]["id"]

        decided = client.post(
            f"/approvals/{appr_id}/decide",
            headers=rev_headers,
            json={"decision": "approved", "review_comment": "Approved in API test"},
        )
        assert decided.status_code == 200
        assert decided.json()["workflow_status"] == "completed"

        # Trace & analytics endpoints work
        trace = client.get(f"/incidents/{inc_id}/trace", headers=emp2_headers)
        assert trace.status_code == 200
        assert len(trace.json()["node_trace"]) >= 4

        analytics = client.get("/analytics", headers=rev_headers)
        assert analytics.status_code == 200
        assert analytics.json()["total_incidents"] >= 51


def test_concurrent_reviewers_only_commit_one_decision(isolated_env):
    with TestClient(app) as client:
        created = client.post("/incidents", headers={"Authorization": "Bearer dev-employee2-token"},
                              json={"employee_code": "EMP002", "complaint": "My corporate account is locked."})
        assert created.status_code == 201
        approval_id = created.json()["interrupt"]["approval_id"]
        gate = Barrier(2, timeout=5)

        def approve(token):
            gate.wait()
            return client.post(f"/approvals/{approval_id}/decide", headers={"Authorization": f"Bearer {token}"},
                               json={"decision": "approved"}).status_code

        with ThreadPoolExecutor(max_workers=2) as workers:
            assert sorted(workers.map(approve, ["dev-reviewer-token", "dev-admin-token"])) == [200, 409]
        with db_session(isolated_env["db_url"]) as session:
            assert session.get(ApprovalRequest, approval_id).executed
            assert session.scalar(select(Account).where(Account.account_code == "ACC-002")).status == "active"
