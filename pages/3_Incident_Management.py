"""Page 3: Incident Management table, filtering, and ticket inspection."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ui_client import api_get, render_sidebar_controls

st.set_page_config(page_title="Incident Management", page_icon="📋", layout="wide")
_, token = render_sidebar_controls()

st.title("Incident Management")

f1, f2, f3, f4, f5 = st.columns(5)
search_q = f1.text_input("Search", placeholder="INC-..., keyword")
cat_filter = f2.selectbox(
    "Category",
    ["All", "vpn", "account", "password", "email", "access", "network", "software", "outage", "performance", "application", "security", "unsupported"],
)
prio_filter = f3.selectbox("Priority", ["All", "P1", "P2", "P3", "P4"])
status_filter = f4.selectbox(
    "Status",
    ["All", "Open", "Triaged", "Investigating", "Awaiting Clarification", "Awaiting Approval", "In Progress", "Resolved", "Escalated", "Closed"],
)
include_hist = f5.checkbox("Include Historical", value=False)

params: dict[str, str] = {"include_historical": str(include_hist).lower(), "limit": "100"}
if search_q.strip():
    params["search"] = search_q.strip()
if cat_filter != "All":
    params["category"] = cat_filter
if prio_filter != "All":
    params["priority"] = prio_filter
if status_filter != "All":
    params["status"] = status_filter

try:
    data = api_get("/incidents", token=token, params=params)
    items = data.get("items", [])
except Exception as exc:
    st.error(f"Failed to load incidents: {exc}")
    st.stop()

if not items:
    st.info("No incidents match the current filters.")
    st.stop()

df = pd.DataFrame(items)
st.dataframe(
    df[["id", "incident_number", "employee_code", "title", "category", "priority", "status", "assigned_to", "created_at"]],
    use_container_width=True,
    hide_index=True,
)

selected_id = st.selectbox(
    "Inspect Incident",
    [item["id"] for item in items],
    format_func=lambda iid: next(
        f"{x['incident_number']} – {x['title']} ({x['status']})" for x in items if x["id"] == iid
    ),
)

detail = api_get(f"/incidents/{selected_id}", token=token)
st.divider()
st.subheader(f"{detail['incident_number']} — {detail['title']}")
st.write(detail["description"])

c1, c2 = st.columns(2)
with c1:
    st.markdown("**Timeline Notes**")
    for n in detail["notes"]:
        st.markdown(f"- `{n['created_at']}` **[{n['note_type']}]** {n['author_id']}: {n['content']}")

with c2:
    st.markdown("**Diagnostic & Remediation History**")
    for t in detail["tool_logs"]:
        with st.expander(f"{t['node_name']} → {t['tool_name']} [{t['status']}]"):
            st.json({"args": t["args"], "output": t["output"], "error": t["error_message"]})
    if detail["escalation_reason"]:
        st.error(f"Escalation: {detail['escalation_reason']}")
    if detail["resolution_summary"]:
        st.success(f"Resolution: {detail['resolution_summary']}")
