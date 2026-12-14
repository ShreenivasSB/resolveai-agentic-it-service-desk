"""Application configuration managed through environment variables."""

from __future__ import annotations

import os
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM & Operating Mode
    llm_mode: Literal["mock", "live"] = Field(default="mock", alias="RESOLVEAI_LLM_MODE")
    llm_provider: Literal["gemini", "ollama"] = Field(
        default="gemini", alias="RESOLVEAI_LLM_PROVIDER"
    )
    google_api_key: str | None = Field(default=None, alias="GOOGLE_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="RESOLVEAI_GEMINI_MODEL")
    ollama_base_url: str = Field(
        default="http://localhost:11434", alias="RESOLVEAI_OLLAMA_BASE_URL"
    )
    ollama_model: str = Field(default="llama3.2", alias="RESOLVEAI_OLLAMA_MODEL")

    # Embeddings & RAG
    embedding_provider: str = Field(
        default="sentence-transformers", alias="RESOLVEAI_EMBEDDING_PROVIDER"
    )
    embedding_model: str = Field(
        default="all-MiniLM-L6-v2", alias="RESOLVEAI_EMBEDDING_MODEL"
    )
    allow_hash_embedding_fallback: bool = Field(
        default=True, alias="RESOLVEAI_ALLOW_HASH_EMBEDDING_FALLBACK"
    )
    embedding_revision: str | None = Field(default=None, alias="RESOLVEAI_EMBEDDING_REVISION")
    retrieval_strategy: Literal["vector", "bm25", "hybrid"] = Field(
        default="bm25", alias="RESOLVEAI_RETRIEVAL_STRATEGY"
    )

    # Storage paths
    db_path: str = Field(default="data/resolveai.db", alias="RESOLVEAI_DB_PATH")
    checkpoint_db_path: str = Field(
        default="data/checkpoints.db", alias="RESOLVEAI_CHECKPOINT_DB_PATH"
    )
    chroma_dir: str = Field(default="data/chroma_db", alias="RESOLVEAI_CHROMA_DIR")

    # API & Security
    api_host: str = Field(default="127.0.0.1", alias="RESOLVEAI_API_HOST")
    api_port: int = Field(default=8000, alias="RESOLVEAI_API_PORT")
    api_base_url: str = Field(
        default="http://127.0.0.1:8000", alias="RESOLVEAI_API_BASE_URL"
    )
    auth_enabled: bool = Field(default=True, alias="RESOLVEAI_AUTH_ENABLED")
    api_tokens: str = Field(
        default=(
            "dev-employee-token:employee:EMP001,"
            "dev-employee2-token:employee:EMP002,"
            "dev-reviewer-token:reviewer:IT-ADMIN-01,"
            "dev-admin-token:admin:IT-ADMIN-01"
        ),
        alias="RESOLVEAI_API_TOKENS",
    )
    max_complaint_length: int = Field(default=2000, alias="RESOLVEAI_MAX_COMPLAINT_LENGTH")

    # Safety & Workflow limits
    max_iterations: int = Field(default=12, alias="RESOLVEAI_MAX_ITERATIONS")
    max_retries: int = Field(default=2, alias="RESOLVEAI_MAX_RETRIES")
    max_rag_retries: int = Field(default=2, alias="RESOLVEAI_MAX_RAG_RETRIES")
    tool_timeout_seconds: float = Field(default=5.0, alias="RESOLVEAI_TOOL_TIMEOUT_SECONDS")
    llm_timeout_seconds: float = Field(default=30.0, alias="RESOLVEAI_LLM_TIMEOUT_SECONDS")
    llm_max_retries: int = Field(default=2, ge=0, le=5, alias="RESOLVEAI_LLM_MAX_RETRIES")
    llm_max_output_tokens: int = Field(default=1024, ge=128, alias="RESOLVEAI_LLM_MAX_OUTPUT_TOKENS")
    approval_ttl_minutes: int = Field(default=30, ge=1, le=1440, alias="RESOLVEAI_APPROVAL_TTL_MINUTES")

    @property
    def approval_ttl(self) -> timedelta:
        return timedelta(minutes=self.approval_ttl_minutes)

    # Optional LangSmith
    langchain_tracing_v2: bool = Field(default=False, alias="LANGCHAIN_TRACING_V2")
    langchain_api_key: str | None = Field(default=None, alias="LANGCHAIN_API_KEY")
    langchain_project: str = Field(default="ResolveAI", alias="LANGCHAIN_PROJECT")

    def resolve_path(self, raw_path: str) -> Path:
        """Resolve relative paths against the repository root."""
        p = Path(raw_path)
        if not p.is_absolute():
            p = BASE_DIR / p
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def sqlite_url(self) -> str:
        """Return SQLAlchemy SQLite connection URL."""
        path = self.resolve_path(self.db_path)
        return f"sqlite:///{path.as_posix()}"

    @property
    def checkpoint_sqlite_path(self) -> str:
        """Return path string for LangGraph SqliteSaver."""
        return str(self.resolve_path(self.checkpoint_db_path))

    @property
    def chroma_path(self) -> str:
        """Return directory path for ChromaDB."""
        p = Path(self.chroma_dir)
        if not p.is_absolute():
            p = BASE_DIR / p
        p.mkdir(parents=True, exist_ok=True)
        return str(p)

    @property
    def is_live_ai(self) -> bool:
        """Whether live LLM mode is active and configured."""
        if self.llm_mode != "live":
            return False
        if self.llm_provider == "gemini":
            return bool(self.google_api_key and self.google_api_key.strip())
        if self.llm_provider == "ollama":
            return True
        return False

    def effective_mode_label(self) -> str:
        """Human-readable runtime mode label clearly distinguishing mock vs live."""
        if self.llm_mode == "live":
            if self.llm_provider == "gemini" and (
                not self.google_api_key or not self.google_api_key.strip()
            ):
                return "live unavailable (missing GOOGLE_API_KEY)"
            model_name = (
                self.gemini_model if self.llm_provider == "gemini" else self.ollama_model
            )
            return f"live ({self.llm_provider}:{model_name})"
        return "mock (deterministic offline)"

    def parse_token_map(self) -> dict[str, dict[str, str]]:
        """Parse token:role:user_id entries into a lookup dictionary."""
        tokens: dict[str, dict[str, str]] = {}
        for item in self.api_tokens.split(","):
            item = item.strip()
            if not item:
                continue
            parts = item.split(":")
            if len(parts) >= 3:
                token, role, user_id = parts[0], parts[1], parts[2]
                tokens[token] = {"role": role, "user_id": user_id}
        return tokens


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear settings cache (useful in tests when env vars change)."""
    get_settings.cache_clear()


def configure_langsmith_env(settings: Settings | None = None) -> bool:
    """Configure LangSmith tracing environment variables if enabled."""
    cfg = settings or get_settings()
    if cfg.langchain_tracing_v2 and cfg.langchain_api_key:
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGCHAIN_API_KEY"] = cfg.langchain_api_key
        os.environ["LANGCHAIN_PROJECT"] = cfg.langchain_project
        return True
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    return False
