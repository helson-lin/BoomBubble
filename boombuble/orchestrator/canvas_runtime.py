"""Deterministic primitives for safe manual-canvas execution."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MAX_NODE_RUN_HISTORY = 20


def _redact_sensitive_text(message: str) -> str:
    value = str(message or "")
    patterns = (
        (
            r'''(?ix)
            ((?:["']?authorization["']?)\s*[:=]\s*)
            ["']?(?:bearer\s+)?[^\s,;"'}]+["']?
            ''',
            r"\1[REDACTED]",
        ),
        (
            r'''(?ix)
            ((?:["']?(?:api[_ -]?key|secret[_ -]?(?:id|key))["']?)\s*[:=]\s*)
            ["']?[^\s,;"'}]+["']?
            ''',
            r"\1[REDACTED]",
        ),
        (r"\bsk-[A-Za-z0-9_-]{8,}\b", "[REDACTED]"),
    )
    for pattern, replacement in patterns:
        value = re.sub(pattern, replacement, value)
    return value


def sanitize_run_message(message: str) -> str:
    return " ".join(_redact_sensitive_text(message).split())[:500]


def snapshot_reference(value: Any) -> str:
    """Keep durable reference identity without persisting signed query data."""

    raw = str(value or "").strip()
    if not raw:
        return ""
    if raw.startswith(("http://", "https://")):
        parsed = urlsplit(raw)
        volatile_query_keys = {
            "expires",
            "expires_at",
            "signature",
            "token",
            "access_token",
        }
        stable_query = [
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if key.lower() not in volatile_query_keys
            and not key.lower().startswith("x-amz-")
        ]
        return urlunsplit(
            (
                parsed.scheme,
                parsed.netloc,
                parsed.path,
                urlencode(stable_query, doseq=True),
                parsed.fragment,
            )
        )
    return raw


def node_input_fingerprint(payload: dict[str, Any]) -> str:
    """Hash only execution-affecting inputs using a stable JSON encoding."""

    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def append_run_history(
    existing: list[dict[str, Any]] | None,
    *,
    status: str,
    input_fingerprint: str,
    provider: str | None,
    model: str | None,
    config_version: int = 0,
    message: str = "",
    variants: list[dict[str, Any]] | None = None,
    selected_variant_id: str | None = None,
    artifact_ids: list[str] | None = None,
    output_uri: str | None = None,
    remote_url: str | None = None,
    preview_kind: str | None = None,
    content: str | None = None,
    snapshot: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Prepend an immutable, sanitized terminal run record."""

    safe_message = sanitize_run_message(message)
    record = {
        "id": f"run_{datetime.now(UTC).strftime('%Y%m%d%H%M%S%f')}",
        "createdAt": datetime.now(UTC).isoformat(),
        "status": status,
        "inputFingerprint": input_fingerprint,
        "provider": provider,
        "model": model,
        "configVersion": config_version,
        "message": safe_message,
        "variants": list(variants or []),
        "selectedVariantId": selected_variant_id,
        "artifactIds": list(artifact_ids or []),
        "outputUri": output_uri,
        "remoteUrl": remote_url,
        "previewKind": preview_kind,
        "content": content,
        "snapshot": dict(snapshot or {}),
    }
    return [record, *list(existing or [])][:MAX_NODE_RUN_HISTORY]


def execution_payload(
    *,
    kind: str,
    prompt: str,
    content: str | None,
    model_provider: str | None,
    model: str | None,
    variant_count: int,
    parent_uris: list[str],
    parent_artifact_ids: list[str],
    reference_uris: list[str],
    style_lock: str | None,
    settings: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schemaVersion": 1,
        "kind": kind,
        "prompt": prompt,
        "content": content,
        "modelProvider": model_provider,
        "model": model,
        "variantCount": variant_count,
        "parentUris": sorted({snapshot_reference(item) for item in parent_uris if item}),
        "parentArtifactIds": sorted(set(parent_artifact_ids)),
        "referenceUris": sorted({snapshot_reference(item) for item in reference_uris if item}),
        "styleLock": style_lock,
        "settings": settings,
    }


def build_run_snapshot(
    *,
    fingerprint: str,
    payload: dict[str, Any],
    provider: str | None,
    model: str | None,
    config_version: int,
) -> dict[str, Any]:
    """Build the auditable, secret-free input snapshot for one node run."""

    settings = payload.get("settings")
    return {
        "schemaVersion": 1,
        "fingerprint": fingerprint,
        "kind": payload.get("kind"),
        "prompt": _redact_sensitive_text(payload.get("prompt") or ""),
        "content": (
            _redact_sensitive_text(payload.get("content"))
            if payload.get("content") is not None
            else None
        ),
        "provider": provider,
        "model": model,
        "providerConfigVersion": int(config_version or 0),
        "variantCount": payload.get("variantCount") or 1,
        "parameters": dict(settings) if isinstance(settings, dict) else {},
        "references": {
            "parentUris": [
                snapshot_reference(item) for item in payload.get("parentUris") or []
            ],
            "parentArtifactIds": list(payload.get("parentArtifactIds") or []),
            "referenceUris": [
                snapshot_reference(item) for item in payload.get("referenceUris") or []
            ],
        },
        "styleLock": payload.get("styleLock"),
    }
