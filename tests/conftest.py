"""Shared Pytest fixtures providing isolated SQLite, checkpoint, and ChromaDB paths."""

from __future__ import annotations

from pathlib import Path

import pytest

from agents.graph import reset_checkpointer_cache
from core.config import reset_settings_cache
from database.connection import reset_engine_cache
from rag.ingestion import ingest_knowledge_base
from simulation.environment import reset_simulated_environment, set_fault_config


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Create an isolated temporary SQLite DB, checkpoint DB, and ChromaDB per test."""
    db_file = tmp_path / "test_resolveai.db"
    ckpt_file = tmp_path / "test_checkpoints.db"
    chroma_dir = tmp_path / "test_chroma"

    monkeypatch.setenv("RESOLVEAI_LLM_MODE", "mock")
    monkeypatch.setenv("RESOLVEAI_DB_PATH", str(db_file))
    monkeypatch.setenv("RESOLVEAI_CHECKPOINT_DB_PATH", str(ckpt_file))
    monkeypatch.setenv("RESOLVEAI_CHROMA_DIR", str(chroma_dir))
    monkeypatch.setenv("RESOLVEAI_AUTH_ENABLED", "true")
    monkeypatch.setenv("RESOLVEAI_ALLOW_HASH_EMBEDDING_FALLBACK", "true")
    monkeypatch.setenv("RESOLVEAI_EMBEDDING_PROVIDER", "hash")
    monkeypatch.setenv("RESOLVEAI_RETRIEVAL_STRATEGY", "vector")

    reset_settings_cache()
    reset_engine_cache()
    reset_checkpointer_cache()
    set_fault_config(None)

    db_url = f"sqlite:///{db_file.as_posix()}"
    reset_simulated_environment(db_url=db_url, force_reset=True)
    ingest_knowledge_base(chroma_dir=str(chroma_dir), rebuild=True)

    yield {
        "db_url": db_url,
        "db_file": db_file,
        "checkpoint_db_path": str(ckpt_file),
        "chroma_dir": str(chroma_dir),
    }

    set_fault_config(None)
    reset_checkpointer_cache()
    reset_engine_cache()
    reset_settings_cache()
