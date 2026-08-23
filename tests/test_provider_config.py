from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

from boombuble import provider_config
from boombuble.api.auth import require_admin
from boombuble.api.routes_provider_configs import (
    ProviderConfigPatch,
    _candidate_config,
    _fetch_remote_models,
    _test_apimart,
    _validate_public_config,
    list_provider_models,
    router,
)
from boombuble.media.apimart_catalog import apimart_documented_models
from boombuble.media.minimax_catalog import minimax_documented_models
from boombuble.provider_config import (
    decrypt_secret,
    effective_config,
    effective_execution_config,
    encrypt_secret,
    ensure_enabled,
    get_default_provider,
    masked_secret,
    provider_available,
    provider_runtime_snapshot,
)

ROOT = Path(__file__).resolve().parents[1]


def test_every_provider_configuration_route_requires_admin():
    routes = [route for route in router.routes if isinstance(route, APIRoute)]
    assert routes
    for route in routes:
        assert require_admin in {dependency.call for dependency in route.dependant.dependencies}


def test_provider_configuration_client_exists_only_in_admin_app():
    dashboard_source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (ROOT / "apps" / "dashboard" / "src").rglob("*")
        if path.suffix in {".ts", ".tsx"}
    )
    admin_client = (ROOT / "apps" / "admin" / "src" / "api" / "client.ts").read_text(
        encoding="utf-8"
    )

    assert "/api/v1/admin/provider-configs" not in dashboard_source
    assert "/admin/provider-configs" in admin_client


def test_provider_secret_round_trip_is_not_plaintext():
    encrypted = encrypt_secret("sk-test-secret")
    assert encrypted != "sk-test-secret"
    assert decrypt_secret(encrypted) == "sk-test-secret"
    assert decrypt_secret(encrypted + "x") == ""


def test_provider_secret_masking():
    assert masked_secret("sk-123456789") == "sk-••••••••••••6789"
    assert masked_secret("") == ""


def test_execution_config_keeps_queued_public_values_and_current_credentials(
    monkeypatch,
):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "image"),
        {
            "provider": "minimax",
            "capability": "image",
            "enabled": True,
            "api_key": "rotated-key",
            "base_url": "https://queued.example/v1",
            "default_model": "current-model",
            "config": {
                "region": "current-region",
                "nested": {"access_token": "rotated-token", "mode": "current"},
            },
            "last_test_status": "success",
        },
    )

    resolved = effective_execution_config(
        "minimax",
        "image",
        {
            "name": "minimax",
            "capability": "image",
            "base_url": "https://queued.example/v1",
            "model": "queued-model",
            "config": {
                "region": "queued-region",
                "nested": {"access_token": "[REDACTED]", "mode": "queued"},
            },
        },
    )

    assert resolved["api_key"] == "rotated-key"
    assert resolved["base_url"] == "https://queued.example/v1"
    assert resolved["default_model"] == "queued-model"
    assert resolved["config"] == {
        "region": "queued-region",
        "nested": {"access_token": "rotated-token", "mode": "queued"},
    }


def test_execution_config_rejects_credential_target_drift(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "image"),
        {
            "provider": "minimax",
            "capability": "image",
            "enabled": True,
            "api_key": "rotated-key",
            "base_url": "https://current.example/v1",
            "default_model": "current-model",
            "config": {},
            "last_test_status": "success",
        },
    )

    with pytest.raises(RuntimeError, match="credential target changed"):
        effective_execution_config(
            "minimax",
            "image",
            {
                "name": "minimax",
                "capability": "image",
                "base_url": "https://queued.example/v1",
                "model": "queued-model",
                "config": {},
            },
        )


def test_database_execution_snapshot_is_bound_to_the_same_config_row(monkeypatch):
    current = {
        "config_id": "config-b",
        "provider": "minimax",
        "capability": "image",
        "enabled": True,
        "version": 1,
        "api_key": "key-b",
        "base_url": "https://api.example/v1",
        "default_model": "image-01",
        "config": {},
        "last_test_status": "success",
    }
    monkeypatch.setitem(provider_config._OVERRIDES, ("minimax", "image"), current)

    with pytest.raises(RuntimeError, match="identity changed"):
        effective_execution_config(
            "minimax",
            "image",
            {
                "name": "minimax",
                "capability": "image",
                "source": "database",
                "config_id": "config-a",
                "config_version": 1,
                "base_url": "https://api.example/v1",
                "model": "image-01",
                "config": {},
            },
        )


def test_database_execution_snapshot_fails_when_row_was_deleted(monkeypatch):
    monkeypatch.delitem(provider_config._OVERRIDES, ("minimax", "image"), raising=False)

    with pytest.raises(RuntimeError, match="configuration was deleted"):
        effective_execution_config(
            "minimax",
            "image",
            {
                "name": "minimax",
                "capability": "image",
                "source": "database",
                "config_id": "deleted-row",
                "config_version": 1,
                "base_url": "https://api.example/v1",
                "model": "image-01",
                "config": {},
            },
        )


def test_legacy_database_execution_snapshot_without_row_identity_fails_closed(
    monkeypatch,
):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "image"),
        {
            "config_id": "current-row",
            "provider": "minimax",
            "capability": "image",
            "enabled": True,
            "version": 1,
            "api_key": "key",
            "base_url": "https://api.example/v1",
            "default_model": "image-01",
            "config": {},
            "last_test_status": "success",
        },
    )

    with pytest.raises(RuntimeError, match="no config identity"):
        effective_execution_config(
            "minimax",
            "image",
            {
                "name": "minimax",
                "capability": "image",
                "source": "database",
                "config_version": 1,
                "base_url": "https://api.example/v1",
                "model": "image-01",
                "config": {},
            },
        )


def test_database_execution_snapshot_allows_tested_key_rotation_on_same_row(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "image"),
        {
            "config_id": "config-a",
            "provider": "minimax",
            "capability": "image",
            "enabled": True,
            "version": 2,
            "api_key": "rotated-key",
            "base_url": "https://api.example/v1",
            "default_model": "current-model",
            "config": {},
            "last_test_status": "success",
        },
    )

    resolved = effective_execution_config(
        "minimax",
        "image",
        {
            "name": "minimax",
            "capability": "image",
            "source": "database",
            "config_id": "config-a",
            "config_version": 1,
            "base_url": "https://api.example/v1",
            "model": "queued-model",
            "config": {},
        },
    )

    assert resolved["api_key"] == "rotated-key"
    assert resolved["default_model"] == "queued-model"


def test_database_execution_snapshot_rejects_untested_rotated_version(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "image"),
        {
            "config_id": "config-a",
            "provider": "minimax",
            "capability": "image",
            "enabled": True,
            "version": 2,
            "api_key": "rotated-key",
            "base_url": "https://api.example/v1",
            "default_model": "current-model",
            "config": {},
            "last_test_status": None,
        },
    )

    with pytest.raises(RuntimeError, match="must pass connection test"):
        effective_execution_config(
            "minimax",
            "image",
            {
                "name": "minimax",
                "capability": "image",
                "source": "database",
                "config_id": "config-a",
                "config_version": 1,
                "base_url": "https://api.example/v1",
                "model": "queued-model",
                "config": {},
            },
        )


def test_environment_execution_snapshot_never_rebinds_to_database_credentials(monkeypatch):
    monkeypatch.setattr(
        provider_config,
        "_env_config",
        lambda *_args: {
            "api_key": "environment-key",
            "base_url": "https://environment.example/v1",
            "default_model": "environment-model",
            "config": {},
        },
    )
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "image"),
        {
            "config_id": "database-row",
            "provider": "minimax",
            "capability": "image",
            "enabled": True,
            "version": 1,
            "api_key": "database-key",
            "base_url": "https://database.example/v1",
            "default_model": "database-model",
            "config": {},
            "last_test_status": "success",
        },
    )

    resolved = effective_execution_config(
        "minimax",
        "image",
        {
            "name": "minimax",
            "capability": "image",
            "source": "environment",
            "config_version": 0,
            "base_url": "https://environment.example/v1",
            "model": "environment-model",
            "config": {},
        },
    )

    assert resolved["api_key"] == "environment-key"
    assert resolved["base_url"] == "https://environment.example/v1"


def test_tencent_snapshot_does_not_switch_auth_protocol_after_enqueue(monkeypatch):
    monkeypatch.setattr(
        provider_config,
        "effective_config",
        lambda *_args: {
            "api_key": "new-tokenhub-key",
            "secret_id": "",
            "secret_key": "",
            "base_url": "https://tokenhub.tencentmaas.com/v1",
            "default_model": "hy-image-v3.0",
            "config": {},
        },
    )

    with pytest.raises(RuntimeError, match="SecretId/SecretKey"):
        effective_execution_config(
            "tencent",
            "image",
            {
                "name": "tencent",
                "capability": "image",
                "adapter": "tencent_aiart",
                "base_url": "https://aiart.tencentcloudapi.com",
                "model": "hy-image-v3.0",
                "config": {},
            },
        )


def test_tencent_database_secret_auth_does_not_inherit_environment_tokenhub_key(
    monkeypatch,
):
    monkeypatch.setattr(
        provider_config,
        "_env_config",
        lambda *_args: {
            "api_key": "environment-tokenhub-key",
            "secret_id": "",
            "secret_key": "",
            "base_url": "https://tokenhub.tencentmaas.com/v1",
            "default_model": "hy-image-v3.0",
            "config": {},
        },
    )
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("tencent", "image"),
        {
            "config_id": "tencent-row",
            "provider": "tencent",
            "capability": "image",
            "enabled": True,
            "secret_id": "database-id",
            "secret_key": "database-key",
            "base_url": "",
            "default_model": "hy-image-v3.0",
            "config": {},
            "last_test_status": "success",
        },
    )

    resolved = effective_config("tencent", "image")

    assert resolved["api_key"] == ""
    assert resolved["secret_id"] == "database-id"
    assert resolved["base_url"] == "https://hunyuan.tencentcloudapi.com"


def test_tencent_snapshot_rehydrates_only_credentials_for_its_adapter(monkeypatch):
    monkeypatch.setattr(
        provider_config,
        "effective_config",
        lambda *_args: {
            "api_key": "also-configured",
            "secret_id": "rotated-id",
            "secret_key": "rotated-key",
            "base_url": "https://current.example",
            "default_model": "current-model",
            "config": {},
        },
    )

    resolved = effective_execution_config(
        "tencent",
        "image",
        {
            "name": "tencent",
            "capability": "image",
            "adapter": "tencent_aiart",
            "base_url": "https://aiart.tencentcloudapi.com",
            "model": "hy-image-v3.0",
            "config": {"region": "ap-guangzhou"},
        },
    )

    assert resolved["execution_adapter"] == "tencent_aiart"
    assert resolved["api_key"] == ""
    assert resolved["secret_id"] == "rotated-id"
    assert resolved["secret_key"] == "rotated-key"
    assert resolved["base_url"] == "https://aiart.tencentcloudapi.com"


def test_database_provider_requires_successful_connection_test(monkeypatch):
    key = ("minimax", "image")
    config = {
        "provider": "minimax",
        "capability": "image",
        "enabled": True,
        "version": 7,
        "api_key": "sk-test",
        "base_url": "https://api.example.test/v1",
        "default_model": "image-01",
        "config": {},
        "last_test_status": "failed",
    }
    monkeypatch.setitem(provider_config._OVERRIDES, key, config)
    assert provider_available("minimax", "image") is False
    assert get_default_provider("image", "volcengine") == "volcengine"
    config["is_default"] = True
    try:
        ensure_enabled("minimax", "image")
    except RuntimeError as exc:
        assert "not tested" in str(exc)
    else:
        raise AssertionError("untested database provider should not execute")
    config["last_test_status"] = "success"
    assert provider_available("minimax", "image") is True
    assert get_default_provider("image", "volcengine") == "minimax"
    ensure_enabled("minimax", "image")


def test_runtime_snapshot_contains_version_but_no_credentials(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "video"),
        {
            "provider": "minimax",
            "capability": "video",
            "enabled": True,
            "is_default": True,
            "version": 4,
            "api_key": "sk-never-persist-this",
            "base_url": "https://api.example.test/v1",
            "default_model": "video-01",
            "config": {},
            "last_test_status": "success",
        },
    )
    snapshot = provider_runtime_snapshot()
    assert snapshot["video"] == {
        "provider": "minimax",
        "model": "video-01",
        "config_version": 4,
        "source": "database",
        "config_id": None,
    }
    assert "sk-never-persist-this" not in str(snapshot)


def test_plaintext_extension_config_rejects_secret_fields():
    _validate_public_config({"region": "ap-guangzhou", "version": "2023-09-01"})
    _validate_public_config(
        {
            "pricing": {
                "model": {
                    "input_per_1k_tokens": 0.001,
                    "output_per_1k_tokens": 0.002,
                }
            }
        }
    )
    try:
        _validate_public_config({"nested": {"access_token": "do-not-store"}})
    except HTTPException as exc:
        assert exc.status_code == 422
    else:
        raise AssertionError("secret-like config key should be rejected")
    with pytest.raises(HTTPException):
        _validate_public_config({"input_per_1k_tokens": "not-a-public-numeric-rate"})


async def test_remote_model_discovery_uses_server_side_bearer_key(monkeypatch):
    captured: dict[str, object] = {}

    class Response:
        is_success = True
        status_code = 200

        @staticmethod
        def json():
            return {
                "data": [
                    {"id": "video-b"},
                    {"id": "text-model"},
                    {"id": "seedance-a"},
                    {"id": "video-b"},
                ]
            }

    class Client:
        def __init__(self, **_: object):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: object):
            return None

        async def get(self, url: str, *, headers: dict[str, str]):
            captured.update(url=url, headers=headers)
            return Response()

    monkeypatch.setattr("boombuble.api.routes_provider_configs.httpx.AsyncClient", Client)
    models = await _fetch_remote_models(
        {"base_url": "https://provider.example/v1/", "api_key": "sk-server-only"},
        "video",
    )
    assert models == ["video-b", "seedance-a"]
    assert captured == {
        "url": "https://provider.example/v1/models",
        "headers": {"Authorization": "Bearer sk-server-only"},
    }


async def test_apimart_model_discovery_uses_documentation_catalog(monkeypatch):
    async def no_refresh(_session, *, force=False):
        return None

    monkeypatch.setattr(
        "boombuble.api.routes_provider_configs.refresh_provider_overrides",
        no_refresh,
    )
    result = await list_provider_models(
        capability="image",
        provider="apimart",
        body=ProviderConfigPatch(),
        session=object(),
        _=object(),
    )

    assert result == {
        "models": apimart_documented_models("image"),
        "source": "documentation",
    }


async def test_minimax_model_discovery_uses_documentation_catalog(monkeypatch):
    async def no_refresh(_session, *, force=False):
        return None

    async def fail_remote_fetch(*_args, **_kwargs):
        raise AssertionError("MiniMax model discovery must not call GET /models")

    monkeypatch.setattr(
        "boombuble.api.routes_provider_configs.refresh_provider_overrides",
        no_refresh,
    )
    monkeypatch.setattr(
        "boombuble.api.routes_provider_configs._fetch_remote_models",
        fail_remote_fetch,
    )

    for capability in ("llm", "image", "video", "tts"):
        result = await list_provider_models(
            capability=capability,
            provider="minimax",
            body=ProviderConfigPatch(),
            session=object(),
            _=object(),
        )
        assert result == {
            "models": minimax_documented_models(capability),
            "source": "documentation",
        }


def test_minimax_effective_config_keeps_documented_and_custom_models(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "llm"),
        {
            "provider": "minimax",
            "capability": "llm",
            "enabled": True,
            "api_key": "test-key",
            "base_url": "https://api.minimaxi.com/v1",
            "default_model": "MiniMax-private-preview",
            "models": ["MiniMax-private-preview"],
            "config": {},
            "last_test_status": "success",
        },
    )

    models = effective_config("minimax", "llm")["models"]

    assert models[0] == "MiniMax-private-preview"
    assert models[1:] == minimax_documented_models("llm")


async def test_apimart_connection_test_uses_token_balance_endpoint(monkeypatch):
    captured: dict[str, object] = {}

    class Response:
        is_success = True
        status_code = 200

        @staticmethod
        def json():
            return {
                "success": True,
                "remain_balance": 12.5,
                "used_balance": 2.5,
                "unlimited_quota": False,
            }

    class Client:
        def __init__(self, **_: object):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: object):
            return None

        async def get(self, url: str, *, headers: dict[str, str]):
            captured.update(url=url, headers=headers)
            return Response()

    monkeypatch.setattr("boombuble.api.routes_provider_configs.httpx.AsyncClient", Client)

    message = await _test_apimart(
        {"base_url": "https://api.apimart.ai/v1/", "api_key": "sk-server-only"}
    )

    assert message == "APIMart 端点与凭据可访问（令牌余额：12.5）"
    assert captured == {
        "url": "https://api.apimart.ai/v1/balance",
        "headers": {"Authorization": "Bearer sk-server-only"},
    }


async def test_apimart_connection_test_rejects_unsuccessful_200_payload(monkeypatch):
    class Response:
        is_success = True
        status_code = 200

        @staticmethod
        def json():
            return {"success": False, "message": "record not found"}

    class Client:
        def __init__(self, **_: object):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: object):
            return None

        async def get(self, _url: str, *, headers: dict[str, str]):
            assert headers == {"Authorization": "Bearer invalid-key"}
            return Response()

    monkeypatch.setattr("boombuble.api.routes_provider_configs.httpx.AsyncClient", Client)

    try:
        await _test_apimart({"base_url": "https://api.apimart.ai/v1", "api_key": "invalid-key"})
    except RuntimeError as exc:
        assert str(exc) == "APIMart 连接验证失败：record not found"
    else:
        raise AssertionError("unsuccessful APIMart balance payload should fail validation")


async def test_apimart_connection_test_explains_http_402(monkeypatch):
    class Response:
        is_success = False
        status_code = 402

    class Client:
        def __init__(self, **_: object):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: object):
            return None

        async def get(self, _url: str, *, headers: dict[str, str]):
            return Response()

    monkeypatch.setattr("boombuble.api.routes_provider_configs.httpx.AsyncClient", Client)

    try:
        await _test_apimart({"base_url": "https://api.apimart.ai/v1", "api_key": "valid-key"})
    except RuntimeError as exc:
        assert str(exc) == "APIMart API Key 已识别，但账户余额不足（HTTP 402）"
    else:
        raise AssertionError("APIMart HTTP 402 should be reported as insufficient balance")


def test_model_discovery_draft_preserves_existing_secret(monkeypatch):
    monkeypatch.setattr(
        "boombuble.api.routes_provider_configs.effective_config",
        lambda *_: {
            "base_url": "https://stored.example/v1",
            "api_key": "sk-stored",
            "default_model": "old-model",
            "config": {"region": "stored"},
        },
    )
    candidate = _candidate_config(
        "newapi",
        "llm",
        ProviderConfigPatch(
            base_url="https://draft.example/v1",
            default_model="new-model",
            config={"region": "draft"},
        ),
    )
    assert candidate["api_key"] == "sk-stored"
    assert candidate["base_url"] == "https://draft.example/v1"
    assert candidate["config"] == {"region": "draft"}


def test_provider_patch_accepts_large_remote_catalog():
    patch = ProviderConfigPatch(models=[f"model-{index}" for index in range(129)])
    assert len(patch.models) == 129


def test_apimart_effective_config_keeps_documented_models(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("apimart", "image"),
        {
            "provider": "apimart",
            "capability": "image",
            "enabled": True,
            "api_key": "apimart-key",
            "base_url": "https://api.apimart.ai/v1",
            "default_model": "custom-image-model",
            "models": ["custom-image-model"],
            "config": {},
        },
    )

    models = effective_config("apimart", "image")["models"]
    assert models[0] == "custom-image-model"
    assert "gpt-image-2" in models
    assert "gemini-2.5-flash-image-preview" in models


def test_apimart_documentation_catalog_covers_current_media_families():
    image_models = apimart_documented_models("image")
    video_models = apimart_documented_models("video")

    assert len(image_models) == 29
    assert {
        "flux-2-pro",
        "gpt-image-2-official",
        "gemini-3.1-flash-lite-image",
        "qwen-image-3.0-pro",
        "doubao-seedream-5-0-pro",
        "wan2.7-image-pro",
    }.issubset(image_models)
    assert len(video_models) == 36
    assert {
        "doubao-seedance-2.5",
        "flux-3-video",
        "kling-v3",
        "MiniMax-H3",
        "sora-2-pro",
        "veo3.1-quality-official",
        "wan2.7",
    }.issubset(video_models)
    assert "kling-v2-6-motion-control" not in video_models
    assert "MiniMax-H3-Regeneration" not in video_models
    assert "wan2.7-videoedit" not in video_models


def test_runninghub_processing_provider_requires_default_and_successful_test(monkeypatch):
    config = {
        "provider": "runninghub",
        "capability": "processing",
        "enabled": True,
        "is_default": True,
        "version": 2,
        "api_key": "rh-secret",
        "base_url": "https://www.runninghub.cn",
        "default_model": "workflow",
        "config": {"workflows": {}},
        "last_test_status": "success",
    }
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("runninghub", "processing"),
        config,
    )

    assert provider_available("runninghub", "processing") is True
    assert get_default_provider("processing", "local") == "runninghub"
    assert provider_runtime_snapshot()["processing"] == {
        "provider": "runninghub",
        "model": "workflow",
        "config_version": 2,
        "source": "database",
        "config_id": None,
    }
