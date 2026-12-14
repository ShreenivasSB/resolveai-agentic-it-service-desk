"""Markdown knowledge base ingestion into ChromaDB with metadata."""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from core.config import BASE_DIR, get_settings
from core.logging_config import get_logger
from rag.embeddings import get_embedding_provider

logger = get_logger("resolveai.rag.ingestion")

COLLECTION_NAME = "resolveai_knowledge_base"


def _compatible_collection(client):
    identity = get_embedding_provider().identity
    if identity["embedding_revision"] == "unversioned":
        raise RuntimeError("Set RESOLVEAI_EMBEDDING_REVISION to a stable model version before indexing.")
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME, metadata={"hnsw:space": "cosine", **identity}, embedding_function=None,
    )
    existing = collection.metadata or {}
    if any(existing.get(key) != value for key, value in identity.items()):
        raise RuntimeError("Incompatible knowledge index. Run python -m rag.ingestion --rebuild for the active embedding backend.")
    return collection


def parse_markdown_document(file_path: Path) -> tuple[dict[str, Any], str]:
    """Parse YAML-like frontmatter metadata and body from a Markdown KB file."""
    raw = file_path.read_text(encoding="utf-8")
    meta: dict[str, Any] = {
        "doc_id": file_path.stem.split("_")[0],
        "title": file_path.stem,
        "category": "general",
        "version": "1.0",
        "last_updated": "2026-01-01",
        "synthetic": True,
        "source_file": file_path.name,
    }
    body = raw
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw, re.DOTALL)
    if match:
        frontmatter, body = match.group(1), match.group(2)
        for line in frontmatter.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                key = k.strip()
                val = v.strip().strip('"').strip("'")
                if key == "synthetic":
                    meta[key] = val.lower() == "true"
                else:
                    meta[key] = val
    return meta, body.strip()


def chunk_markdown(body: str, max_chars: int = 900) -> list[str]:
    """Split markdown document by section headers into clean, retrievable chunks."""
    sections = re.split(r"(?m)^(?=#{1,3}\s)", body)
    chunks: list[str] = []
    current = ""
    for sec in sections:
        sec = sec.strip()
        if not sec:
            continue
        if len(current) + len(sec) + 2 <= max_chars:
            current = f"{current}\n\n{sec}".strip() if current else sec
        else:
            if current:
                chunks.append(current)
            if len(sec) <= max_chars:
                current = sec
            else:
                # Split oversized sections by paragraph
                for para in sec.split("\n\n"):
                    para = para.strip()
                    if para:
                        chunks.append(para[:max_chars])
                current = ""
    if current:
        chunks.append(current)
    return chunks or [body[:max_chars]]


def get_chroma_collection(chroma_dir: str | None = None):
    """Return persistent ChromaDB collection for knowledge base."""
    path = chroma_dir or get_settings().chroma_path
    client = chromadb.PersistentClient(
        path=path,
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    return _compatible_collection(client)


def ingest_knowledge_base(
    kb_dir: Path | None = None,
    chroma_dir: str | None = None,
    *,
    rebuild: bool = False,
) -> dict[str, Any]:
    """Ingest all Markdown KB documents into ChromaDB."""
    docs_dir = kb_dir or (BASE_DIR / "knowledge_base")
    path = chroma_dir or get_settings().chroma_path
    client = chromadb.PersistentClient(
        path=path,
        settings=ChromaSettings(anonymized_telemetry=False),
    )

    if rebuild:
        try:
            client.delete_collection(COLLECTION_NAME)
        except chromadb.errors.NotFoundError:
            pass

    collection = _compatible_collection(client)

    embedder = get_embedding_provider()
    md_files = sorted(docs_dir.glob("*.md"))
    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[dict[str, Any]] = []

    for md_file in md_files:
        meta, body = parse_markdown_document(md_file)
        chunks = chunk_markdown(body)
        for idx, chunk in enumerate(chunks):
            chunk_id = f"{meta['doc_id']}__chunk_{idx}"
            ids.append(chunk_id)
            documents.append(f"{meta['title']}\n{chunk}")
            metadatas.append(
                {
                    "doc_id": str(meta["doc_id"]),
                    "title": str(meta["title"]),
                    "category": str(meta["category"]),
                    "version": str(meta["version"]),
                    "last_updated": str(meta["last_updated"]),
                    "synthetic": bool(meta["synthetic"]),
                    "source_file": str(meta["source_file"]),
                    "chunk_index": idx,
                }
            )

    if ids:
        embeddings = embedder.embed_documents(documents)
        if any(len(vector) != embedder.identity["embedding_dimensions"] for vector in embeddings):
            raise RuntimeError("Embedding dimensions do not match the configured knowledge index.")
        collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas,
        )

    logger.info(
        "Indexed knowledge base",
        extra={
            "structured": {
                "doc_count": len(md_files),
                "chunk_count": len(ids),
                "embedding_backend": embedder.backend_name,
            }
        },
    )
    return {
        "documents_indexed": len(md_files),
        "chunks_indexed": len(ids),
        "embedding_backend": embedder.backend_name,
        "embedding_fallback": embedder.fallback_used,
        "chroma_path": path,
    }


def main() -> None:
    """CLI entrypoint for indexing the ResolveAI knowledge base."""
    parser = argparse.ArgumentParser(description="Index ResolveAI Markdown KB into ChromaDB.")
    parser.add_argument("--rebuild", action="store_true", help="Rebuild collection from scratch.")
    args = parser.parse_args()
    stats = ingest_knowledge_base(rebuild=args.rebuild)
    print(f"Knowledge base indexed successfully: {stats}")


if __name__ == "__main__":
    main()
