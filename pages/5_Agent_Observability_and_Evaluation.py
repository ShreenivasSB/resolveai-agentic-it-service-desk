"""Page 5: Agent Observability and Evaluation Dashboard."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ui_client import api_get, render_sidebar_controls

st.set_page_config(page_title="Agent Observability & Evaluation", page_icon="📊", layout="wide")
_, token = render_sidebar_controls()

st.title("Agent Observability & Evaluation")

tab_obs, tab_eval = st.tabs(["Agent Execution Traces", "Benchmark Evaluation & Baseline Comparison"])

with tab_obs:
    try:
        incidents = api_get("/incidents", token=token, params={"limit": "50"}).get("items", [])
    except Exception as exc:
        st.error(f"Failed to fetch incidents: {exc}")
        incidents = []

    if not incidents:
        st.info("Submit an incident in AI Incident Assistant to inspect live execution traces.")
    else:
        inc_id = st.selectbox(
            "Select Incident Trace",
            [i["id"] for i in incidents],
            format_func=lambda iid: next(
                f"{x['incident_number']} – {x['title']} ({x['status']})" for x in incidents if x["id"] == iid
            ),
        )
        trace = api_get(f"/incidents/{inc_id}/trace", token=token)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Workflow Status", trace.get("workflow_status") or "N/A")
        c2.metric("LLM Mode", trace.get("llm_mode") or "N/A")
        c3.metric("Total Latency (ms)", trace.get("total_latency_ms", 0.0))
        c4.metric("Tokens Used", trace.get("total_tokens", 0))
        st.caption(f"Retrieval {trace.get('retrieval_strategy') or 'N/A'} · "
                   f"Embeddings {trace.get('embedding_backend') or 'N/A'} · "
                   f"Estimated API cost {trace.get('estimated_api_cost_usd') or 'N/A'}")
        if trace.get("escalation_reason"):
            st.info(trace["escalation_reason"])

        st.subheader("Structured Node Execution Timeline")
        if trace.get("node_trace"):
            st.dataframe(pd.DataFrame(trace["node_trace"]), use_container_width=True, hide_index=True)

        st.subheader("Tool Invocations & Latencies")
        if trace.get("tool_logs"):
            st.dataframe(pd.DataFrame(trace["tool_logs"]), use_container_width=True, hide_index=True)

        st.subheader("Governance & Approval Audit Events")
        if trace.get("audit_events"):
            st.dataframe(pd.DataFrame(trace["audit_events"]), use_container_width=True, hide_index=True)
        if trace.get("approval_timings"):
            st.dataframe(pd.DataFrame(trace["approval_timings"]), use_container_width=True, hide_index=True)

with tab_eval:
    eval_resp = api_get("/evaluation/latest", token=token)
    if not eval_resp.get("available"):
        st.info("No evaluation artifact found yet. Run `python -m evaluation.run_evaluation` to generate metrics.")
    else:
        res = eval_resp["results"]
        st.info("The tables below display archived deterministic benchmark results. See the Phase 4 report for live runs and independent comparisons.")
        st.caption(
            f"Run Timestamp: {res.get('timestamp')} | Mode: {res.get('evaluation_mode')} | "
            f"Benchmark Scenarios: {res.get('benchmark_count')} | Held-out Scenarios: {res.get('heldout_count')}"
        )
        comp = res.get("comparison_table", [])
        if comp:
            st.subheader("Baseline vs Agentic AI (Benchmark Set)")
            st.dataframe(pd.DataFrame(comp), use_container_width=True, hide_index=True)

        held = res.get("heldout_comparison_table", [])
        if held:
            st.subheader("Baseline vs Agentic AI (Held-out Set)")
            st.dataframe(pd.DataFrame(held), use_container_width=True, hide_index=True)
