"""Agentic RAG retrieval with metadata filtering, relevance scoring, and query rewriting."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from core.config import BASE_DIR, get_settings
from core.security import detect_prompt_injection
from rag.embeddings import get_embedding_provider
from rag.ingestion import (
    chunk_markdown,
    get_chroma_collection,
    ingest_knowledge_base,
    parse_markdown_document,
)


@dataclass
class RetrievedChunk:
    """Single retrieved knowledge base evidence item."""

    doc_id: str
    title: str
    category: str
    version: str
    last_updated: str
    source_file: str
    content: str
    score: float
    is_relevant: bool


def ensure_kb_indexed(chroma_dir: str | None = None):
    """Auto-index the knowledge base if the Chroma collection is empty."""
    col = get_chroma_collection(chroma_dir=chroma_dir)
    if col.count() == 0:
        ingest_knowledge_base(chroma_dir=chroma_dir, rebuild=False)
    return col


def _lexical_overlap_score(query: str, text: str) -> float:
    q_tokens = {t for t in re.findall(r"[a-z0-9_]+", query.lower()) if len(t) > 2}
    t_tokens = {t for t in re.findall(r"[a-z0-9_]+", text.lower()) if len(t) > 2}
    if not q_tokens:
        return 0.0
    overlap = len(q_tokens & t_tokens)
    return overlap / len(q_tokens)


def rewrite_query(original_query: str, category: str | None, attempt: int) -> str:
    """Rewrite retrieval query deterministically for corrective RAG attempts."""
    category_synonyms = {
        "vpn": "VPN gateway split tunnel profile refresh certificate",
        "account": "account lockout failed login unlock policy MFA",
        "password": "password reset expired SSO credentials",
        "email": "Exchange corporate email outlook outage mailbox",
        "access": "application permission entitlement role SSO 403",
        "network": "DNS resolution connectivity gateway Wi-Fi proxy",
        "software": "approved software installation licensing policy",
        "outage": "major service outage incident response escalation",
        "performance": "slow system CPU memory performance cache",
        "application": "application cache corruption degraded service",
        "security": "prompt injection security escalation policy bypass",
    }
    expansion = category_synonyms.get((category or "").lower(), "IT troubleshooting policy SOP")
    if attempt == 1:
        return f"{original_query} {expansion}".strip()
    return f"{original_query} {category or 'IT'} troubleshooting SOP {expansion}".strip()


_STOP_WORDS = set(
    "the a an to of for in on is are my our i it and or with after from can cannot "
    "me issue help how do when where only company work working got this now today morning error "
    "shows says sees there that its can could still does though after into out off".split()
)


def _terms(text: str) -> list[str]:
    return [term for term in re.findall(r"[a-z0-9]+", text.lower()) if term not in _STOP_WORDS]


def _bm25(query: str, rows: list[tuple[str, dict, str]], category: str | None) -> list[tuple[str, dict, float]]:
    terms = set(_terms(query))
    counts = [Counter(_terms(doc)) for doc, _, _ in rows]
    average = sum(map(sum, (c.values() for c in counts))) / max(1, len(rows)) or 1
    df = {term: sum(term in counter for counter in counts) for term in terms}
    ranked = []
    for (doc, meta, _), counter in zip(rows, counts, strict=True):
        if category and meta["category"] != category:
            continue
        norm = 1.5 * (0.25 + 0.75 * sum(counter.values()) / average)
        score = sum(
            math.log1p((len(rows) - df[t] + 0.5) / (df[t] + 0.5))
            * 2.5 * counter[t] / (counter[t] + norm) for t in terms if t in counter
        )
        if score:
            ranked.append((doc, meta, score))
    return sorted(ranked, key=lambda row: (-row[2], row[1]["doc_id"]))


def _unique(rows):
    seen = set()
    for doc, meta, score in rows:
        if meta["doc_id"] not in seen and not detect_prompt_injection(doc).detected:
            seen.add(meta["doc_id"])
            yield doc, meta, score


def _fuse(vector, keyword):
    scores = Counter()
    entries = {}
    for ranking in (vector, keyword):
        for rank, (doc, meta, _) in enumerate(ranking, 1):
            key = meta["doc_id"]
            entries.setdefault(key, (doc, meta))
            scores[key] += 1 / (60 + rank)
    return [(*entries[key], score) for key, score in scores.most_common()]


def retrieve_with_agentic_rag(
    query: str,
    *,
    category: str | None = None,
    top_k: int = 3,
    min_relevance: float = 0.22,
    chroma_dir: str | None = None,
    max_rewrites: int | None = None,
) -> dict[str, Any]:
    """Perform semantic retrieval with metadata filtering, relevance checks, and <=2 rewrites."""
    cfg = get_settings()
    strategy = cfg.retrieval_strategy
    col = embedder = None
    if strategy != "bm25":
        embedder = get_embedding_provider()
        if strategy == "hybrid" and (embedder.provider == "hash" or embedder.fallback_used):
            raise RuntimeError("Hybrid retrieval requires an available semantic embedding model.")
        col = ensure_kb_indexed(chroma_dir=chroma_dir)
    vector_chunk_count = col.count() if col is not None else 0
    corpus = []
    if strategy != "vector":
        for path in sorted((BASE_DIR / "knowledge_base").glob("*.md")):
            meta, body = parse_markdown_document(path)
            corpus.extend((f"{meta['title']}\n{chunk}", meta, path.name) for chunk in chunk_markdown(body))
    original_keyword = list(_unique(_bm25(query, corpus, None)))
    original_scores = {meta["doc_id"]: score for _, meta, score in original_keyword}
    original_top = original_keyword[0][2] if original_keyword else 0.0
    max_retries = max(0, min(2, cfg.max_rag_retries if max_rewrites is None else max_rewrites))

    attempts: list[dict[str, Any]] = []
    best_chunks: list[RetrievedChunk] = []

    current_query = query
    use_category_filter = bool(category and category not in ("unclassified", "general", "other"))

    for attempt in range(max_retries + 1):
        where_filter = {"category": category} if (use_category_filter and attempt == 0) else None
        vector = []
        if col is not None and embedder is not None and vector_chunk_count:
            query_emb = embedder.embed_query(current_query)
            if len(query_emb) != embedder.identity["embedding_dimensions"]:
                raise RuntimeError("Query embedding dimensions do not match the knowledge index.")
            options = {"where": where_filter} if where_filter else {}
            raw = col.query(query_embeddings=[query_emb], n_results=min(vector_chunk_count, top_k * 4),
                            include=["documents", "metadatas", "distances"], **options)
            vector = list(_unique((d, m, max(0.0, 1.0 - float(distance)))
                                  for d, m, distance in zip(raw["documents"][0], raw["metadatas"][0],
                                                            raw["distances"][0], strict=True)))
        keyword = list(_unique(_bm25(current_query, corpus, (where_filter or {}).get("category"))))
        ranked = _fuse(vector, keyword) if strategy == "hybrid" else vector or keyword
        vector_scores = {meta["doc_id"]: score for _, meta, score in vector}
        # Assess lexical support against the unexpanded report. Rewrites repair
        # candidate recall without raising the score of unrelated selected evidence.
        query_terms = set(_terms(query))
        evidence_count = 0
        parsed: list[RetrievedChunk] = []
        for doc_text, meta, score in ranked[:top_k]:
            shared_terms = query_terms.intersection(_terms(doc_text))
            lexical = len(shared_terms) / max(1, len(query_terms))
            similarity = vector_scores.get(meta["doc_id"], 0)
            keyword_support = (original_top >= 1.0
                               and original_scores.get(meta["doc_id"], 0) >= 0.67 * original_top
                               and len(shared_terms) >= 2 and lexical >= min_relevance)
            semantic = embedder is not None and not embedder.backend_name.startswith("deterministic-hash")
            vector_support = (
                similarity >= max(0.42, min_relevance) if semantic
                else bool(shared_terms) and 0.65 * similarity + 0.35 * lexical >= min_relevance
            )
            relevant = bool(query_terms and evidence_count < 2 and (keyword_support or vector_support))
            evidence_count += int(relevant)
            parsed.append(
                RetrievedChunk(
                    doc_id=str(meta.get("doc_id", "UNKNOWN")),
                    title=str(meta.get("title", "Untitled")),
                    category=str(meta.get("category", "general")),
                    version=str(meta.get("version", "1.0")),
                    last_updated=str(meta.get("last_updated", "")),
                    source_file=str(meta.get("source_file", "")),
                    content=doc_text,
                    score=round(score, 4),
                    is_relevant=relevant,
                )
            )

        relevant_count = sum(1 for c in parsed if c.is_relevant)
        attempts.append(
            {
                "attempt": attempt,
                "query": current_query,
                "metadata_filter": where_filter,
                "results_found": len(parsed),
                "relevant_count": relevant_count,
                "top_score": parsed[0].score if parsed else 0.0,
            }
        )

        if parsed and (not best_chunks or relevant_count):
            best_chunks = parsed

        # Stop immediately when existing evidence is sufficient (no unnecessary retrieval calls)
        if relevant_count >= 1:
            break

        if attempt < max_retries:
            current_query = rewrite_query(query, category, attempt + 1)

    return {
        "chunks": [
            {
                "doc_id": c.doc_id,
                "title": c.title,
                "category": c.category,
                "version": c.version,
                "last_updated": c.last_updated,
                "source_file": c.source_file,
                "content": c.content,
                "score": c.score,
                "is_relevant": c.is_relevant,
            }
            for c in best_chunks
        ],
        "citations": sorted({f"{c.doc_id} ({c.title})" for c in best_chunks if c.is_relevant}),
        "retrieval_attempts": attempts,
        "sufficient_evidence": any(c.is_relevant for c in best_chunks),
        "rag_retries_used": max(0, len(attempts) - 1),
        "strategy": strategy,
        "embedding_backend": embedder.backend_name if embedder else None,
        "embedding_fallback": embedder.fallback_used if embedder else False,
    }
