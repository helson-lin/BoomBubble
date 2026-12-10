import pytest

from boombuble import provider_config
from boombuble.config import get_settings
from boombuble.media.model_catalog import (
    catalog_payload,
    list_image_channels,
    list_image_models,
    list_llm_channels,
    list_processing_channels,
    list_video_channels,
    list_video_models,
    validate_image_parameters,
    validate_llm_selection,
    validate_video_parameters,
)
from boombuble.pipeline_options import resolve_image_model, resolve_video_model


def test_catalog_has_defaults(configured_providers):
    # The catalog only advertises providers that carry credentials, so the
    # defaults asserted below exist only once something is configured.
    cat = catalog_payload()
    registered = {
        "volcengine",
        "tencent",
        "newapi",
        "apimart",
        "minimax",
        "deepseek",
        "openai_compatible",
    }
    advertised = {item["id"] for item in cat["llm"]["channels"]}
    # Ordinary users only receive configured and tested channels; the admin
    # settings registry still owns the complete provider definition list.
    assert advertised <= registered
    assert all(item["available"] and item["configured"] for item in cat["llm"]["channels"])
    assert cat["llm"]["default_provider"]
    assert all("api_key" not in item for item in cat["llm"]["channels"])
    assert cat["defaults"]["image_model"]
    assert cat["defaults"]["video_model"]
    assert cat["processing_channels"][0] == {
        "id": "local",
        "label": "本地处理",
        "protocol": "in_process",
        "capabilities": ["remove_background", "outpaint", "upscale", "inpaint"],
        "configured": True,
        "available": True,
    }
    assert isinstance(list_image_models(), list)
    assert isinstance(list_video_models(), list)


def test_processing_catalog_exposes_runninghub_operations_without_secrets(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("runninghub", "processing"),
        {
            "provider": "runninghub",
            "capability": "processing",
            "enabled": True,
            "is_default": False,
            "version": 3,
            "api_key": "rh-secret",
            "default_model": "workflow",
            "config": {
                "workflows": {
                    "outpaint": {"endpoint": "/run/workflow/2002"},
                    "upscale": {"endpoint": "/run/workflow/2003"},
                }
            },
            "last_test_status": "success",
        },
    )

    runninghub = next(item for item in list_processing_channels() if item["id"] == "runninghub")

    assert runninghub["available"] is True
    assert runninghub["capabilities"] == ["outpaint", "upscale"]
    assert "api_key" not in runninghub


def test_llm_catalog_exposes_and_validates_managed_model_choices(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("newapi", "llm"),
        {
            "provider": "newapi",
            "capability": "llm",
            "enabled": True,
            "is_default": True,
            "version": 8,
            "api_key": "test-key",
            "base_url": "https://llm.example/v1",
            "default_model": "gpt-fast",
            "models": ["gpt-fast", "gpt-quality", "gpt-fast"],
            "config": {},
            "last_test_status": "success",
        },
    )

    channel = next(item for item in list_llm_channels() if item["id"] == "newapi")

    assert channel["models"] == ["gpt-fast", "gpt-quality"]
    assert validate_llm_selection("newapi", "gpt-quality") == (
        "newapi",
        "gpt-quality",
    )
    with pytest.raises(ValueError, match="已配置模型"):
        validate_llm_selection("newapi", "not-configured")
    with pytest.raises(ValueError, match="必须同时选择"):
        validate_llm_selection("newapi", None)


def test_apimart_channels_publish_configured_text_image_and_video_models(monkeypatch):
    for capability, default_model, models in (
        ("llm", "gpt-5", ["gpt-5", "claude-sonnet-4-6"]),
        ("image", "gpt-image-2", ["gpt-image-2"]),
        (
            "video",
            "doubao-seedance-2.0",
            ["doubao-seedance-2.0", "MiniMax-Hailuo-2.3-Fast"],
        ),
    ):
        monkeypatch.setitem(
            provider_config._OVERRIDES,
            ("apimart", capability),
            {
                "provider": "apimart",
                "capability": capability,
                "enabled": True,
                "is_default": False,
                "version": 1,
                "api_key": "apimart-key",
                "base_url": "https://api.apimart.ai/v1",
                "default_model": default_model,
                "models": models,
                "config": {},
                "last_test_status": "success",
            },
        )

    assert next(item for item in list_llm_channels() if item["id"] == "apimart")["models"] == [
        "gpt-5",
        "claude-sonnet-4-6",
        "gpt-4o",
    ]
    assert any(
        item["provider"] == "apimart" and item["id"] == "gpt-image-2"
        for item in list_image_models()
    )
    video = next(
        item
        for item in list_video_models()
        if item["provider"] == "apimart" and item["id"] == "MiniMax-Hailuo-2.3-Fast"
    )
    assert video["resolution_duration_options"] == {
        "768p": [6, 10],
        "1080p": [6],
    }
    assert any(item["id"] == "apimart" for item in list_image_channels())
    assert any(item["id"] == "apimart" for item in list_video_channels())


def test_apimart_image_catalog_exposes_documented_parameters(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("apimart", "image"),
        {
            "provider": "apimart",
            "capability": "image",
            "enabled": True,
            "is_default": True,
            "version": 2,
            "api_key": "apimart-key",
            "base_url": "https://api.apimart.ai/v1",
            "default_model": "gpt-image-2",
            "models": ["gpt-image-2", "gemini-3.1-flash-image-preview"],
            "config": {},
            "last_test_status": "success",
        },
    )

    models = {item["id"]: item for item in list_image_models() if item.get("provider") == "apimart"}
    assert models["gpt-image-2"]["resolutions"] == ["1k", "2k", "4k"]
    assert models["gpt-image-2"]["max_reference_images"] == 16
    assert "9:21" in models["gpt-image-2"]["aspect_ratios"]
    assert models["gemini-3.1-flash-image-preview"]["resolutions"] == [
        "0.5K",
        "1K",
        "2K",
        "4K",
    ]
    assert "1:8" in models["gemini-3.1-flash-image-preview"]["aspect_ratios"]

    invalid = validate_image_parameters(
        model_id="gpt-image-2",
        provider="apimart",
        resolution="8k",
        aspect_ratio="1:8",
        reference_count=17,
    )
    assert invalid is not None
    assert "分辨率仅支持 1k, 2k, 4k" in invalid["message"]
    assert "参考图最多支持 16 张" in invalid["message"]


def test_resolve_image_model_from_brief():
    mid = resolve_image_model(product_brief={"image_model": "doubao-seedream-5-0-260128"})
    assert mid == "doubao-seedream-5-0-260128"


def test_resolve_video_model_priority():
    mid = resolve_video_model(
        input_data={"video_model": "doubao-seedance-1-5-pro-251215"},
        product_brief={"video_model": "doubao-seedance-2-0-mini-260615"},
    )
    assert mid == "doubao-seedance-1-5-pro-251215"


def test_video_catalog_exposes_official_parameter_combinations():
    models = {item["id"]: item for item in list_video_models()}
    seedance = models["doubao-seedance-2-0-mini-260615"]
    assert seedance["resolutions"] == ["480p", "720p"]
    assert seedance["duration_options"] == list(range(4, 16))
    assert seedance["aspect_ratios"] == ["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]


def test_video_parameter_validation_rejects_long_clip_and_invalid_combo():
    too_long = validate_video_parameters(
        model_id="doubao-seedance-2-0-mini-260615",
        provider="volcengine",
        duration=60,
        resolution="720p",
        aspect_ratio="9:16",
    )
    assert too_long is not None
    assert too_long["error"] == "video_model_constraint"
    assert "单段时长" in too_long["message"]

    invalid_minimax_combo = validate_video_parameters(
        model_id="MiniMax-Hailuo-2.3-Fast",
        provider="minimax",
        duration=10,
        resolution="1080P",
    )
    assert invalid_minimax_combo is not None
    assert "1080P 仅支持 6s" in invalid_minimax_combo["message"]

    assert (
        validate_video_parameters(
            model_id="MiniMax-Hailuo-2.3-Fast",
            provider="minimax",
            duration=10,
            resolution="768P",
        )
        is None
    )


def test_minimax_h3_uses_documented_video_parameters(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("minimax", "video"),
        {
            "provider": "minimax",
            "capability": "video",
            "enabled": True,
            "is_default": True,
            "version": 1,
            "api_key": "test-key",
            "base_url": "https://api.minimaxi.com",
            "default_model": "MiniMax-H3",
            "models": ["MiniMax-H3"],
            "config": {},
            "last_test_status": "success",
        },
    )
    h3 = next(item for item in list_video_models() if item["id"] == "MiniMax-H3")

    assert h3["duration_options"] == list(range(4, 16))
    assert h3["resolutions"] == ["768P", "2K"]
    assert h3["aspect_ratios"] == [
        "adaptive",
        "21:9",
        "16:9",
        "4:3",
        "1:1",
        "3:4",
        "9:16",
    ]
    assert (
        validate_video_parameters(
            model_id="MiniMax-H3",
            provider="minimax",
            duration=15,
            resolution="2K",
        )
        is None
    )


def test_media_channels_only_include_configured_providers(monkeypatch):
    monkeypatch.setenv("VOLC_LLM_API_KEY", "volc-key")
    monkeypatch.setenv("MINIMAX_LLM_API_KEY", "minimax-key")
    monkeypatch.setenv("TENCENT_SECRET_ID", "")
    monkeypatch.setenv("TENCENT_SECRET_KEY", "")
    monkeypatch.delenv("NEWAPI_LLM_API_KEY", raising=False)
    monkeypatch.delenv("NEWAPI_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("NEWAPI_IMAGE_MODEL", raising=False)
    get_settings.cache_clear()

    assert {item["id"] for item in list_image_channels()} == {
        "volcengine",
        "minimax",
    }
    assert {item["id"] for item in list_video_channels()} == {
        "volcengine",
        "minimax",
    }
    assert any(
        item["provider"] == "minimax" and item["id"] == "image-01" for item in list_image_models()
    )
    assert any(
        item["provider"] == "minimax" and item["id"] == "MiniMax-Hailuo-2.3-Fast"
        for item in list_video_models()
    )
    get_settings.cache_clear()


def test_managed_volcengine_catalog_matches_admin_model_list(monkeypatch):
    configured_images = [
        "doubao-seedream-5-0-260128",
        "doubao-seedream-5-0-pro-260628",
    ]
    configured_videos = [
        "doubao-seedance-2-0-mini-260615",
        "doubao-seedance-custom-endpoint",
    ]
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("volcengine", "image"),
        {
            "provider": "volcengine",
            "capability": "image",
            "enabled": True,
            "is_default": True,
            "version": 3,
            "api_key": "test-key",
            "base_url": "https://ark.example/api/v3",
            "default_model": configured_images[0],
            "models": configured_images,
            "config": {},
            "last_test_status": "success",
        },
    )
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("volcengine", "video"),
        {
            "provider": "volcengine",
            "capability": "video",
            "enabled": True,
            "is_default": True,
            "version": 4,
            "api_key": "test-key",
            "base_url": "https://ark.example/api/v3",
            "default_model": configured_videos[0],
            "models": configured_videos,
            "config": {},
            "last_test_status": "success",
        },
    )

    catalog = catalog_payload()
    volc_images = [
        item["id"] for item in catalog["image_models"] if item["provider"] == "volcengine"
    ]
    volc_videos = [
        item["id"] for item in catalog["video_models"] if item["provider"] == "volcengine"
    ]
    assert volc_images == configured_images
    assert volc_videos == configured_videos
    assert {item["id"] for item in list_image_channels()} >= {"volcengine"}
    assert {item["id"] for item in list_video_channels()} >= {"volcengine"}
