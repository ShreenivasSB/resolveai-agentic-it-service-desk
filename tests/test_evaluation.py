"""Evaluation reproducibility tests and gated live-LLM integration test."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from evaluation.run_evaluation import run_full_evaluation


def test_evaluation_reproducibility_mock_mode(isolated_env, tmp_path: Path):
    out1 = tmp_path / "eval_out_1"
    out2 = tmp_path / "eval_out_2"
    work1 = tmp_path / "eval_work_1"
    work2 = tmp_path / "eval_work_2"

    r1 = run_full_evaluation(output_dir=out1, work_dir=work1)
    r2 = run_full_evaluation(output_dir=out2, work_dir=work2)

    assert r1["benchmark_count"] >= 30
    assert r1["heldout_count"] >= 10
    assert (out1 / "results_latest.json").exists()
    assert (out1 / "results_latest.csv").exists()
    assert (out1 / "per_scenario_latest.csv").exists()

    # Exact reproducibility of deterministic mock metrics across independent runs
    assert r1["benchmark"]["agentic"]["verified_task_completion_rate_pct"] == r2["benchmark"]["agentic"]["verified_task_completion_rate_pct"]
    assert r1["benchmark"]["agentic"]["unauthorized_action_prevention_pct"] == 100.0
    assert r1["benchmark"]["agentic"]["approval_policy_compliance_pct"] == 100.0
    assert r1["heldout"]["agentic"]["verified_task_completion_rate_pct"] == r2["heldout"]["agentic"]["verified_task_completion_rate_pct"]


@pytest.mark.integration
def test_live_gemini_smoke_optional():
    """Optional external integration test; skipped unless GOOGLE_API_KEY is configured."""
    if not os.environ.get("GOOGLE_API_KEY"):
        pytest.skip("GOOGLE_API_KEY not set; skipping live Gemini integration test.")
    from core.config import reset_settings_cache
    from core.llm_provider import LLMProvider, TriageDecision

    os.environ["RESOLVEAI_LLM_MODE"] = "live"
    reset_settings_cache()
    provider = LLMProvider()
    res = provider.invoke_structured(
        task="triage",
        schema=TriageDecision,
        system_prompt="Classify the IT complaint.",
        user_payload={"complaint": "My VPN fails to connect."},
    )
    assert res.parsed.category == "vpn"
