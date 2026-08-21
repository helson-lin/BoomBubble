"""Admin-only provider configuration API."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.api.auth import UserOut, require_admin
from boombuble.api.authorization import audit
from boombuble.api.deps import session_dep
from boombuble.db.models import ProviderConfig
from boombuble.llm.base import ChatMessage
from boombuble.llm.openai_compatible import OpenAICompatibleClient
from boombuble.media.apimart_catalog import apimart_documented_models
from boombuble.media.minimax_catalog import minimax_documented_models
from boombuble.provider_config import (
    PROVIDER_DEFINITIONS,
    clear_provider_overrides,
    clear_runtime_caches,
    definition,
    effective_config,
    encrypt_secret,
    is_sensitive_config_key,
    masked_secret,
    provider_available,
    refresh_provider_overrides,
)

router = APIRouter(prefix="/api/v1/admin/provider-configs", tags=["admin"])
class ProviderConfigPatch(BaseModel):
    enabled: bool = True
    is_default: bool = False
    base_url: str = Field(default="", max_length=1000)
    default_model: str = Field(default="", max_length=300)
    models: list[str] = Field(default_factory=list, max_length=500)
    api_key: str | None = Field(default=None, max_length=1000)
    secret_id: str | None = Field(default=None, max_length=300)
    secret_key: str | None = Field(default=None, max_length=1000)
    config: dict[str, Any] = Field(default_factory=dict)


def _validate_key(provider: str, capability: str) -> None:
    if not any(
        item["provider"] == provider and item["capability"] == capability
        for item in PROVIDER_DEFINITIONS
    ):
        raise HTTPException(status_code=404, detail="不支持的渠道或能力")


def _validate_public_config(config: dict[str, Any]) -> None:
    """Keep credentials out of the plaintext JSON extension field."""

    def walk(value: Any) -> bool:
        if isinstance(value, dict):
            for key, nested in value.items():
                normalized = str(key).strip().lower().replace("-", "_")
                if is_sensitive_config_key(normalized):
                    return False
                if normalized in {"input_per_1k_tokens", "output_per_1k_tokens"} and not (
                    nested is None
                    or (isinstance(nested, (int, float)) and not isinstance(nested, bool))
                ):
                    return False
                if not walk(nested):
                    return False
        elif isinstance(value, list):
            return all(walk(item) for item in value)
        return True

    if not walk(config):
        raise HTTPException(
            status_code=422,
            detail="敏感凭据必须使用专用的 API Key / Secret 字段保存",
        )


def _public_row(provider: str, capability: str, row: ProviderConfig | None) -> dict[str, Any]:
    env = effective_config(provider, capability)
    stored = row is not None
    stored_models = list(row.models_json or []) if row else []
    models = (
        list(dict.fromkeys([*stored_models, *(env.get("models") or [])]))
        if provider in {"apimart", "minimax"}
        else stored_models
        or list(env.get("models") or [])
        or ([env["default_model"]] if env.get("default_model") else [])
    )
    return {
        **definition(provider, capability),
        "enabled": row.enabled if row else env.get("configured", False),
        "version": row.version if row else 0,
        "is_default": row.is_default if row else bool(env.get("is_default")),
        "configured": bool(env.get("configured")),
        "available": provider_available(provider, capability),
        "source": "database" if stored else "environment",
        "base_url": row.base_url if row and row.base_url else env.get("base_url", ""),
        "default_model": (
            row.default_model if row and row.default_model else env.get("default_model", "")
        ),
        "models": models,
        "api_key_masked": masked_secret(env.get("api_key", "")),
        "secret_id_masked": masked_secret(env.get("secret_id", "")),
        "secret_key_masked": masked_secret(env.get("secret_key", "")),
        "config": {**env.get("config", {}), **(dict(row.config_json or {}) if row else {})},
        "last_test_status": row.last_test_status if row else None,
        "last_test_message": row.last_test_message if row else None,
        "last_test_at": row.last_test_at if row else None,
        "updated_at": row.updated_at if row else None,
    }


async def _get_row(session: AsyncSession, provider: str, capability: str) -> ProviderConfig | None:
    return await session.scalar(
        select(ProviderConfig).where(
            ProviderConfig.provider == provider,
            ProviderConfig.capability == capability,
        )
    )


@router.get("")
async def list_provider_configs(
    session: Annotated[AsyncSession, Depends(session_dep)],
    _: Annotated[UserOut, Depends(require_admin)],
) -> dict[str, Any]:
    await refresh_provider_overrides(session, force=True)
    rows = (
        (
            await session.execute(
                select(ProviderConfig).order_by(ProviderConfig.capability, ProviderConfig.provider)
            )
        )
        .scalars()
        .all()
    )
    by_key = {(row.provider, row.capability): row for row in rows}
    return {
        "configs": [
            _public_row(
                item["provider"],
                item["capability"],
                by_key.get((item["provider"], item["capability"])),
            )
            for item in PROVIDER_DEFINITIONS
        ]
    }


@router.put("/{provider}/{capability}")
async def update_provider_config(
    capability: str,
    provider: str,
    body: ProviderConfigPatch,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(require_admin)],
) -> dict[str, Any]:
    capability = capability.strip().lower()
    provider = provider.strip().lower()
    _validate_key(provider, capability)
    _validate_public_config(body.config)
    row = await _get_row(session, provider, capability)
    if row is None:
        row = ProviderConfig(
            provider=provider,
            capability=capability,
            created_by_user_id=uuid.UUID(user.id),
        )
        session.add(row)
    else:
        row.version = int(row.version or 0) + 1
    row.enabled = body.enabled
    row.is_default = body.is_default
    row.base_url = body.base_url.strip() or None
    row.default_model = body.default_model.strip() or None
    row.models_json = [str(item).strip() for item in body.models if str(item).strip()]
    row.config_json = dict(body.config or {})
    # Any saved change invalidates the previous verification. The channel is
    # advertised to canvas users again only after a fresh connection test.
    row.last_test_status = None
    row.last_test_message = None
    row.last_test_at = None
    if body.api_key is not None and body.api_key.strip():
        row.api_key_ciphertext = encrypt_secret(body.api_key.strip())
    if body.secret_id is not None and body.secret_id.strip():
        row.secret_id_ciphertext = encrypt_secret(body.secret_id.strip())
    if body.secret_key is not None and body.secret_key.strip():
        row.secret_key_ciphertext = encrypt_secret(body.secret_key.strip())
    row.updated_by_user_id = uuid.UUID(user.id)
    if body.is_default:
        await session.execute(
            ProviderConfig.__table__.update()
            .where(
                ProviderConfig.capability == capability,
                ProviderConfig.provider != provider,
            )
            .values(is_default=False)
        )
    await session.flush()
    await audit(
        session,
        action="provider_config.update",
        user=user,
        resource_type="provider_config",
        resource_id=row.id,
        detail={"provider": provider, "capability": capability, "enabled": body.enabled},
    )
    await session.commit()
    clear_provider_overrides()
    await refresh_provider_overrides(session, force=True)
    clear_runtime_caches()
    row = await _get_row(session, provider, capability)
    return _public_row(provider, capability, row)


@router.delete("/{provider}/{capability}", status_code=204)
async def delete_provider_config(
    capability: str,
    provider: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(require_admin)],
) -> None:
    capability = capability.strip().lower()
    provider = provider.strip().lower()
    _validate_key(provider, capability)
    row = await _get_row(session, provider, capability)
    if row is not None:
        await audit(
            session,
            action="provider_config.delete",
            user=user,
            resource_type="provider_config",
            resource_id=row.id,
            detail={"provider": provider, "capability": capability},
        )
        await session.delete(row)
        await session.commit()
    clear_provider_overrides()
    await refresh_provider_overrides(session, force=True)
    clear_runtime_caches()


async def _test_llm(config: dict[str, Any]) -> str:
    client = OpenAICompatibleClient(
        base_url=config.get("base_url", ""),
        api_key=config.get("api_key", ""),
        model=config.get("default_model", ""),
        provider="admin-test",
        supports_multimodal=True,
        timeout_sec=30,
        max_http_retries=1,
    )
    response = await client.chat(
        [ChatMessage(role="user", content="仅回复：连接成功")],
        temperature=0,
        response_format_json=False,
    )
    return response.content[:120]


async def _test_apimart(config: dict[str, Any]) -> str:
    """Validate an APIMart token without invoking a billable model endpoint."""

    base_url = str(config.get("base_url") or "").rstrip("/")
    api_key = str(config.get("api_key") or "")
    if not base_url or not api_key:
        raise RuntimeError("缺少 Base URL 或 API Key")

    api_root = base_url[:-3] if base_url.endswith("/v1") else base_url
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            f"{api_root}/v1/balance",
            headers={"Authorization": f"Bearer {api_key}"},
        )

    if response.status_code in (401, 403):
        raise RuntimeError("APIMart 拒绝了当前 API Key")
    if response.status_code == 402:
        raise RuntimeError("APIMart API Key 已识别，但账户余额不足（HTTP 402）")
    if not response.is_success:
        raise RuntimeError(f"APIMart 连接验证失败（HTTP {response.status_code}）")

    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("APIMart 余额端点返回了无效 JSON") from exc
    if not isinstance(payload, dict) or payload.get("success") is not True:
        detail = (
            str(payload.get("message") or "API Key 无效")
            if isinstance(payload, dict)
            else "API Key 无效"
        )
        raise RuntimeError(f"APIMart 连接验证失败：{detail}")

    if payload.get("unlimited_quota") is True:
        return "APIMart 端点与凭据可访问（令牌额度：无限）"
    remaining = payload.get("remain_balance")
    if remaining is not None:
        return f"APIMart 端点与凭据可访问（令牌余额：{remaining}）"
    return "APIMart 端点与凭据可访问"


async def _test_bearer_endpoint(provider: str, config: dict[str, Any]) -> str:
    base_url = str(config.get("base_url") or "").rstrip("/")
    api_key = str(config.get("api_key") or "")
    if not base_url or not api_key:
        raise RuntimeError("缺少 Base URL 或 API Key")
    if provider == "minimax":
        api_root = base_url[:-3] if base_url.endswith("/v1") else base_url
        url = f"{api_root}/v1/files/retrieve"
        params = {"file_id": "provider-config-connection-test"}
    else:
        url = f"{base_url}/models"
        params = None
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            url,
            params=params,
            headers={"Authorization": f"Bearer {api_key}"},
        )
    if not response.is_success:
        if response.status_code in (401, 403):
            raise RuntimeError("渠道拒绝了当前 API Key")
        if provider != "minimax" or response.status_code >= 500:
            raise RuntimeError(f"渠道模型端点不可用（HTTP {response.status_code}）")
    if provider == "minimax":
        try:
            status_code = int((response.json().get("base_resp") or {}).get("status_code") or 0)
        except (AttributeError, TypeError, ValueError):
            status_code = 0
        if status_code == 1004:
            raise RuntimeError("MiniMax 拒绝了当前 API Key")
    return f"渠道端点与凭据可访问（HTTP {response.status_code}）"


def _candidate_config(
    provider: str,
    capability: str,
    body: ProviderConfigPatch,
) -> dict[str, Any]:
    """Merge an unsaved admin draft over the effective secret-bearing config."""

    current = effective_config(provider, capability)
    candidate = {
        **current,
        "base_url": body.base_url.strip() or current.get("base_url", ""),
        "default_model": body.default_model.strip() or current.get("default_model", ""),
        "config": {**current.get("config", {}), **dict(body.config or {})},
    }
    for key in ("api_key", "secret_id", "secret_key"):
        value = getattr(body, key)
        if value is not None and value.strip():
            candidate[key] = value.strip()
    return candidate


def _model_matches_capability(model_id: str, capability: str) -> bool:
    normalized = model_id.lower()
    image_markers = (
        "image",
        "imagen",
        "seedream",
        "seededit",
        "dall-e",
        "flux",
        "ideogram",
        "stable-diffusion",
        "nano-banana",
        "midjourney",
        "grok-imagine",
        "t2i",
        "i2i",
    )
    video_markers = (
        "video",
        "seedance",
        "hailuo",
        "sora",
        "kling",
        "runway",
        "veo",
        "luma",
        "t2v",
        "i2v",
        "flf2v",
    )
    if capability == "image":
        return any(marker in normalized for marker in image_markers) and not any(
            marker in normalized for marker in video_markers
        )
    if capability == "video":
        return any(marker in normalized for marker in video_markers)
    if capability == "llm":
        excluded = (*image_markers, *video_markers, "embedding", "rerank", "tts")
        return not any(marker in normalized for marker in excluded)
    return True


async def _fetch_remote_models(config: dict[str, Any], capability: str = "llm") -> list[str]:
    base_url = str(config.get("base_url") or "").rstrip("/")
    api_key = str(config.get("api_key") or "")
    if not base_url or not api_key:
        raise RuntimeError("请先填写 Base URL 和 API Key")
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            f"{base_url}/models",
            headers={"Authorization": f"Bearer {api_key}"},
        )
    if not response.is_success:
        if response.status_code in (401, 403):
            raise RuntimeError("渠道拒绝了当前凭据")
        raise RuntimeError(f"获取模型列表失败（HTTP {response.status_code}）")
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("渠道返回的模型列表不是有效 JSON") from exc
    raw_models = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(raw_models, list) and isinstance(payload, dict):
        raw_models = payload.get("models")
    if not isinstance(raw_models, list):
        raise RuntimeError("渠道返回的模型列表格式不受支持")
    model_ids: list[str] = []
    for item in raw_models:
        value = (
            item if isinstance(item, str) else item.get("id") if isinstance(item, dict) else None
        )
        model_id = str(value or "").strip()
        if (
            model_id
            and len(model_id) <= 300
            and _model_matches_capability(model_id, capability)
            and model_id not in model_ids
        ):
            model_ids.append(model_id)
        if len(model_ids) >= 500:
            break
    if not model_ids:
        raise RuntimeError("渠道没有返回适用于当前能力的模型")
    return model_ids


@router.post("/{provider}/{capability}/models")
async def list_provider_models(
    capability: str,
    provider: str,
    body: ProviderConfigPatch,
    session: Annotated[AsyncSession, Depends(session_dep)],
    _: Annotated[UserOut, Depends(require_admin)],
) -> dict[str, Any]:
    """Discover models with server-held credentials; never return credentials."""

    capability = capability.strip().lower()
    provider = provider.strip().lower()
    _validate_key(provider, capability)
    _validate_public_config(body.config)
    await refresh_provider_overrides(session, force=True)
    if provider == "apimart":
        return {
            "models": apimart_documented_models(capability),
            "source": "documentation",
        }
    if provider == "minimax":
        return {
            "models": minimax_documented_models(capability),
            "source": "documentation",
        }
    if provider == "tencent" and capability in {"video", "tts"}:
        raise HTTPException(
            status_code=422,
            detail="该腾讯云能力没有模型目录接口，请保留当前已配置模型",
        )
    candidate = _candidate_config(provider, capability, body)
    if (
        provider == "tencent"
        and capability == "image"
        and not candidate.get("api_key")
        and candidate.get("secret_id")
        and candidate.get("secret_key")
    ):
        return {
            "models": ["hy-image-lite", "hy-image-v3.0"],
            "source": "curated",
        }
    try:
        models = await _fetch_remote_models(candidate, capability)
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"models": models, "source": "remote"}


@router.post("/{provider}/{capability}/test")
async def test_provider_config(
    capability: str,
    provider: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(require_admin)],
) -> dict[str, Any]:
    capability = capability.strip().lower()
    provider = provider.strip().lower()
    _validate_key(provider, capability)
    await refresh_provider_overrides(session, force=True)
    config = effective_config(provider, capability)
    try:
        if provider == "runninghub" and capability == "processing":
            from boombuble.media.runninghub import RunningHubClient

            client = RunningHubClient(
                api_key=str(config.get("api_key") or ""),
                base_url=str(config.get("base_url") or "https://www.runninghub.cn"),
                timeout_sec=30,
            )
            account = await client.account_status()
            await client.validate_processing_workflows(dict(config.get("config") or {}))
            message = (
                "RunningHub 连接成功"
                f"（余额 {account.get('remainCoins') or account.get('remainMoney') or '可用'}）"
            )
        elif provider == "apimart":
            message = await _test_apimart(config)
        elif capability == "llm":
            message = await _test_llm(config)
        elif capability == "tts" and provider == "tencent":
            if not config.get("secret_id") or not config.get("secret_key"):
                raise RuntimeError("缺少 Secret ID / Secret Key")
            from boombuble.config import get_settings
            from boombuble.tts.tencent import TencentTTSProvider

            settings = get_settings()
            client = TencentTTSProvider(
                secret_id=config["secret_id"],
                secret_key=config["secret_key"],
                voice_type=int(
                    config.get("config", {}).get("voice_type")
                    or config.get("default_model")
                    or settings.tencent_tts_voice_type
                ),
                region=config.get("config", {}).get("region") or settings.tencent_tts_region,
                timeout_sec=30,
            )
            result = await client.synthesize("连接测试")
            message = f"腾讯云 TTS 连接成功（音色 {result.voice_id}）"
        elif provider == "tencent" and capability == "image" and config.get("api_key"):
            message = await _test_bearer_endpoint(provider, config)
        elif provider == "tencent" and capability == "image":
            if not config.get("secret_id") or not config.get("secret_key"):
                raise RuntimeError("缺少 TokenHub API Key")
            from boombuble.media.tencent_image import (
                TencentAiartImageClient,
                TencentHunyuanImageClient,
            )

            image_model = str(config.get("default_model") or "")
            if image_model in {"hy-image-lite", "hy-image-v3.0"}:
                client = TencentAiartImageClient(
                    secret_id=config["secret_id"],
                    secret_key=config["secret_key"],
                    model=image_model,
                    region=config.get("config", {}).get("region") or "ap-guangzhou",
                    timeout_sec=20,
                )
                try:
                    await client._call(
                        "QueryTextToImageJob",
                        {"JobId": "provider-config-test"},
                    )
                except RuntimeError as exc:
                    error = str(exc)
                    if "AuthFailure" in error or "Unauthorized" in error:
                        raise
                message = "腾讯云 AIArt 端点与凭据可用"
            else:
                client = TencentHunyuanImageClient(
                    secret_id=config["secret_id"],
                    secret_key=config["secret_key"],
                    base_url=config.get("base_url") or "https://hunyuan.tencentcloudapi.com",
                    region=config.get("config", {}).get("region") or "ap-guangzhou",
                    version=config.get("config", {}).get("version") or "2023-09-01",
                    timeout_sec=20,
                )
                try:
                    await client._call(
                        "QueryHunyuanImageJob",
                        {"JobId": "provider-config-test"},
                    )
                except RuntimeError as exc:
                    error = str(exc)
                    if "AuthFailure" in error or "Unauthorized" in error:
                        raise
                message = "腾讯混元端点与凭据可用"
        elif provider == "tencent" and capability == "video":
            if not config.get("secret_id") or not config.get("secret_key"):
                raise RuntimeError("缺少 Secret ID / Secret Key")
            from boombuble.media.tencent_mps import TencentMpsVideoClient

            client = TencentMpsVideoClient(
                secret_id=config["secret_id"],
                secret_key=config["secret_key"],
                base_url=config.get("base_url") or "https://mps.tencentcloudapi.com",
                region=config.get("config", {}).get("region") or "ap-guangzhou",
                version=config.get("config", {}).get("version") or "2019-06-12",
                timeout_sec=20,
            )
            try:
                await client._call(
                    "DescribeAigcVideoTask",
                    {"TaskId": "provider-config-test"},
                )
            except RuntimeError as exc:
                error = str(exc)
                expected_probe_error = any(
                    marker in error
                    for marker in (
                        "InvalidParameter",
                        "ResourceNotFound",
                        "NotFound",
                    )
                )
                if not expected_probe_error:
                    raise
            message = "腾讯云 MPS 端点与凭据可用"
        else:
            message = await _test_bearer_endpoint(provider, config)
        status = "success"
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        message = str(exc)[:240]
    row = await _get_row(session, provider, capability)
    if row is not None:
        row.last_test_status = status
        row.last_test_message = message
        row.last_test_at = datetime.now(UTC)
        await audit(
            session,
            action="provider_config.test",
            user=user,
            resource_type="provider_config",
            resource_id=row.id,
            detail={"provider": provider, "capability": capability, "status": status},
        )
        await session.commit()
        await refresh_provider_overrides(session, force=True)
        row = await _get_row(session, provider, capability)
    return {"status": status, "message": message, "config": _public_row(provider, capability, row)}
