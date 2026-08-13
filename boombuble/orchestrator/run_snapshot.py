"""Secret-free, deterministic execution snapshots for canvas tasks."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from boombuble.config import get_settings
from boombuble.media.model_catalog import get_image_model_spec, get_video_model_spec
from boombuble.orchestrator.canvas_runtime import (
    redact_sensitive_text,
    snapshot_reference,
)
from boombuble.orchestrator.node_execution import NodeExecutionRequest
from boombuble.provider_config import (
    effective_config,
    get_provider_override,
    is_sensitive_config_key,
    provider_runtime_snapshot,
)

SNAPSHOT_SCHEMA_VERSION = 2

_ASPECT_TO_IMAGE_SIZE: dict[str, str] = {
    "9:16": "1440x2560",
    "16:9": "2560x1440",
    "1:1": "2048x2048",
    "3:4": "1728x2304",
    "4:3": "2304x1728",
    "2:3": "1536x2304",
    "3:2": "2304x1536",
}


def _capability(kind: str) -> str:
    return {
        "gen_image": "image",
        "gen_video": "video",
        "tts": "tts",
        "text": "local",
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
    return is_sensitive_config_key(key)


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


def _provider_adapter_config(
    provider: str,
    capability: str,
    adapter: str | None,
    config: dict[str, Any],
    override: dict[str, Any] | None,
) -> dict[str, Any]:
    """Pin protocol-specific public values without persisting credentials."""

    if provider != "tencent" or capability != "image" or not adapter:
        return {}
    settings = get_settings()
    public = config.get("config") if isinstance(config.get("config"), dict) else {}
    region = str(public.get("region") or settings.tencent_image_region)
    configured_base = str(config.get("base_url") or "")
    if adapter == "tencent_tokenhub":
        return {
            "base_url": configured_base or settings.tencent_tokenhub_base_url,
            "region": region,
        }
    if adapter == "tencent_aiart":
        # A database row may intentionally point AIArt at a private gateway.
        # Do not inherit Hunyuan's environment endpoint when the row left its
        # endpoint empty, and never infer the API version from Hunyuan's
        # legacy `config.version` field.
        override_base = str((override or {}).get("base_url") or "")
        aiart_override_base = (
            override_base
            if "hunyuan.tencentcloudapi.com" not in override_base.lower()
            else ""
        )
        return {
            "base_url": str(
                aiart_override_base
                or public.get("aiart_base_url")
                or settings.tencent_aiart_base_url
            ),
            "api_version": str(public.get("aiart_version") or settings.tencent_aiart_version),
            "region": region,
        }
    return {
        "base_url": configured_base or settings.tencent_image_base_url,
        "api_version": str(
            public.get("hunyuan_version") or public.get("version") or settings.tencent_image_version
        ),
        "region": region,
    }


def build_provider_execution_snapshot(
    provider: str,
    capability: str,
    model: str | None = None,
) -> dict[str, Any]:
    """Build the immutable, secret-free provider contract for one execution."""

    selected_provider = str(provider or "").strip().lower()
    if capability == "local" or not selected_provider:
        return {
            "name": selected_provider or "local",
            "capability": capability,
            "model": model,
            "adapter": None,
            "config_version": 0,
            "source": "local",
            "config_id": None,
            "verified_at_enqueue": True,
            "base_url": None,
            "config": {},
            "adapter_config": {},
        }

    runtime = provider_runtime_snapshot().get(capability, {})
    runtime_matches_provider = str(runtime.get("provider") or "") == selected_provider
    override = get_provider_override(selected_provider, capability)
    config = effective_config(selected_provider, capability)
    selected_model = (
        str(
            model
            or config.get("default_model")
            or (runtime.get("model") if runtime_matches_provider else "")
            or ""
        )
        or None
    )
    adapter = _execution_adapter(
        selected_provider,
        capability,
        selected_model,
        config,
    )
    adapter_config = _provider_adapter_config(
        selected_provider,
        capability,
        adapter,
        config,
        override,
    )
    base_url = str(adapter_config.get("base_url") or config.get("base_url") or "")
    return _safe_snapshot(
        {
            "name": selected_provider,
            "capability": capability,
            "model": selected_model,
            "adapter": adapter,
            "config_version": int(
                (override or {}).get("version")
                or (runtime.get("config_version") if runtime_matches_provider else 0)
                or 0
            ),
            "source": "database" if override else "environment",
            "config_id": (
                str(override.get("config_id")) if override and override.get("config_id") else None
            ),
            "verified_at_enqueue": bool(
                not override
                or (override.get("enabled", True) and override.get("last_test_status") == "success")
            ),
            "base_url": snapshot_reference(base_url) or None,
            "config": _stable(config.get("config") or {}),
            "adapter_config": _stable(adapter_config),
        }
    )


def resolve_execution_request(
    request: NodeExecutionRequest,
    *,
    provider_snapshot: dict[str, Any] | None = None,
) -> NodeExecutionRequest:
    """Resolve user-omitted execution semantics once, at the enqueue boundary."""

    capability = _capability(request.kind)
    if capability == "local":
        return request.model_copy(update={"provider": "local", "model": None})
    runtime = provider_runtime_snapshot().get(capability, {})
    pinned = provider_snapshot if isinstance(provider_snapshot, dict) else {}
    provider = (
        str(
            pinned.get("name")
            or pinned.get("provider")
            or request.provider
            or runtime.get("provider")
            or ""
        )
        .strip()
        .lower()
    )
    config = effective_config(provider, capability) if provider and not pinned else {}
    model = (
        str(
            pinned.get("model")
            or request.model
            or config.get("default_model")
            or (runtime.get("model") if str(runtime.get("provider") or "") == provider else "")
            or ""
        )
        or None
    )
    updates: dict[str, Any] = {"provider": provider or None, "model": model}
    settings = get_settings()

    if request.kind == "gen_image":
        spec = get_image_model_spec(model, provider)
        resolutions = [str(item) for item in (spec or {}).get("resolutions") or []]
        raw_size = str(request.image_size or "").strip()
        if provider == "apimart" and raw_size in resolutions:
            resolved_size = raw_size
        elif raw_size and "x" in raw_size.lower():
            resolved_size = raw_size
        else:
            ratio = str(request.aspect_ratio or "").strip().replace("：", ":")
            resolved_size = _ASPECT_TO_IMAGE_SIZE.get(ratio, settings.volc_image_size)
        updates["image_size"] = resolved_size
    elif request.kind == "gen_video":
        spec = get_video_model_spec(model, provider)
        updates["aspect_ratio"] = (
            str(request.aspect_ratio or settings.volc_video_ratio or "9:16")
            .strip()
            .replace("：", ":")
        )
        updates["duration_sec"] = int(
            request.duration_sec
            or (spec or {}).get("default_duration")
            or settings.volc_video_duration_sec
        )
        resolutions = [str(item) for item in (spec or {}).get("resolutions") or []]
        updates["video_resolution"] = str(
            request.video_resolution
            or (spec or {}).get("default_resolution")
            or (resolutions[0] if resolutions else "")
            or settings.volc_video_resolution
        )
    return request.model_copy(update=updates)


def build_run_snapshot(
    request: NodeExecutionRequest,
    *,
    force: bool = False,
    provider_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an audit/cache payload without credentials or process-only fields."""

    request = resolve_execution_request(request, provider_snapshot=provider_snapshot)
    capability = _capability(request.kind)
    provider = str(request.provider or ("local" if capability == "local" else ""))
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
    resolved_provider = (
        _stable(dict(provider_snapshot))
        if isinstance(provider_snapshot, dict)
        else build_provider_execution_snapshot(provider, capability, request.model)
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
