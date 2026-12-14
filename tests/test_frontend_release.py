"""Exercise Streamlit controls against the real FastAPI application and synthetic database."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

import ui_client
from api import app
from database.connection import db_session
from database.models import Account

ROOT = Path(__file__).resolve().parents[1]


def run_page(prefix):
    return AppTest.from_file(str(next((ROOT / "pages").glob(f"{prefix}_*.py"))), default_timeout=30).run()


def click(page, label):
    next(button for button in page.button if button.label == label).click().run()
    assert not page.exception


def test_streamlit_incident_clarification_approval_and_trace(isolated_env, monkeypatch):
    with TestClient(app) as api:
        def get(path, *, token, params=None):
            response = api.get(path, headers={"Authorization": f"Bearer {token}"}, params=params)
            response.raise_for_status()
            return response.json()

        def post(path, *, token, payload=None):
            response = api.post(path, headers={"Authorization": f"Bearer {token}"}, json=payload or {})
            response.raise_for_status()
            return response.json()

        monkeypatch.setattr(ui_client, "api_get", get)
        monkeypatch.setattr(ui_client, "api_post", post)
        overview = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
        assert not overview.exception
        intake = run_page("2")
        intake.text_area[0].set_value("It is broken. Help me.")
        click(intake, "Submit & Investigate")
        assert any(metric.value == "Awaiting Clarification" for metric in intake.metric)
        vpn_incident = intake.session_state["active_incident_id"]
        intake.text_input[0].set_value("My corporate VPN is not connecting.")
        click(intake, "Send Clarification")
        assert any(metric.value == "Resolved" for metric in intake.metric)
        assert any("KB-001" in item.value for item in intake.text)

        employee = next(selectbox for selectbox in intake.selectbox if selectbox.label == "Employee")
        employee.set_value(1)
        intake.text_area[0].set_value("My corporate account is locked after repeated login failures.")
        click(intake, "Submit & Investigate")
        rejected_id = intake.session_state["active_incident_id"]
        approval_page = run_page("4")
        click(approval_page, "Reject & Escalate")
        assert get(f"/incidents/{rejected_id}", token="dev-reviewer-token")["status"] == "Escalated"
        with db_session(isolated_env["db_url"]) as session:
            assert session.scalar(select(Account.status).where(Account.account_code == "ACC-002")) == "locked"

        click(intake, "Submit & Investigate")
        approved_id = intake.session_state["active_incident_id"]
        approval_page.run()
        click(approval_page, "Approve & Execute")
        assert get(f"/incidents/{approved_id}", token="dev-reviewer-token")["status"] == "Resolved"
        assert len(approval_page.dataframe[0].value) == 2
        assert approval_page.dataframe[0].value["Executed"].sum() == 1

        management = run_page("3")
        assert not management.exception
        trace = run_page("5")
        next(box for box in trace.selectbox if box.label == "Select Incident Trace").set_value(vpn_incident).run()
        assert not trace.exception
        assert any("verify_and_finalize" in frame.value.to_string() for frame in trace.dataframe)
