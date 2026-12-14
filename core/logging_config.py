"""Structured local logging with secret/PII sanitization."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from core.config import BASE_DIR

_SECRET_PATTERNS = [
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
    re.compile(r"(sk-[0-9A-Za-z]{16,})"),
    re.compile(r"(Bearer\s+[0-9A-Za-z\-_.]+)", re.IGNORECASE),
    re.compile(r"(password[\"']?\s*[:=]\s*[\"']?)([^\"'\s,}]+)", re.IGNORECASE),
    re.compile(r"(api[_-]?key[\"']?\s*[:=]\s*[\"']?)([^\"'\s,}]+)", re.IGNORECASE),
    re.compile(r"(token[\"']?\s*[:=]\s*[\"']?)([^\"'\s,}]+)", re.IGNORECASE),
]


def sanitize_text(value: str) -> str:
    """Redact potential credentials, tokens, and passwords from text."""
    sanitized = value
    for pattern in _SECRET_PATTERNS:
        if pattern.groups >= 2:
            sanitized = pattern.sub(r"\1[REDACTED]", sanitized)
        else:
            sanitized = pattern.sub("[REDACTED]", sanitized)
    return sanitized


def sanitize_dict(data: Any) -> Any:
    """Recursively sanitize dictionaries/lists for safe logging."""
    if isinstance(data, dict):
        result: dict[str, Any] = {}
        for k, v in data.items():
            key_lower = str(k).lower()
            if any(s in key_lower for s in ("password", "secret", "api_key", "token")):
                result[k] = "[REDACTED]"
            else:
                result[k] = sanitize_dict(v)
        return result
    if isinstance(data, list):
        return [sanitize_dict(item) for item in data]
    if isinstance(data, str):
        return sanitize_text(data)
    return data


class JsonLineFormatter(logging.Formatter):
    """Emit structured JSON log records without exposing secrets."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": sanitize_text(record.getMessage()),
        }
        extra = getattr(record, "structured", None)
        if isinstance(extra, dict):
            payload["data"] = sanitize_dict(extra)
        if record.exc_info:
            payload["exception"] = sanitize_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def get_logger(name: str = "resolveai") -> logging.Logger:
    """Return configured structured logger."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        log_dir = BASE_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_dir / "resolveai.jsonl", encoding="utf-8")
        file_handler.setFormatter(JsonLineFormatter())
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(JsonLineFormatter())
        logger.addHandler(file_handler)
        logger.addHandler(stream_handler)
        logger.propagate = False
    return logger
