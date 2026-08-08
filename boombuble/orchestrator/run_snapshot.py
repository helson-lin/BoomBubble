"""Secret-free, deterministic execution snapshots for canvas tasks."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from boombuble.orchestrator.canvas_runtime import (
    redact_sensitive_text,
    snapshot_reference,
)
from boombuble.orchestrator.node_execution import NodeExecutionRequest
from boombuble.provider_config import (
    effective_config,
    get_provider_override,
    provider_runtime_snapshot,
)

SNAPSHOT_SCHEMA_VERSION = 1


def _capability(kind: str) -> str:
    return {
        "gen_image": "image",
        "gen_video": "video",
        "tts": "tts",
        "text": "llm",
        "remove_background": "processing",
        "outpaint": "processing",
        "upscale": "processing",
        "inpaint": "processing",
    }.get(kind, "local")


def _stable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _stable(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_stable(item) for item in value]
    return value


def _secret_key(key: str) -> bool:
    normalized = str(key).lower().replace("-", "_").replace(" ", "_")
    return any(
        marker in normalized
        for marker in ("secret", "token", "password", "api_key", "apikey", "authorization")
    )


def _safe_snapshot(value: Any, *, key: str = "") -> Any:
    if _secret_key(key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {
            str(item_key): _safe_snapshot(item_value, key=str(item_key))
            for item_key, item_value in value.items()
        }
    if isinstance(value, list):
        return [_safe_snapshot(item) for item in value]
    if isinstance(value, str):
        return redact_sensitive_text(snapshot_reference(value))
    return value


def build_run_snapshot(request: NodeExecutionRequest, *, force: bool = False) -> dict[str, Any]:
    """Build an audit/cache payload without credentials or process-only fields."""

    capability = _capability(request.kind)
    runtime = provider_runtime_snapshot().get(capability, {}) if capability != "local" else {}
    provider = str(
        request.provider or runtime.get("provider") or ("local" if capability == "local" else "")
    )
    override = get_provider_override(provider, capability) if capability != "local" else None
    config = effective_config(provider, capability) if provider and capability != "local" else {}
    version = int((override or {}).get("version") or runtime.get("config_version") or 0)
    request_data = request.model_dump(mode="json", exclude_none=True)
    request_data.pop("job_id", None)
    request_data.pop("version", None)
    request_data.pop("node_id", None)
    request_data.pop("provider_config_snapshot", None)
    request_data.pop("input_fingerprint", None)
    request_data["parent_uris"] = sorted(
        {snapshot_reference(item) for item in request.parent_uris if item}
    )
    request_data["parent_artifact_ids"] = sorted(set(request.parent_artifact_ids))
    request_data["reference_uris"] = sorted(
        {snapshot_reference(item) for item in request.reference_uris if item}
    )
    payload = {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "kind": request.kind,
        "node_id": request.node_id,
        "force": bool(force),
        "request": _stable(request_data),
        "provider": {
            "name": provider,
            "capability": capability,
            "model": request.model or runtime.get("model") or config.get("default_model"),
            "config_version": version,
            "source": "local"
            if capability == "local"
            else "database"
            if override
            else "environment",
            "base_url": snapshot_reference(config.get("base_url") or "") or None,
            "config": _stable(config.get("config") or {}),
        },
        "upstream": {
            "uris": sorted(
                {snapshot_reference(item) for item in request.parent_uris if item}
            ),
            "artifact_ids": sorted(set(request.parent_artifact_ids)),
            "references": sorted(
                {snapshot_reference(item) for item in request.reference_uris if item}
            ),
            "media": _stable(request.input_media),
        },
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    safe_payload = _safe_snapshot(payload)
    safe_payload["input_fingerprint"] = fingerprint
    return safe_payload
