"""Bounded, privacy-safe persistence helpers for Agent events."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

_SENSITIVE_KEY = re.compile(
    r"(?:^|[_-])(api[_-]?key|authorization|cookie|password|secret|token)(?:$|[_-])",
    re.IGNORECASE,
)
_DATA_URL = re.compile(r"^data:[^,]*;base64,", re.IGNORECASE)
_MAX_STRING = 2000
_MAX_ITEMS = 50
_MAX_DEPTH = 6
_MAX_ENCODED = 16_000


def _safe_url(value: str) -> str:
    """Remove credentials, query strings and fragments from HTTP URLs."""

    try:
        parsed = urlsplit(value)
    except ValueError:
        return "[redacted-url]"
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return value
    hostname = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port is not None else ""
    return urlunsplit((parsed.scheme, f"{hostname}{port}", parsed.path, "", ""))


def sanitize_agent_payload(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact secrets and large/private payloads before persistence."""

    if _depth >= _MAX_DEPTH:
        return "[truncated-depth]"
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for index, (raw_key, raw_value) in enumerate(value.items()):
            if index >= _MAX_ITEMS:
                sanitized["_truncated"] = True
                break
            key = str(raw_key)[:200]
            if _SENSITIVE_KEY.search(key):
                sanitized[key] = "[redacted]"
            else:
                sanitized[key] = sanitize_agent_payload(raw_value, _depth=_depth + 1)
        return sanitized
    if isinstance(value, (list, tuple, set)):
        items = list(value)
        sanitized = [
            sanitize_agent_payload(item, _depth=_depth + 1)
            for item in items[:_MAX_ITEMS]
        ]
        if len(items) > _MAX_ITEMS:
            sanitized.append("[truncated-items]")
        return sanitized
    if isinstance(value, bytes):
        return f"[redacted-bytes:{len(value)}]"
    if isinstance(value, str):
        if _DATA_URL.match(value):
            return "[redacted-data-url]"
        safe = _safe_url(value)
        return safe if len(safe) <= _MAX_STRING else safe[:_MAX_STRING] + "…"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:_MAX_STRING]


def bounded_agent_payload(value: Any) -> dict[str, Any]:
    """Return a redacted dictionary whose encoded form has a hard size bound."""

    sanitized = sanitize_agent_payload(value)
    if not isinstance(sanitized, dict):
        sanitized = {"summary": sanitized}
    encoded = json.dumps(sanitized, ensure_ascii=False, default=str)
    if len(encoded) <= _MAX_ENCODED:
        return sanitized
    return {"summary": encoded[:_MAX_ENCODED] + "…", "truncated": True}
