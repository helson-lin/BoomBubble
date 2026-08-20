import json

from boombuble import provider_config
from boombuble.config import get_settings
from boombuble.media.factory import get_image_client
from boombuble.media.model_catalog import catalog_payload
from boombuble.media.tencent_image import (
    TencentAiartImageClient,
    TencentHunyuanImageClient,
    TencentTokenHubImageClient,
)
from boombuble.media.tencent_mps import TencentMpsVideoClient


async def test_tokenhub_lite_uses_bearer_endpoint(monkeypatch):
    captured: dict[str, object] = {}

    class Response:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {"data": [{"url": "https://cdn.example/image.jpg"}]}

    class Client:
        def __init__(self, **_: object):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: object):
            return None

        async def post(self, url: str, *, headers: dict[str, str], json: dict):
            captured.update(url=url, headers=headers, body=json)
            return Response()

    monkeypatch.setattr("boombuble.media.tencent_image.httpx.AsyncClient", Client)
    client = TencentTokenHubImageClient(
        api_key="tokenhub-key",
        base_url="https://tokenhub.tencentmaas.com/v1",
    )
    result = await client.generate(
        "电商产品图",
        resolution="720:1280",
        model="hy-image-lite",
    )

    assert result.urls == ["https://cdn.example/image.jpg"]
    assert captured == {
        "url": "https://tokenhub.tencentmaas.com/v1/api/image/lite",
        "headers": {
            "Authorization": "Bearer tokenhub-key",
            "Content-Type": "application/json",
            "X-TC-Version": "2023-09-01",
        },
        "body": {
            "model": "hy-image-lite",
            "prompt": "电商产品图",
            "resolution": "720:1280",
            "logo_add": 0,
            "rsp_img_type": "url",
        },
    }


async def test_tokenhub_v3_submits_and_polls(monkeypatch):
    calls: list[tuple[str, dict]] = []

    class Response:
        status_code = 200
        text = ""

        def __init__(self, payload: dict):
            self.payload = payload

        def json(self):
            return self.payload

    class Client:
        def __init__(self, **_: object):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: object):
            return None

        async def post(self, url: str, *, headers: dict[str, str], json: dict):
            calls.append((url, json))
            if url.endswith("/submit"):
                return Response({"id": "job-1", "status": "queued"})
            return Response(
                {
                    "status": "completed",
                    "data": [{"url": "https://cdn.example/v3.jpg"}],
                }
            )

    monkeypatch.setattr("boombuble.media.tencent_image.httpx.AsyncClient", Client)
    client = TencentTokenHubImageClient(
        api_key="tokenhub-key",
        poll_interval_sec=0,
    )
    result = await client.generate(
        "保持商品一致",
        image=["https://cdn.example/ref.jpg"],
        model="hy-image-v3.0",
    )

    assert result.urls == ["https://cdn.example/v3.jpg"]
    assert calls[0][1]["images"] == ["https://cdn.example/ref.jpg"]
    assert calls[1][1] == {"model": "hy-image-v3.0", "id": "job-1"}


async def test_tokenhub_reports_nested_tencent_error(monkeypatch):
    class Response:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {
                "Response": {
                    "Error": {
                        "Code": "MissingParameter",
                        "Message": "missing X-TC-Version",
                    }
                }
            }

    class Client:
        def __init__(self, **_: object):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: object):
            return None

        async def post(self, *_: object, **__: object):
            return Response()

    monkeypatch.setattr("boombuble.media.tencent_image.httpx.AsyncClient", Client)
    client = TencentTokenHubImageClient(api_key="tokenhub-key")

    try:
        await client.generate("测试错误")
    except RuntimeError as exc:
        assert str(exc) == (
            "Tencent TokenHub image API MissingParameter: missing X-TC-Version"
        )
    else:
        raise AssertionError("expected nested Tencent API error")


async def test_aiart_v3_uses_tc3_job_api_and_reference_values(monkeypatch):
    calls: list[tuple[str, dict]] = []
    client = TencentAiartImageClient(
        secret_id="secret-id",
        secret_key="secret-key",
        poll_interval_sec=0,
    )

    async def fake_call(action: str, body: dict):
        calls.append((action, body))
        if action == "SubmitTextToImageJob":
            return {"JobId": "aiart-job"}
        return {
            "JobStatusCode": "5",
            "ResultImage": ["https://cdn.example/aiart-v3.jpg"],
        }

    monkeypatch.setattr(client, "_call", fake_call)
    result = await client.generate(
        "保持商品一致",
        image=["data:image/png;base64,aW1hZ2U=", "https://cdn.example/ref.jpg"],
        model="hy-image-v3.0",
        resolution="720:1280",
    )

    assert result.urls == ["https://cdn.example/aiart-v3.jpg"]
    assert calls == [
        (
            "SubmitTextToImageJob",
            {
                "Prompt": "保持商品一致",
                "Resolution": "720:1280",
                "LogoAdd": 0,
                "Revise": 1,
                "Images": ["aW1hZ2U=", "https://cdn.example/ref.jpg"],
            },
        ),
        ("QueryTextToImageJob", {"JobId": "aiart-job"}),
    ]


async def test_aiart_lite_uses_sync_text_to_image_api(monkeypatch):
    calls: list[tuple[str, dict]] = []
    client = TencentAiartImageClient(
        secret_id="secret-id",
        secret_key="secret-key",
    )

    async def fake_call(action: str, body: dict):
        calls.append((action, body))
        return {"ResultImage": "https://cdn.example/aiart-lite.jpg"}

    monkeypatch.setattr(client, "_call", fake_call)
    result = await client.generate(
        "电商商品图",
        image="https://cdn.example/ignored-reference.jpg",
        model="hy-image-lite",
        resolution="720:1280",
    )

    assert result.urls == ["https://cdn.example/aiart-lite.jpg"]
    assert calls == [
        (
            "TextToImageLite",
            {
                "Prompt": "电商商品图",
                "Resolution": "720:1280",
                "LogoAdd": 0,
                "RspImgType": "url",
            },
        )
    ]


def test_tencent_secret_credentials_route_new_models_to_aiart(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("tencent", "image"),
        {
            "provider": "tencent",
            "capability": "image",
            "enabled": True,
            "is_default": True,
            "version": 1,
            "secret_id": "secret-id",
            "secret_key": "secret-key",
            "base_url": "https://hunyuan.tencentcloudapi.com",
            "default_model": "hunyuan-image",
            "models": ["hunyuan-image", "hy-image-v3.0"],
            "config": {"region": "ap-guangzhou"},
            "last_test_status": "success",
        },
    )
    get_image_client.cache_clear()

    client = get_image_client("tencent", "hy-image-v3.0")

    assert isinstance(client, TencentAiartImageClient)
    assert client.base_url == "https://aiart.tencentcloudapi.com"
    get_image_client.cache_clear()


def test_queued_tencent_aiart_snapshot_does_not_switch_to_tokenhub(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("tencent", "image"),
        {
            "provider": "tencent",
            "capability": "image",
            "enabled": True,
            "version": 2,
            "api_key": "current-tokenhub-key",
            "secret_id": "rotated-id",
            "secret_key": "rotated-key",
            "base_url": "https://tokenhub.tencentmaas.com/v1",
            "default_model": "hy-image-v3.0",
            "config": {"region": "ap-guangzhou"},
            "last_test_status": "success",
        },
    )
    snapshot = json.dumps(
        {
            "name": "tencent",
            "capability": "image",
            "adapter": "tencent_aiart",
            "base_url": "https://aiart.tencentcloudapi.com",
            "model": "hy-image-v3.0",
            "verified_at_enqueue": True,
            "config": {"region": "ap-guangzhou"},
            "adapter_config": {
                "base_url": "https://aiart.tencentcloudapi.com",
                "api_version": "2099-01-01",
                "region": "ap-shanghai",
            },
        }
    )
    get_image_client.cache_clear()

    client = get_image_client("tencent", "hy-image-v3.0", snapshot)

    assert isinstance(client, TencentAiartImageClient)
    assert client.secret_id == "rotated-id"
    assert client.base_url == "https://aiart.tencentcloudapi.com"
    assert client.version == "2099-01-01"
    assert client.region == "ap-shanghai"
    get_image_client.cache_clear()


def test_legacy_hunyuan_reference_uses_documented_image_fields():
    assert TencentHunyuanImageClient._content_image("https://cdn.example/reference.png") == {
        "ImageUrl": "https://cdn.example/reference.png"
    }
    assert TencentHunyuanImageClient._content_image("data:image/png;base64,aW1hZ2U=") == {
        "ImageBase64": "aW1hZ2U="
    }


async def test_tencent_mps_maps_video_models_and_reference_images(monkeypatch):
    calls: list[tuple[str, dict]] = []
    client = TencentMpsVideoClient(
        secret_id="secret-id",
        secret_key="secret-key",
        poll_interval_sec=0,
    )

    async def fake_call(action: str, body: dict):
        calls.append((action, body))
        if action == "CreateAigcVideoTask":
            return {"TaskId": "video-job"}
        return {"Status": "DONE", "VideoUrls": ["https://cdn.example/video.mp4"]}

    monkeypatch.setattr(client, "_call", fake_call)
    result = await client.generate_i2v(
        image_urls=[
            "https://cdn.example/subject-a.jpg",
            "https://cdn.example/subject-b.jpg",
        ],
        prompt="主体一致的视频",
        duration=10,
        resolution="1080P",
        model="vidu-video-q3",
        mode="reference",
        generate_audio=True,
    )

    create = calls[0][1]
    assert create["ModelName"] == "Vidu"
    assert create["ModelVersion"] == "Q3"
    assert create["Duration"] == 10
    assert create["ImageInfos"] == [
        {
            "ImageUrl": "https://cdn.example/subject-a.jpg",
            "ReferenceType": "subject_1",
        },
        {
            "ImageUrl": "https://cdn.example/subject-b.jpg",
            "ReferenceType": "subject_2",
        },
    ]
    assert result.video_url == "https://cdn.example/video.mp4"
    assert result.model == "vidu-video-q3"


def test_tencent_admin_models_match_canvas_catalog(monkeypatch):
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("tencent", "image"),
        {
            "provider": "tencent",
            "capability": "image",
            "enabled": True,
            "is_default": True,
            "version": 1,
            "api_key": "tokenhub-key",
            "base_url": "https://tokenhub.tencentmaas.com/v1",
            "default_model": "hy-image-lite",
            "models": ["hy-image-lite", "hy-image-v3.0"],
            "config": {},
            "last_test_status": "success",
        },
    )
    monkeypatch.setitem(
        provider_config._OVERRIDES,
        ("tencent", "video"),
        {
            "provider": "tencent",
            "capability": "video",
            "enabled": True,
            "is_default": True,
            "version": 1,
            "secret_id": "secret-id",
            "secret_key": "secret-key",
            "base_url": "https://mps.tencentcloudapi.com",
            "default_model": "kling-video-v3",
            "models": [
                "kling-video-v3",
                "minimax-video-v2.3",
                "vidu-video-q3",
            ],
            "config": {"region": "ap-guangzhou", "version": "2019-06-12"},
            "last_test_status": "success",
        },
    )

    catalog = catalog_payload()
    assert [item["id"] for item in catalog["image_models"] if item["provider"] == "tencent"] == [
        "hy-image-lite",
        "hy-image-v3.0",
    ]
    assert [item["id"] for item in catalog["video_models"] if item["provider"] == "tencent"] == [
        "kling-video-v3",
        "minimax-video-v2.3",
        "vidu-video-q3",
    ]
    assert {item["id"] for item in catalog["video_channels"]} >= {"tencent"}


def test_tencent_tts_secret_does_not_implicitly_enable_video(monkeypatch):
    monkeypatch.setenv("TENCENT_SECRET_ID", "tts-secret-id")
    monkeypatch.setenv("TENCENT_SECRET_KEY", "tts-secret-key")
    monkeypatch.setenv("VIDEO_PROVIDER", "volcengine")
    get_settings.cache_clear()

    assert provider_config.provider_available("tencent", "video") is False

    get_settings.cache_clear()


def test_legacy_tencent_image_environment_fallback_is_preserved(monkeypatch):
    monkeypatch.delenv("TENCENT_IMAGE_API_KEY", raising=False)
    monkeypatch.setenv("TENCENT_SECRET_ID", "legacy-secret-id")
    monkeypatch.setenv("TENCENT_SECRET_KEY", "legacy-secret-key")
    monkeypatch.setenv("IMAGE_PROVIDER", "tencent")
    get_settings.cache_clear()

    config = provider_config.effective_config("tencent", "image")
    assert config["base_url"] == "https://hunyuan.tencentcloudapi.com"
    assert config["default_model"] == "hunyuan-image"
    assert config["secret_id"] == "legacy-secret-id"
    assert provider_config.provider_available("tencent", "image") is True

    get_settings.cache_clear()
