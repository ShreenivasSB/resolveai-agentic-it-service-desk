"""Page 2: AI Incident Assistant for employee intake, clarification, and live progress."""

from __future__ import annotations

import streamlit as st

from simulation.scenarios import DEMO_SCENARIOS
from ui_client import api_get, api_post, render_sidebar_controls

st.set_page_config(page_title="AI Incident Assistant", page_icon="🤖", layout="wide")
persona, token = render_sidebar_controls()

st.title("AI Incident Assistant")
st.caption("Describe an IT issue or run a reproducible demonstration scenario.")

with st.expander("Quick Demo Scenario Launcher (Reviewer/Admin)", expanded=False):
    sc_col1, sc_col2 = st.columns([3, 1])
    scenario_key = sc_col1.selectbox(
        "Choose Demo Scenario",
        list(DEMO_SCENARIOS.keys()),
        format_func=lambda k: DEMO_SCENARIOS[k]["name"],
    )
    if sc_col2.button("Run Demo Scenario", type="secondary"):
        try:
            res = api_post(f"/scenarios/{scenario_key}/run", token=token)
            st.session_state["active_incident_id"] = res["incident_id"]
            st.success(f"Launched {res['incident_number']} ({res['workflow_status']})")
            st.rerun()
        except Exception as exc:
            st.error(f"Scenario launch failed: {exc}")

try:
    env_data = api_get("/environment", token=token)
    emp_options = [
        f"{e['employee_code']} – {e['full_name']} ({e['department']})"
        for e in env_data["employees"]
    ]
    emp_codes = [e["employee_code"] for e in env_data["employees"]]
except Exception:
    emp_options = ["EMP001 – Aarav Sharma (Engineering)", "EMP002 – Priya Nair (Finance)"]
    emp_codes = ["EMP001", "EMP002"]

if persona.startswith("Employee "):
    own_code = persona.split()[1]
    permitted = [(label, code) for label, code in zip(emp_options, emp_codes, strict=True) if code == own_code]
    if permitted:
        emp_options, emp_codes = map(list, zip(*permitted, strict=True))

with st.form("submit_incident_form"):
    emp_idx = st.selectbox("Employee", range(len(emp_options)), format_func=lambda i: emp_options[i])
    complaint = st.text_area(
        "Describe your IT issue",
        placeholder="e.g., My VPN is not connecting, and I cannot access internal applications.",
        height=110,
    )
    submitted = st.form_submit_button("Submit & Investigate", type="primary")

if submitted:
    if not complaint.strip():
        st.warning("Please enter an issue description.")
    else:
        try:
            res = api_post(
                "/incidents",
                token=token,
                payload={
                    "employee_code": emp_codes[emp_idx],
                    "complaint": complaint.strip(),
                    "auto_investigate": True,
                },
            )
            st.session_state["active_incident_id"] = res["incident_id"]
            st.success(
                f"Submitted {res['incident_number']} | Category: {res.get('category')} | "
                f"Priority: {res.get('priority')} | Status: {res.get('workflow_status')}"
            )
        except Exception as exc:
            st.error(f"Failed to submit incident: {exc}")

active_id = st.session_state.get("active_incident_id")
if active_id:
    st.divider()
    try:
        detail = api_get(f"/incidents/{active_id}", token=token)
        wf = api_get(f"/incidents/{active_id}/workflow", token=token)
    except Exception as exc:
        st.error(f"Unable to load active incident: {exc}")
        st.stop()

    st.subheader(f"Ticket {detail['incident_number']} — {detail['title']}")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Status", detail["status"])
    m2.metric("Category", detail["category"])
    m3.metric("Priority", detail["priority"])
    m4.metric("Assigned To", detail["assigned_to"])

    if detail["status"] == "Awaiting Clarification":
        st.warning("The agent needs clarification before continuing investigation.")
        clar_notes = [n["content"] for n in detail["notes"] if n["note_type"] == "clarification_request"]
        if clar_notes:
            st.info(clar_notes[-1])
        with st.form("clarification_form"):
            answer = st.text_input("Your Clarification Response")
            if st.form_submit_button("Send Clarification"):
                try:
                    api_post(
                        f"/incidents/{active_id}/clarify",
                        token=token,
                        payload={"clarification": answer},
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(f"Clarification failed: {exc}")

    if detail["status"] == "Awaiting Approval":
        st.warning(
            f"Proposed sensitive action `{detail.get('proposed_action')}` is awaiting human reviewer "
            "approval in the **Human Approval Centre**."
        )

    c_left, c_right = st.columns(2)
    with c_left:
        st.markdown("**Root Cause & Resolution**")
        st.write("**Probable Root Cause:**", detail.get("root_cause") or "Pending")
        if detail.get("proposed_action"):
            st.write("**Proposed Action:**", detail["proposed_action"])
        if detail.get("resolution_summary"):
            st.success(detail["resolution_summary"])
        if detail.get("escalation_reason"):
            st.error(f"Escalated: {detail['escalation_reason']}")

        st.markdown("**Diagnostic Tool Findings**")
        for t in detail["tool_logs"]:
            with st.expander(f"{t['tool_name']} [{t['status']}] ({t['duration_ms']} ms)"):
                if t["tool_name"] == "search_knowledge_base" and t["status"] == "success":
                    output = t["output"]
                    if not output.get("sufficient_evidence"):
                        st.caption("Retrieval returned insufficient evidence.")
                    for chunk in output.get("chunks", []):
                        label = "Selected excerpt" if chunk.get("is_relevant") else "Retrieved candidate"
                        st.text(f"{label} · {chunk['doc_id']} · {chunk['title']}")
                        st.text(chunk.get("content", ""))
                else:
                    st.json(t["output"])

    with c_right:
        st.markdown("**Workflow Timeline**")
        for n in detail["notes"]:
            st.markdown(f"- **[{n['note_type']}]** *{n['author_id']}*: {n['content']}")
        st.caption(f"Workflow Status: {wf.get('status')} | Mode: {wf.get('llm_mode')}")
