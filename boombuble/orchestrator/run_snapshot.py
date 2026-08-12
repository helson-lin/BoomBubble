"""Secret-free, deterministic execution snapshots for canvas tasks."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from boombuble.config import get_settings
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


def _snapshot_input_media(
    value: Any,
    *,
    key: str = "",
    bind_credentials: bool = False,
) -> Any:
    """Normalize expiring media references before hashing and persistence."""

    if isinstance(value, dict):
        return {
            str(item_key): _snapshot_input_media(
                item_value,
                key=str(item_key),
                bind_credentials=bind_credentials,
            )
            for item_key, item_value in value.items()
        }
    if isinstance(value, list):
        return [
            _snapshot_input_media(
                item,
                key=key,
                bind_credentials=bind_credentials,
            )
            for item in value
        ]
    normalized_key = key.lower().replace("-", "_")
    if isinstance(value, str) and (
        normalized_key.endswith("uri") or normalized_key.endswith("url")
    ):
        return snapshot_reference(value, bind_credentials=bind_credentials)
    return value


def _execution_adapter(
    provider: str,
    capability: str,
    model: str | None,
    config: dict[str, Any],
) -> str | None:
    """Pin protocol selection when one provider exposes incompatible APIs."""

    if provider != "tencent" or capability != "image":
        return None
    if config.get("api_key"):
        return "tencent_tokenhub"
    if model in {"hy-image-lite", "hy-image-v3.0"}:
        return "tencent_aiart"
    return "tencent_hunyuan"


def build_run_snapshot(
    request: NodeExecutionRequest,
    *,
    force: bool = False,
    provider_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an audit/cache payload without credentials or process-only fields."""

    capability = _capability(request.kind)
    runtime = provider_runtime_snapshot().get(capability, {}) if capability != "local" else {}
    provider = str(
        request.provider or runtime.get("provider") or ("local" if capability == "local" else "")
    )
    runtime_matches_provider = str(runtime.get("provider") or "") == provider
    override = get_provider_override(provider, capability) if capability != "local" else None
    config = effective_config(provider, capability) if provider and capability != "local" else {}
    version = int(
        (override or {}).get("version")
        or (runtime.get("config_version") if runtime_matches_provider else 0)
        or 0
    )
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
    normalized_input_media = _snapshot_input_media(request.input_media)
    request_data["input_media"] = normalized_input_media
    selected_model = (
        request.model
        or config.get("default_model")
        or (runtime.get("model") if runtime_matches_provider else None)
    )
    adapter = _execution_adapter(provider, capability, selected_model, config)
    base_url = snapshot_reference(config.get("base_url") or "") or None
    if adapter == "tencent_aiart":
        base_url = get_settings().tencent_aiart_base_url
    resolved_provider = (
        _stable(dict(provider_snapshot))
        if isinstance(provider_snapshot, dict)
        else {
            "name": provider,
            "capability": capability,
            "model": selected_model,
            "adapter": adapter,
            "config_version": version,
            "source": "local"
            if capability == "local"
            else "database"
            if override
            else "environment",
            "verified_at_enqueue": bool(
                capability == "local"
                or not override
                or (override.get("enabled", True) and override.get("last_test_status") == "success")
            ),
            "base_url": base_url,
            "config": _stable(config.get("config") or {}),
        }
    )
    payload = {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "kind": request.kind,
        "node_id": request.node_id,
        "force": bool(force),
        "request": _stable(request_data),
        "provider": resolved_provider,
        "upstream": {
            "uris": sorted({snapshot_reference(item) for item in request.parent_uris if item}),
            "artifact_ids": sorted(set(request.parent_artifact_ids)),
            "references": sorted(
                {snapshot_reference(item) for item in request.reference_uris if item}
            ),
            "media": _stable(normalized_input_media),
        },
    }
    fingerprint_request = {
        **request_data,
        "parent_uris": sorted(
            {
                snapshot_reference(item, bind_credentials=True)
                for item in request.parent_uris
                if item
            }
        ),
        "reference_uris": sorted(
            {
                snapshot_reference(item, bind_credentials=True)
                for item in request.reference_uris
                if item
            }
        ),
        "input_media": _snapshot_input_media(
            request.input_media,
            bind_credentials=True,
        ),
    }
    fingerprint_payload = {key: value for key, value in payload.items() if key != "force"}
    fingerprint_payload["request"] = _stable(fingerprint_request)
    fingerprint_payload["upstream"] = {
        "uris": fingerprint_request["parent_uris"],
        "artifact_ids": sorted(set(request.parent_artifact_ids)),
        "references": fingerprint_request["reference_uris"],
        "media": _stable(fingerprint_request["input_media"]),
    }
    encoded = json.dumps(
        fingerprint_payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    fingerprint = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    safe_payload = _safe_snapshot(payload)
    safe_payload["input_fingerprint"] = fingerprint
    return safe_payload
