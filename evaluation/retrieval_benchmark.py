"""Compare retrieval variants against independent document-level labels."""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from core.config import BASE_DIR, reset_settings_cache
from rag.embeddings import get_embedding_provider
from rag.retrieval import ensure_kb_indexed, retrieve_with_agentic_rag


def benchmark(strategy: str, directory: str, cases: list[dict]) -> dict:
    env = {
        "RESOLVEAI_EMBEDDING_PROVIDER": "hash" if strategy == "hash" else "sentence-transformers",
        "RESOLVEAI_ALLOW_HASH_EMBEDDING_FALLBACK": "false",
        "RESOLVEAI_RETRIEVAL_STRATEGY": strategy if strategy in ("bm25", "hybrid") else "vector",
    }
    with patch.dict(os.environ, env):
        reset_settings_cache()
        try:
            start = time.perf_counter()
            identity = get_embedding_provider().identity if strategy != "bm25" else None
            model_load_ms = round((time.perf_counter() - start) * 1000, 2) if identity else None
            start = time.perf_counter()
            if identity:
                ensure_kb_indexed(directory)
            index_ms = round((time.perf_counter() - start) * 1000, 2) if identity else None
            rows = []
            for case in cases:
                start = time.perf_counter()
                result = retrieve_with_agentic_rag(case["query"], category=case.get("category"),
                                                   top_k=5, chroma_dir=directory)
                rows.append({
                    **case, "ranked": [c["doc_id"] for c in result["chunks"]],
                    "cited": [c.split(" ", 1)[0] for c in result["citations"]],
                    "elapsed_ms": (time.perf_counter() - start) * 1000,
                    "rewrites": result["rag_retries_used"],
                })
        finally:
            reset_settings_cache()
    answerable = [row for row in rows if row["relevant"]]
    metrics = {}
    for k in (1, 3, 5):
        hits = [len(set(row["ranked"][:k]) & set(row["relevant"])) for row in answerable]
        metrics[f"recall@{k}"] = round(sum(h / len(r["relevant"]) for h, r in zip(hits, answerable))
                                      / len(answerable), 4)
        metrics[f"precision@{k}"] = round(sum(hits) / (k * len(answerable)), 4)
    metrics["mrr"] = round(sum(next((1 / i for i, d in enumerate(r["ranked"], 1) if d in r["relevant"]), 0)
                               for r in answerable) / len(answerable), 4)
    metrics["citations_correct"] = sum(len(set(r["cited"]) & set(r["relevant"])) for r in rows)
    metrics["citations_total"] = sum(len(r["cited"]) for r in rows)
    metrics["abstentions_on_unanswerable"] = sum(not r["cited"] for r in rows if not r["relevant"])
    metrics["queries_rewritten"] = sum(bool(r["rewrites"]) for r in rows)
    metrics["incorrect_abstentions"] = sum(not r["cited"] for r in answerable)
    metrics["cold_query_ms"] = round(rows[0]["elapsed_ms"], 2)
    metrics["warm_mean_ms"] = round(sum(r["elapsed_ms"] for r in rows[1:]) / max(1, len(rows) - 1), 2)
    metrics["model_load_or_lookup_ms"] = model_load_ms
    metrics["index_build_ms"] = index_ms
    metrics["mean_ms"] = round(sum(r["elapsed_ms"] for r in rows) / len(rows), 2)
    return {"status": "completed", "embedding": identity, "metrics": metrics, "queries": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--development-extension", action="store_true")
    args = parser.parse_args()
    dataset = json.loads((BASE_DIR / "evaluation" / "retrieval_labels.json").read_text(encoding="utf-8"))
    if args.development_extension:
        extra = json.loads((BASE_DIR / "evaluation" / "retrieval_development.json").read_text(encoding="utf-8"))
        dataset["cases"].extend(extra["cases"])
        dataset["version"] += "+" + extra["version"]
    report = {"dataset_version": dataset["version"], "strategies": {},
              "dataset_sha256": hashlib.sha256(json.dumps(dataset, sort_keys=True).encode()).hexdigest(),
              "sample_count": len(dataset["cases"])}
    for strategy in ("hash", "bm25", "semantic", "hybrid"):
        try:
            with TemporaryDirectory(prefix="resolveai-rag-", ignore_cleanup_errors=True) as directory:
                result = benchmark(strategy, directory, dataset["cases"])
        except (RuntimeError, OSError) as error:
            result = {"status": "unavailable", "reason": str(error)}
        report["strategies"][strategy] = result
        print(strategy, result.get("metrics", result.get("reason")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
