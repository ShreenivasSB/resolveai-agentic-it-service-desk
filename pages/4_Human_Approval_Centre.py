"""Page 4: Human Approval Centre for Level 3 sensitive actions."""

from __future__ import annotations

import streamlit as st

from ui_client import api_get, api_post, render_sidebar_controls

st.set_page_config(page_title="Human Approval Centre", page_icon="🛡️", layout="wide")
_, token = render_sidebar_controls()

st.title("Human Approval Centre")
st.caption(
    "Level 3 sensitive actions (account unlock, password reset, permission grant, service restart) "
    "require explicit reviewer approval bound to exact action parameters."
)
if outcome := st.session_state.pop("latest_review_outcome", None):
    st.info(outcome)


def submit_review(request_id, decision, comment):
    try:
        result = api_post(f"/approvals/{request_id}/decide", token=token,
                          payload={"decision": decision, "review_comment": comment})
    except Exception as exc:
        st.error(f"Could not submit the decision. Refresh approval history before retrying. {exc}")
    else:
        st.session_state["latest_review_outcome"] = (
            f"Reviewer decision: {decision}. Workflow status: {result.get('workflow_status', 'unavailable')}."
        )
        st.rerun()

try:
    pending = api_get("/approvals", token=token, params={"status": "pending"}).get("items", [])
    history = api_get("/approvals", token=token).get("items", [])
except Exception as exc:
    st.warning(
        f"Could not fetch approvals ({exc}). Note: Reviewer/Admin token is required for approval access."
    )
    st.stop()

st.subheader(f"Pending Approval Requests ({len(pending)})")
if not pending:
    st.info("No pending Level 3 approval requests.")

for req in pending:
    with st.container(border=True):
        st.markdown(
            f"### {req['approval_code']} — `{req['action_name']}` on `{req['target_id']}`"
        )
        st.write(f"**Incident:** {req['incident_number']} — {req['incident_title']}")
        st.write(f"**Risk Level:** `{req['risk_level']}` | **Action Hash:** `{req['action_hash'][:16]}...`")
        st.info(f"**Diagnostic Evidence:** {req['evidence_summary']}")
        st.json(req["parameters"])

        comment = st.text_input("Reviewer Comment", key=f"comment_{req['id']}")
        b1, b2, b3 = st.columns(3)
        if b1.button("Approve & Execute", key=f"approve_{req['id']}", type="primary"):
            submit_review(req["id"], "approved", comment)
        if b2.button("Reject & Escalate", key=f"reject_{req['id']}"):
            submit_review(req["id"], "rejected", comment or "Rejected by reviewer")
        if b3.button("Request More Investigation", key=f"inv_{req['id']}"):
            submit_review(req["id"], "investigate_more", comment or "Need more diagnostics")

st.divider()
st.subheader("Approval Audit History")
decided = [h for h in history if h["status"] != "pending"]
if decided:
    st.dataframe(
        [
            {
                "Code": d["approval_code"],
                "Incident": d["incident_number"],
                "Action": d["action_name"],
                "Target": d["target_id"],
                "Status": d["status"],
                "Executed": d["executed"],
                "Reviewer": d["reviewer_id"],
                "Comment": d["review_comment"],
            }
            for d in decided
        ],
        use_container_width=True,
        hide_index=True,
    )
else:
    st.caption("No completed approval decisions yet.")
