"""Structured JSON Logging with Correlation ID Propagation and Secret Scrubbing."""

from __future__ import annotations

import contextvars
from datetime import datetime, timezone
import json
import logging
import os
from typing import Any, Dict, Optional

from packages.config.settings import sanitize_error_message


_correlation_id_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "terra_correlation_id", default=None
)


def set_correlation_id(correlation_id: Optional[str]) -> contextvars.Token:
    """Bind request/trace correlation ID to current execution context."""
    return _correlation_id_var.set(correlation_id)


def get_correlation_id() -> Optional[str]:
    """Retrieve active correlation ID from current execution context."""
    return _correlation_id_var.get()


def clear_correlation_id(token: Optional[contextvars.Token] = None) -> None:
    """Reset correlation ID in current execution context."""
    if token is not None:
        _correlation_id_var.reset(token)
    else:
        _correlation_id_var.set(None)


class StructuredJSONFormatter(logging.Formatter):
    """Formats log records as single-line JSON with timestamp, severity, correlation ID, and secret scrubbing."""

    def __init__(self, service: str = "terra-trace", environment: Optional[str] = None) -> None:
        super().__init__()
        self.service = service
        self.environment = environment or os.getenv("ENVIRONMENT") or os.getenv("TERRA_ENV") or "test"

    def format(self, record: logging.LogRecord) -> str:
        raw_message = record.getMessage()
        safe_message = sanitize_error_message(raw_message)

        payload: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": record.levelname,
            "service": self.service,
            "environment": self.environment,
            "logger": record.name,
            "correlation_id": getattr(record, "correlation_id", None) or get_correlation_id(),
            "message": safe_message,
        }

        for extra_key in ("operation", "request_id", "duration_ms", "error_category", "status_code"):
            val = getattr(record, extra_key, None)
            if val is not None:
                payload[extra_key] = val

        if record.exc_info:
            exc_text = self.formatException(record.exc_info)
            payload["exception"] = sanitize_error_message(exc_text)

        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_structured_logging(
    level: str = "INFO",
    service: str = "terra-trace",
    environment: Optional[str] = None,
) -> None:
    """Attach StructuredJSONFormatter to root logger cleanly without duplicating handlers."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    formatter = StructuredJSONFormatter(service=service, environment=environment)

    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        root.addHandler(handler)
    else:
        for handler in root.handlers:
            handler.setFormatter(formatter)
