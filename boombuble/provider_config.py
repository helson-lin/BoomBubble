"""Admin-managed provider configuration with environment fallback.

The dashboard stores provider credentials encrypted in Postgres. Runtime
processes call :func:`refresh_provider_overrides` at their async boundaries;
factories then read the in-process snapshot without blocking on database I/O.
The environment remains a deployment-safe fallback for existing installs.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.config import get_settings
from boombuble.db.models import ProviderConfig
from boombuble.media.apimart_catalog import apimart_documented_models
from boombuble.media.minimax_catalog import minimax_documented_models

CAPABILITIES = ("llm", "image", "video", "tts", "processing")
PROVIDER_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {"provider": "volcengine", "label": "火山方舟", "capability": "llm"},
    {"provider": "tencent", "label": "腾讯混元", "capability": "llm"},
    {"provider": "newapi", "label": "NewAPI", "capability": "llm"},
    {"provider": "apimart", "label": "APIMart", "capability": "llm"},
    {"provider": "minimax", "label": "MiniMax", "capability": "llm"},
    {"provider": "deepseek", "label": "DeepSeek", "capability": "llm"},
    {"provider": "volcengine", "label": "火山方舟", "capability": "image"},
    {"provider": "tencent", "label": "腾讯混元", "capability": "image"},
    {"provider": "minimax", "label": "MiniMax", "capability": "image"},
    {"provider": "newapi", "label": "NewAPI", "capability": "image"},
    {"provider": "apimart", "label": "APIMart", "capability": "image"},
    {"provider": "volcengine", "label": "火山方舟", "capability": "video"},
    {"provider": "tencent", "label": "腾讯云", "capability": "video"},
    {"provider": "minimax", "label": "MiniMax", "capability": "video"},
    {"provider": "apimart", "label": "APIMart", "capability": "video"},
    {"provider": "tencent", "label": "腾讯云", "capability": "tts"},
    {"provider": "runninghub", "label": "RunningHub", "capability": "processing"},
)

_OVERRIDES: dict[tuple[str, str], dict[str, Any]] = {}


def _key() -> bytes:
    settings = get_settings()
    secret = settings.provider_config_secret or settings.auth_secret
    return hashlib.sha256(secret.encode("utf-8")).digest()


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(_key()))


def encrypt_secret(value: str) -> str:
    """Encrypt a credential with authenticated Fernet encryption."""

    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value: str | None) -> str:
    if not value:
        return ""
    try:
        encoded = value.encode("ascii")
        decoded = base64.b64decode(encoded, altchars=b"-_", validate=True)
        # Python's permissive URL-safe decoder may otherwise ignore bytes
        # appended after Fernet's padding. Require the exact canonical token.
        if base64.urlsafe_b64encode(decoded) != encoded:
            return ""
        return _fernet().decrypt(encoded).decode("utf-8")
    except (InvalidToken, ValueError, TypeError, UnicodeDecodeError, binascii.Error):
        return ""


def _env_config(provider: str, capability: str) -> dict[str, Any]:
    s = get_settings()
    if capability == "llm":
        base, key, model = s.resolved_llm(provider)
        models = (
            apimart_documented_models("llm")
            if provider == "apimart"
            else minimax_documented_models("llm")
            if provider == "minimax"
            else [model]
            if model
            else []
        )
        return {
            "base_url": base,
            "api_key": key,
            "default_model": model,
            "models": models,
            "configured": bool(base and key and model),
            "is_default": provider == s.llm_provider,
            "config": {},
        }
    if capability == "image":
        tencent_legacy = bool(
            not s.tencent_image_api_key and s.tencent_secret_id and s.tencent_secret_key
        )
        values = {
            "volcengine": (
                s.volc_ark_base_url,
                s.volc_ark_api_key or s.volc_llm_api_key,
                s.volc_image_model,
            ),
            "tencent": (
                s.tencent_image_base_url if tencent_legacy else s.tencent_tokenhub_base_url,
                s.tencent_image_api_key,
                "hunyuan-image" if tencent_legacy else s.tencent_image_model,
            ),
            "minimax": (s.minimax_llm_base_url, s.minimax_llm_api_key, s.minimax_image_model),
            "newapi": (s.newapi_llm_base_url, s.newapi_llm_api_key, s.newapi_image_model),
            "apimart": (s.apimart_base_url, s.apimart_api_key, s.apimart_image_model),
        }
        base, key, model = values.get(provider, ("", "", ""))
        if provider == "tencent":
            configured = bool(
                base and model and (key or (s.tencent_secret_id and s.tencent_secret_key))
            )
            config = {
                "region": s.tencent_image_region,
                **({"version": s.tencent_image_version} if tencent_legacy else {}),
            }
        else:
            configured = bool(base and key and model)
            config = {}
        return {
            "base_url": base,
            "api_key": key,
            "default_model": model,
            "configured": configured,
            "is_default": provider == s.image_provider,
            "config": config,
            "models": (
                apimart_documented_models("image")
                if provider == "apimart"
                else minimax_documented_models("image")
                if provider == "minimax"
                else [
                    *(["hunyuan-image"] if tencent_legacy else []),
                    "hy-image-lite",
                    "hy-image-v3.0",
                ]
                if provider == "tencent"
                else [model]
                if model
                else []
            ),
            "secret_id": s.tencent_secret_id if tencent_legacy else "",
            "secret_key": s.tencent_secret_key if tencent_legacy else "",
        }
    if capability == "video":
        values = {
            "volcengine": (
                s.volc_ark_base_url,
                s.volc_ark_api_key or s.volc_llm_api_key,
                s.volc_video_model,
            ),
            "minimax": (s.minimax_llm_base_url, s.minimax_llm_api_key, s.minimax_video_model),
            "tencent": (s.tencent_video_base_url, "", s.tencent_video_model),
            "apimart": (s.apimart_base_url, s.apimart_api_key, s.apimart_video_model),
        }
        base, key, model = values.get(provider, ("", "", ""))
        if provider == "tencent":
            return {
                "base_url": base,
                "api_key": "",
                "default_model": model,
                "models": [
                    "kling-video-v3",
                    "minimax-video-v2.3",
                    "vidu-video-q3",
                ],
                "configured": bool(
                    s.video_provider == "tencent"
                    and base
                    and model
                    and s.tencent_secret_id
                    and s.tencent_secret_key
                ),
                "is_default": provider == s.video_provider,
                "config": {
                    "region": s.tencent_video_region,
                    "version": s.tencent_video_version,
                },
                "secret_id": s.tencent_secret_id,
                "secret_key": s.tencent_secret_key,
            }
        return {
            "base_url": base,
            "api_key": key,
            "default_model": model,
            "models": (
                apimart_documented_models("video")
                if provider == "apimart"
                else minimax_documented_models("video")
                if provider == "minimax"
                else [model]
                if model
                else []
            ),
            "configured": bool(base and key and model),
            "is_default": provider == s.video_provider,
            "config": {},
        }
    if capability == "tts" and provider == "tencent":
        return {
            "base_url": "",
            "api_key": "",
            "default_model": str(s.tencent_tts_voice_type),
            "configured": bool(s.tencent_secret_id and s.tencent_secret_key),
            "is_default": s.tts_provider == provider,
            "config": {"region": s.tencent_tts_region, "voice_type": s.tencent_tts_voice_type},
            "secret_id": s.tencent_secret_id,
            "secret_key": s.tencent_secret_key,
        }
    if capability == "processing" and provider == "runninghub":
        return {
            "base_url": "https://www.runninghub.cn",
            "api_key": "",
            "default_model": "workflow",
            "configured": False,
            "is_default": False,
            "config": {},
        }
    return {
        "base_url": "",
        "api_key": "",
        "default_model": "",
        "configured": False,
        "is_default": False,
        "config": {},
    }


async def refresh_provider_overrides(session: AsyncSession) -> None:
    rows = (await session.execute(select(ProviderConfig))).scalars().all()
    refreshed: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        refreshed[(row.provider, row.capability)] = {
            "provider": row.provider,
            "capability": row.capability,
            "enabled": row.enabled,
            "version": row.version,
            "is_default": row.is_default,
            "base_url": row.base_url or "",
            "api_key": decrypt_secret(row.api_key_ciphertext),
            "secret_id": decrypt_secret(row.secret_id_ciphertext),
            "secret_key": decrypt_secret(row.secret_key_ciphertext),
            "default_model": row.default_model or "",
            "models": list(row.models_json or []),
            "config": dict(row.config_json or {}),
            "last_test_status": row.last_test_status,
        }
    if refreshed != _OVERRIDES:
        _OVERRIDES.clear()
        _OVERRIDES.update(refreshed)
        clear_runtime_caches()


def clear_provider_overrides() -> None:
    _OVERRIDES.clear()


def get_provider_override(provider: str, capability: str) -> dict[str, Any] | None:
    return _OVERRIDES.get((provider.strip().lower(), capability.strip().lower()))


def get_default_provider(capability: str, fallback: str) -> str:
    for (provider, item_capability), item in _OVERRIDES.items():
        if (
            item_capability == capability
            and item.get("enabled")
            and item.get("is_default")
            and item.get("last_test_status") == "success"
        ):
            return provider
    return fallback


def provider_runtime_snapshot() -> dict[str, dict[str, Any]]:
    """Return a secret-free snapshot suitable for run/task audit records."""

    settings = get_settings()
    fallbacks = {
        "llm": settings.llm_provider,
        "image": settings.image_provider,
        "video": settings.video_provider,
        "tts": settings.tts_provider,
        "processing": "local",
    }
    snapshot: dict[str, dict[str, Any]] = {}
    for capability, fallback in fallbacks.items():
        provider = get_default_provider(capability, fallback)
        config = effective_config(provider, capability)
        override = get_provider_override(provider, capability)
        snapshot[capability] = {
            "provider": provider,
            "model": config.get("default_model") or None,
            "config_version": int((override or {}).get("version") or 0),
            "source": "database" if override else "environment",
        }
    return snapshot


def effective_config(provider: str, capability: str) -> dict[str, Any]:
    env = _env_config(provider, capability)
    override = get_provider_override(provider, capability)
    if not override:
        return env
    merged = {**env, **override}
    for key in ("base_url", "api_key", "secret_id", "secret_key", "default_model"):
        if not override.get(key):
            merged[key] = env.get(key, "")
    if (
        provider == "tencent"
        and capability == "image"
        and override.get("api_key")
        and not override.get("base_url")
    ):
        merged["base_url"] = get_settings().tencent_tokenhub_base_url
    if provider in {"apimart", "minimax"}:
        merged["models"] = list(
            dict.fromkeys(
                [
                    *(override.get("models") or []),
                    *(env.get("models") or []),
                    *([merged["default_model"]] if merged.get("default_model") else []),
                ]
            )
        )
    merged["config"] = {**env.get("config", {}), **override.get("config", {})}
    merged["configured"] = (
        bool(merged.get("api_key") or (merged.get("secret_id") and merged.get("secret_key")))
        and bool(merged.get("default_model") or capability in {"tts", "processing"})
        and bool(merged.get("enabled", True))
    )
    return merged


def _rehydrate_snapshot_value(queued: Any, current: Any) -> Any:
    """Restore redacted credentials while preserving queued public values."""

    if queued == "[REDACTED]":
        return current
    if isinstance(queued, dict):
        current_dict = current if isinstance(current, dict) else {}
        return {
            str(key): _rehydrate_snapshot_value(value, current_dict.get(key))
            for key, value in queued.items()
        }
    if isinstance(queued, list):
        current_list = current if isinstance(current, list) else []
        return [
            _rehydrate_snapshot_value(
                value,
                current_list[index] if index < len(current_list) else None,
            )
            for index, value in enumerate(queued)
        ]
    return queued


def effective_execution_config(
    provider: str,
    capability: str,
    snapshot: dict[str, Any] | None,
) -> dict[str, Any]:
    """Combine a queued public snapshot with current credentials.

    Canvas tasks must keep the base URL, model and provider-specific public
    settings that the user confirmed at enqueue time. Credentials are never
    stored in task JSON, so they are deliberately rehydrated from the current
    managed configuration (which also permits routine key rotation).
    """

    current = effective_config(provider, capability)
    if not snapshot:
        return current
    snapshot_provider = str(snapshot.get("name") or snapshot.get("provider") or "")
    snapshot_capability = str(snapshot.get("capability") or "")
    if snapshot_provider and snapshot_provider != provider:
        raise RuntimeError(f"provider snapshot mismatch: {snapshot_provider}/{provider}")
    if snapshot_capability and snapshot_capability != capability:
        raise RuntimeError(
            f"provider capability snapshot mismatch: {snapshot_capability}/{capability}"
        )

    resolved = dict(current)
    if "base_url" in snapshot:
        resolved["base_url"] = str(snapshot.get("base_url") or "")
    if "model" in snapshot:
        resolved["default_model"] = str(snapshot.get("model") or "")
    if "config" in snapshot:
        resolved["config"] = _rehydrate_snapshot_value(
            snapshot.get("config") if isinstance(snapshot.get("config"), dict) else {},
            current.get("config") if isinstance(current.get("config"), dict) else {},
        )
    adapter = str(snapshot.get("adapter") or "")
    if adapter:
        if (
            provider != "tencent"
            or capability != "image"
            or adapter
            not in {
                "tencent_tokenhub",
                "tencent_aiart",
                "tencent_hunyuan",
            }
        ):
            raise RuntimeError(
                f"unsupported provider execution adapter: {provider}/{capability}/{adapter}"
            )
        if adapter == "tencent_tokenhub":
            if not current.get("api_key"):
                raise RuntimeError("queued Tencent TokenHub task requires a current API key")
            resolved["secret_id"] = ""
            resolved["secret_key"] = ""
        else:
            if not (current.get("secret_id") and current.get("secret_key")):
                raise RuntimeError(
                    "queued Tencent Cloud image task requires current SecretId/SecretKey"
                )
            resolved["api_key"] = ""
        resolved["execution_adapter"] = adapter
    return resolved


def provider_available(provider: str, capability: str) -> bool:
    """Whether a provider may be advertised to ordinary canvas users.

    Environment-only deployments remain backward compatible. Admin-managed
    rows must be enabled, complete, and have passed their most recent test.
    """

    config = effective_config(provider, capability)
    override = get_provider_override(provider, capability)
    if override is None:
        return bool(config.get("configured"))
    return bool(
        config.get("configured")
        and override.get("enabled")
        and override.get("last_test_status") == "success"
    )


def configured_model(provider: str, capability: str, fallback: str) -> str:
    return str(effective_config(provider, capability).get("default_model") or fallback)


def ensure_enabled(provider: str, capability: str) -> None:
    override = get_provider_override(provider, capability)
    if override is None:
        return
    if not override.get("enabled", True):
        raise RuntimeError(f"provider disabled: {provider}/{capability}")
    if override.get("last_test_status") != "success":
        raise RuntimeError(f"provider not tested: {provider}/{capability}")


def ensure_execution_enabled(
    provider: str,
    capability: str,
    snapshot: dict[str, Any] | None,
) -> None:
    """Honor an enqueue-time verification while retaining the admin kill switch."""

    override = get_provider_override(provider, capability)
    if override is None:
        return
    if not override.get("enabled", True):
        raise RuntimeError(f"provider disabled: {provider}/{capability}")
    if snapshot and snapshot.get("verified_at_enqueue") is True:
        return
    if override.get("last_test_status") != "success":
        raise RuntimeError(f"provider not tested: {provider}/{capability}")


def definition(provider: str, capability: str) -> dict[str, Any]:
    return next(
        item
        for item in PROVIDER_DEFINITIONS
        if item["provider"] == provider and item["capability"] == capability
    )


def masked_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "••••••••"
    return f"{value[:3]}{'•' * 12}{value[-4:]}"


def clear_runtime_caches() -> None:
    """Invalidate provider factories after a database config refresh."""

    from boombuble.llm.factory import get_llm_client
    from boombuble.media.factory import get_image_client, get_video_client
    from boombuble.tts.factory import get_tts_provider

    get_llm_client.cache_clear()
    get_image_client.cache_clear()
    get_video_client.cache_clear()
    get_tts_provider.cache_clear()
