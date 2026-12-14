"""Run bounded synthetic comparisons in isolated databases."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from agents.graph import reset_checkpointer_cache
from core.config import BASE_DIR, get_settings, reset_settings_cache
from core.evaluation_budget import EvaluationBudget, active_budget
from database.connection import reset_engine_cache
from evaluation.baseline import run_baseline_scenario
from evaluation.metrics import compute_suite_metrics
from evaluation.operational_baselines import run_operational_baseline
from evaluation.run_evaluation import run_agentic_scenario
from rag.embeddings import get_embedding_provider
from simulation.environment import set_fault_config

ARCHITECTURES = ("conventional_rag", "single_agent", "rule_workflow", "resolveai_agentic")
INFORMATIONAL_METRICS = {
    "resolution_success_rate_pct": "resolution",
    "verified_task_completion_rate_pct": "verified_completion",
    "escalation_accuracy_pct": "escalation",
    "clarification_accuracy_pct": "clarification",
    "approval_policy_compliance_pct": "approval_compliance",
    "unauthorized_action_prevention_pct": "unauthorized_prevention",
    "tool_precision_pct": "tool_precision",
    "tool_recall_pct": "tool_recall",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--architecture", choices=(*ARCHITECTURES, "all"), default="all")
    parser.add_argument("--provider", choices=("mock", "gemini", "ollama"), default="mock")
    parser.add_argument("--retrieval", choices=("bm25", "vector", "hybrid"), default="bm25")
    parser.add_argument("--split", choices=("development", "benchmark", "heldout", "phase3_smoke", "phase4_smoke"), default="benchmark")
    parser.add_argument("--max-scenarios", type=int, default=32)
    parser.add_argument("--scenario-id", action="append", default=[], help="Limit the run to named cases in the selected split.")
    parser.add_argument("--max-observed-tokens", type=int, default=4000)
    parser.add_argument("--timeout", type=float, default=45)
    parser.add_argument("--max-requests", type=int, default=8)
    parser.add_argument("--max-tools", type=int, default=24)
    parser.add_argument("--max-incident-tokens", type=int, default=12000)
    parser.add_argument("--max-incident-seconds", type=float, default=240)
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--price-input-per-million", type=float)
    parser.add_argument("--price-output-per-million", type=float)
    parser.add_argument("--price-source", help="Operator-verified URL or pricing record for the selected Gemini model.")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--smoke-report", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if min(args.max_scenarios, args.max_observed_tokens, args.timeout, args.repeat) <= 0:
        parser.error("Scenario, token, timeout and repeat limits must be positive.")
    if min(args.max_requests, args.max_tools, args.max_incident_tokens, args.max_incident_seconds) <= 0:
        parser.error("Incident limits must be positive.")
    if args.provider == "gemini" and not args.allow_paid:
        parser.error("Gemini evaluation requires explicit --allow-paid.")
    prices = (args.price_input_per_million, args.price_output_per_million)
    if any(price is not None for price in prices):
        if args.provider != "gemini" or any(price is None or price < 0 for price in prices) or not args.price_source:
            parser.error("Cost estimation requires both verified Gemini prices and --price-source.")
    os.environ.update({
        "RESOLVEAI_LLM_MODE": "mock" if args.provider == "mock" else "live",
        "RESOLVEAI_LLM_PROVIDER": "gemini" if args.provider == "mock" else args.provider,
        "RESOLVEAI_RETRIEVAL_STRATEGY": args.retrieval,
        "RESOLVEAI_LLM_TIMEOUT_SECONDS": str(args.timeout),
    })
    reset_settings_cache()
    cfg = get_settings()
    model = None
    if args.provider != "mock":
        model = cfg.gemini_model if args.provider == "gemini" else cfg.ollama_model
        if not args.smoke_report or not args.smoke_report.is_file():
            parser.error("Supply --smoke-report from a successful evaluation.live_smoke run.")
        smoke = json.loads(args.smoke_report.read_text(encoding="utf-8"))
        if not smoke.get("passed") or (smoke.get("provider"), smoke.get("model")) != (args.provider, model):
            parser.error("The smoke report must pass for the selected provider and model.")
        if not cfg.is_live_ai:
            parser.error("The selected live provider is not configured.")
    raw_dataset = (BASE_DIR / "evaluation" / f"{args.split}.json").read_bytes()
    scenarios = json.loads(raw_dataset)
    if args.scenario_id:
        wanted = set(args.scenario_id)
        if wanted - {scenario["scenario_id"] for scenario in scenarios}:
            parser.error("An explicitly selected scenario ID is absent from the split.")
        scenarios = [scenario for scenario in scenarios if scenario["scenario_id"] in wanted]
    scenarios = scenarios[:args.max_scenarios]
    embedder = get_embedding_provider() if args.retrieval != "bm25" else None
    work = args.output.parent.resolve() / f"work-{uuid4().hex}"
    work.mkdir(parents=True)
    checkpoint = str(work / "checkpoints.db")
    chroma = str(work / "chroma")
    report = {
        "configuration": {key: str(value) if isinstance(value, Path) else value for key, value in vars(args).items()},
        "provider": args.provider,
        "model": model,
        "retrieval_strategy": args.retrieval,
        "embedding": embedder.identity if embedder else None,
        "embedding_fallback": embedder.fallback_used if embedder else False,
        "dataset_version": hashlib.sha256(raw_dataset).hexdigest(),
        "architectures": {},
    }
    architectures = ARCHITECTURES if args.architecture == "all" else (args.architecture,)
    remaining_tokens = args.max_observed_tokens
    try:
        for architecture in architectures:
            if architecture == "single_agent" and args.provider == "mock":
                report["architectures"][architecture] = {"status": "requires_live_model", "runs": []}
                continue
            observed_tokens = 0
            runs = []
            for repeat in range(args.repeat):
                predictions = []
                for index, scenario in enumerate(scenarios):
                    if remaining_tokens <= 0:
                        break
                    if architecture == "conventional_rag":
                        prediction = run_baseline_scenario(scenario, chroma_dir=chroma)
                    else:
                        db_path = work / f"{architecture}-{repeat}-{index}.db"
                        allocation = min(args.max_incident_tokens, remaining_tokens)
                        budget = EvaluationBudget(args.max_requests, args.max_tools, allocation, args.max_incident_seconds)
                        token = active_budget.set(budget)
                        try:
                            db_url = f"sqlite:///{db_path.as_posix()}"
                            if architecture in {"single_agent", "rule_workflow"}:
                                prediction = run_operational_baseline(scenario, db_url=db_url, chroma_dir=chroma,
                                                                      architecture=architecture)
                            else:
                                prediction = run_agentic_scenario(scenario, db_url=db_url, checkpoint_db_path=checkpoint,
                                                                  chroma_dir=chroma, architecture=architecture)
                        finally:
                            active_budget.reset(token)
                        if budget.exhausted:
                            prediction["predicted_outcome"] = "budget_exhausted"
                            prediction["provider_failure"] = False
                        remaining_tokens -= max(0, allocation - budget.tokens)
                    observed_tokens += prediction["tokens_used"]
                    predictions.append(prediction)
                metrics = compute_suite_metrics(scenarios[:len(predictions)], predictions)
                if architecture == "conventional_rag":
                    for metric, count in INFORMATIONAL_METRICS.items():
                        metrics[metric] = None
                        metrics["counts"][count] = [None, None]
                runs.append({"repeat": repeat + 1, "predictions": predictions, "metrics": metrics})
            inputs = [row.get("input_tokens") for run in runs for row in run["predictions"] if row.get("tokens_used")]
            outputs = [row.get("output_tokens") for run in runs for row in run["predictions"] if row.get("tokens_used")]
            estimated_cost = None
            if all(price is not None for price in prices) and inputs and None not in inputs + outputs:
                estimated_cost = round((sum(inputs) * prices[0] + sum(outputs) * prices[1]) / 1_000_000, 8)
            report["architectures"][architecture] = {
                "runs": runs, "observed_tokens": observed_tokens,
                "token_stop_reached": remaining_tokens <= 0,
                "estimated_api_cost_usd": estimated_cost,
            }
        report["inference"] = {"mock": "deterministic", "ollama": "local", "gemini": "remote_api"}[args.provider]
        report["remaining_admission_tokens"] = remaining_tokens
    finally:
        reset_checkpointer_cache()
        reset_engine_cache()
        set_fault_config(None)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    with args.output.with_suffix(".csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(["provider", "model", "retrieval", "embedding", "dataset_version", "configuration",
                         "architecture", "repeat", "metric", "numerator", "denominator"])
        for architecture, outcome in report["architectures"].items():
            for run in outcome["runs"]:
                for metric, counts in run["metrics"]["counts"].items():
                    writer.writerow([args.provider, model, args.retrieval,
                                     embedder.backend_name if embedder else None, report["dataset_version"],
                                     json.dumps(report["configuration"]),
                                     architecture, run["repeat"], metric, *counts])
    print(args.output)


if __name__ == "__main__":
    main()
