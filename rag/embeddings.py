"""Local embedding provider using Sentence Transformers with fast cache check & deterministic fallback."""

from __future__ import annotations

import hashlib
import math
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.config import Settings, get_settings
from core.logging_config import get_logger

logger = get_logger("resolveai.rag.embeddings")


def _hf_model_cached(model_name: str) -> bool:
    """Check whether HuggingFace cache already holds the model without importing torch."""
    hf_home = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
    hub_dir = hf_home / "hub"
    if not hub_dir.exists():
        return False
    slug = model_name.replace("/", "--")
    return any(slug in p.name for p in hub_dir.iterdir() if p.is_dir())


class LocalEmbeddingProvider:
    """Provides 384-dimensional local embeddings for ChromaDB."""

    def __init__(self, model_name: str | None = None, *, settings: Settings | None = None) -> None:
        cfg = settings or get_settings()
        self.provider = cfg.embedding_provider.lower()
        self.model_name = model_name or cfg.embedding_model
        self.allow_fallback = cfg.allow_hash_embedding_fallback
        self._model: Any = None
        self.backend_name: str = "uninitialized"
        self.revision = cfg.embedding_revision
        self._load_model()

    @property
    def fallback_used(self) -> bool:
        return self.provider != "hash" and self._model is None

    @property
    def identity(self) -> dict[str, str | int]:
        if self._model is None:
            return {"embedding_backend": self.backend_name, "embedding_model": "sha256-ngram",
                    "embedding_revision": "1", "embedding_dimensions": 384}
        model_config = self._model[0].auto_model.config
        return {"embedding_backend": self.backend_name, "embedding_model": self.model_name,
                "embedding_revision": getattr(model_config, "_commit_hash", None) or self.revision or "unversioned",
                "embedding_dimensions": int(self._model.get_sentence_embedding_dimension())}

    def _load_model(self) -> None:
        if self.provider == "hash":
            self._model = None
            self.backend_name = "deterministic-hash-384"
            return

        try_download = os.environ.get("RESOLVEAI_TRY_HF_DOWNLOAD", "false").lower() == "true"
        is_cached = _hf_model_cached(self.model_name)

        if not is_cached and not try_download and self.allow_fallback:
            self._model = None
            self.backend_name = "deterministic-hash-384"
            logger.info(
                "Using fast deterministic hash embeddings (SentenceTransformer model not cached locally)",
                extra={"structured": {"model": self.model_name}},
            )
            return

        try:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(
                self.model_name,
                local_files_only=not try_download,
                revision=self.revision,
            )
            self.backend_name = f"sentence-transformers:{self.model_name}"
            logger.info(
                "Loaded SentenceTransformer",
                extra={"structured": {"model": self.model_name}},
            )
        except Exception as exc:
            if not self.allow_fallback:
                raise RuntimeError(
                    f"Failed to load SentenceTransformer '{self.model_name}' and fallback disabled: {exc}"
                ) from exc
            self._model = None
            self.backend_name = "deterministic-hash-384"
            logger.warning(
                "Using deterministic hash embedding fallback",
                extra={"structured": {"reason": str(exc)}},
            )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of documents."""
        if not texts:
            return []
        if self._model is not None:
            vectors = self._model.encode(texts, normalize_embeddings=True)
            return [vec.tolist() for vec in vectors]
        return [self._hash_embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query string."""
        return self.embed_documents([text])[0]

    @staticmethod
    def _hash_embed(text: str, dim: int = 384) -> list[float]:
        """Deterministic normalized n-gram/token hash embedding for offline fallback."""
        vec = [0.0] * dim
        tokens = re.findall(r"[a-z0-9_]+", text.lower())
        grams: list[str] = list(tokens)
        for tok in tokens:
            if len(tok) >= 3:
                grams.extend(tok[i : i + 3] for i in range(len(tok) - 2))
        if not grams:
            grams = ["empty"]
        for gram in grams:
            digest = hashlib.sha256(gram.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "little") % dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


@lru_cache(maxsize=3)
def _cached_provider(provider: str, model: str, revision: str | None, fallback: bool) -> LocalEmbeddingProvider:
    cfg = get_settings().model_copy(update={"embedding_provider": provider, "embedding_model": model,
                                           "embedding_revision": revision, "allow_hash_embedding_fallback": fallback})
    return LocalEmbeddingProvider(settings=cfg)


def get_embedding_provider() -> LocalEmbeddingProvider:
    """Return singleton embedding provider."""
    cfg = get_settings()
    return _cached_provider(cfg.embedding_provider, cfg.embedding_model, cfg.embedding_revision,
                            cfg.allow_hash_embedding_fallback)
