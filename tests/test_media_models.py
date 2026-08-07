from boombuble.media.model_catalog import catalog_payload, list_image_models, list_video_models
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
