"""Shared HTTP client and sidebar role switcher for the Streamlit multipage UI."""

from __future__ import annotations

from typing import Any

import httpx
import streamlit as st

from core.config import get_settings

ROLE_TOKENS = {
    "IT Reviewer / Admin (IT-ADMIN-01)": "dev-reviewer-token",
    "Employee EMP001 (Aarav Sharma)": "dev-employee-token",
    "Employee EMP002 (Priya Nair)": "dev-employee2-token",
}


def render_sidebar_controls() -> tuple[str, str]:
    """Render role/token selector and runtime mode badge in Streamlit sidebar."""
    cfg = get_settings()
    st.sidebar.title("ResolveAI ITSM")
    st.sidebar.caption("Synthetic Enterprise IT Service Desk")

    selected_label = st.sidebar.selectbox(
        "Active Persona / RBAC Token",
        list(ROLE_TOKENS.keys()),
        index=0,
        key="resolveai_persona",
    )
    token = ROLE_TOKENS[selected_label]

    try:
        health = api_get("/health", token=token)
        mode_text = health.get("llm_mode", cfg.effective_mode_label())
        st.sidebar.info(f"Mode: **{mode_text}**")
        st.sidebar.caption("Data: **100% Synthetic Environment**")
    except Exception:
        st.sidebar.warning("Backend API unreachable at " + cfg.api_base_url)
        st.sidebar.caption(f"Configured Mode: {cfg.effective_mode_label()}")

    return selected_label, token


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def api_get(path: str, *, token: str, params: dict[str, Any] | None = None) -> Any:
    """Execute GET request against ResolveAI FastAPI backend."""
    base_url = get_settings().api_base_url.rstrip("/")
    with httpx.Client(timeout=20.0) as client:
        resp = client.get(f"{base_url}{path}", headers=_headers(token), params=params)
        resp.raise_for_status()
        return resp.json()


def api_post(path: str, *, token: str, payload: dict[str, Any] | None = None) -> Any:
    """Execute POST request against ResolveAI FastAPI backend."""
    base_url = get_settings().api_base_url.rstrip("/")
    with httpx.Client(timeout=45.0) as client:
        resp = client.post(f"{base_url}{path}", headers=_headers(token), json=payload or {})
        resp.raise_for_status()
        return resp.json()
