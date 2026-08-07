from boombuble.config import get_settings
from boombuble.media.model_catalog import (
    catalog_payload,
    list_image_channels,
    list_image_models,
    list_video_channels,
    list_video_models,
)
from boombuble.pipeline_options import resolve_image_model, resolve_video_model


def test_catalog_has_defaults():
    cat = catalog_payload()
    assert {item["id"] for item in cat["llm"]["channels"]} >= {
        "volcengine",
        "tencent",
        "newapi",
        "minimax",
        "deepseek",
    }
    assert cat["llm"]["default_provider"]
    assert all("api_key" not in item for item in cat["llm"]["channels"])
    assert cat["defaults"]["image_model"]
    assert cat["defaults"]["video_model"]
    assert len(list_image_models()) >= 2
    assert len(list_video_models()) >= 1


def test_resolve_image_model_from_brief():
    mid = resolve_image_model(
        product_brief={"image_model": "doubao-seedream-5-0-260128"}
    )
    assert mid == "doubao-seedream-5-0-260128"


def test_resolve_video_model_priority():
    mid = resolve_video_model(
        input_data={"video_model": "doubao-seedance-1-5-pro-251215"},
        product_brief={"video_model": "doubao-seedance-2-0-mini-260615"},
    )
    assert mid == "doubao-seedance-1-5-pro-251215"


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
        item["provider"] == "minimax" and item["id"] == "image-01"
        for item in list_image_models()
    )
    assert any(
        item["provider"] == "minimax"
        and item["id"] == "MiniMax-Hailuo-2.3-Fast"
        for item in list_video_models()
    )
    get_settings.cache_clear()
