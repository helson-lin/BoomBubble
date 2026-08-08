"""Deterministic primitives for safe manual-canvas execution."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any

MAX_NODE_RUN_HISTORY = 20


def sanitize_run_message(message: str) -> str:
    value = " ".join(str(message or "").split())
    patterns = (
        (
            r"(?i)([\"']?(?:authorization|api[_ -]?key|secret[_ -]?(?:id|key))"
            r"[\"']?\s*[:=]\s*)([\"']?)(?:bearer\s+)?[^\"'\s,;}]+([\"']?)",
            r"\1\2[REDACTED]\3",
        ),
        (r"\bsk-[A-Za-z0-9_-]{8,}\b", "[REDACTED]"),
    )
    for pattern, replacement in patterns:
        value = re.sub(pattern, replacement, value)
    return value[:500]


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
    task_id: str | None = None,
    duration_ms: int | None = None,
    cost_cny: float | None = None,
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
        "taskId": task_id,
        "durationMs": duration_ms,
        "costCny": cost_cny,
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
        "kind": kind,
        "prompt": prompt,
        "content": content,
        "modelProvider": model_provider,
        "model": model,
        "variantCount": variant_count,
        "parentUris": sorted(set(parent_uris)),
        "parentArtifactIds": sorted(set(parent_artifact_ids)),
        "referenceUris": sorted(set(reference_uris)),
        "styleLock": style_lock,
        "settings": settings,
    }
