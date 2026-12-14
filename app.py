"""Page 1: Service Desk Overview (Streamlit entrypoint)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ui_client import api_get, render_sidebar_controls

st.set_page_config(
    page_title="ResolveAI – Service Desk Overview",
    page_icon="🛠️",
    layout="wide",
)

_, token = render_sidebar_controls()

st.title("Service Desk Overview")
st.caption(
    "Synthetic Enterprise ITSM Dashboard — all metrics below are computed from "
    "synthetic/simulated environment records."
)

include_hist = st.checkbox("Include 50 seeded synthetic historical incidents", value=True)

try:
    analytics = api_get(
        "/analytics",
        token=token,
        params={"include_historical": str(include_hist).lower()},
    )
except Exception as exc:
    st.error(f"Could not fetch analytics from FastAPI backend: {exc}")
    st.stop()

col1, col2, col3, col4, col5, col6, col7 = st.columns(7)
col1.metric("Total Incidents", analytics["total_incidents"])
col2.metric("Open / Active", analytics["open_incidents"])
col3.metric("Resolved / Closed", analytics["resolved_incidents"])
col4.metric("Escalated", analytics["escalated_incidents"])
col5.metric("Pending Approvals", analytics["pending_approvals"])
col6.metric("Resolution Rate", f"{analytics['resolution_rate_pct']}%")
col7.metric("Avg Resolution (min)", analytics["avg_resolution_time_minutes"])

st.divider()

c1, c2, c3 = st.columns(3)
with c1:
    st.subheader("Incidents by Category")
    cat_df = pd.DataFrame(
        list(analytics["by_category"].items()), columns=["Category", "Count"]
    ).sort_values("Count", ascending=False)
    if not cat_df.empty:
        st.bar_chart(cat_df.set_index("Category"))
    else:
        st.info("No incidents to display.")

with c2:
    st.subheader("Incidents by Priority")
    prio_df = pd.DataFrame(
        list(analytics["by_priority"].items()), columns=["Priority", "Count"]
    ).sort_values("Priority")
    if not prio_df.empty:
        st.bar_chart(prio_df.set_index("Priority"))
    else:
        st.info("No incidents to display.")

with c3:
    st.subheader("Status Distribution")
    stat_df = pd.DataFrame(
        list(analytics["by_status"].items()), columns=["Status", "Count"]
    ).sort_values("Count", ascending=False)
    if not stat_df.empty:
        st.bar_chart(stat_df.set_index("Status"))
    else:
        st.info("No incidents to display.")

st.info(analytics.get("synthetic_data_notice", "All metrics reflect synthetic data."))
