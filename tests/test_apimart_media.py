from __future__ import annotations

import json
from typing import Any

from boombuble import provider_config
from boombuble.media.apimart import APIMartClient
from boombuble.media.factory import get_image_client, get_video_client


class _Response:
    def __init__(self, payload: dict[str, Any], status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self) -> dict[str, Any]:
        return self._payload


def test_apimart_media_factories_use_managed_models(monkeypatch):
    for capability, model in (
        ("image", "gpt-image-2"),
        ("video", "doubao-seedance-2.0"),
    ):
        monkeypatch.setitem(
            provider_config._OVERRIDES,
            ("apimart", capability),
            {
                "provider": "apimart",
                "capability": capability,
                "enabled": True,
                "api_key": "apimart-key",
                "base_url": "https://api.apimart.ai/v1",
                "default_model": model,
                "config": {},
                "last_test_status": "success",
            },
        )
    get_image_client.cache_clear()
    get_video_client.cache_clear()

    image_client = get_image_client("apimart")
    video_client = get_video_client("apimart")

    assert isinstance(image_client, APIMartClient)
    assert image_client.image_model == "gpt-image-2"
    assert isinstance(video_client, APIMartClient)
    assert video_client.video_model == "doubao-seedance-2.0"
    get_image_client.cache_clear()
    get_video_client.cache_clear()


def test_apimart_media_factories_execute_queued_public_snapshot(monkeypatch):
    for capability in ("image", "video"):
        monkeypatch.setitem(
            provider_config._OVERRIDES,
            ("apimart", capability),
            {
                "provider": "apimart",
                "capability": capability,
                "enabled": True,
                "api_key": "rotated-key",
                "base_url": "https://queued.example/v1",
                "default_model": f"current-{capability}",
                "config": {},
                "last_test_status": None,
            },
        )
    get_image_client.cache_clear()
    get_video_client.cache_clear()
    image_snapshot = json.dumps(
        {
            "name": "apimart",
            "capability": "image",
            "base_url": "https://queued.example/v1",
            "model": "queued-image",
            "config": {},
            "verified_at_enqueue": True,
        },
        sort_keys=True,
    )
    video_snapshot = json.dumps(
        {
            "name": "apimart",
            "capability": "video",
            "base_url": "https://queued.example/v1",
            "model": "queued-video",
            "config": {},
            "verified_at_enqueue": True,
        },
        sort_keys=True,
    )

    image_client = get_image_client("apimart", None, image_snapshot)
    video_client = get_video_client("apimart", video_snapshot)

    assert image_client.api_key == "rotated-key"
    assert image_client.base_url == "https://queued.example/v1"
    assert image_client.image_model == "queued-image"
    assert video_client.api_key == "rotated-key"
    assert video_client.base_url == "https://queued.example/v1"
    assert video_client.video_model == "queued-video"
    get_image_client.cache_clear()
    get_video_client.cache_clear()


async def test_apimart_image_submit_poll_and_result(monkeypatch):
    responses = iter(
        [
            _Response(
                {
                    "code": 200,
                    "data": [{"status": "submitted", "task_id": "image-task"}],
                }
            ),
            _Response(
                {
                    "code": 200,
                    "data": {
                        "id": "image-task",
                        "status": "completed",
                        "result": {"images": [{"url": ["https://cdn.example/result.png"]}]},
                    },
                }
            ),
        ]
    )
    calls: list[tuple[str, str, dict[str, Any] | None]] = []

    class Client:
        def __init__(self, **_: Any) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: Any):
            return None

        async def post(self, url: str, *, headers: dict[str, str], json: dict[str, Any]):
            assert headers["Authorization"] == "Bearer apimart-key"
            calls.append(("POST", url, json))
            return next(responses)

        async def get(self, url: str, *, headers: dict[str, str]):
            assert headers["Authorization"] == "Bearer apimart-key"
            calls.append(("GET", url, None))
            return next(responses)

    monkeypatch.setattr("boombuble.media.apimart.httpx.AsyncClient", Client)
    client = APIMartClient(
        api_key="apimart-key",
        image_model="gpt-image-2",
        poll_interval_sec=0,
    )

    result = await client.generate(
        "古风角色设定图",
        size="1440x2560",
        image=["https://cdn.example/reference.png"],
        extra={"resolution": "2k"},
    )

    assert result.urls == ["https://cdn.example/result.png"]
    assert calls[0] == (
        "POST",
        "https://api.apimart.ai/v1/images/generations",
        {
            "model": "gpt-image-2",
            "prompt": "古风角色设定图",
            "n": 1,
            "size": "9:16",
            "image_urls": ["https://cdn.example/reference.png"],
            "resolution": "2k",
        },
    )
    assert calls[1][1].endswith("/tasks/image-task?language=zh")


async def test_apimart_image_poll_retries_transient_query_timeout(monkeypatch):
    responses = iter(
        [
            _Response(
                {"code": 200, "data": [{"status": "submitted", "task_id": "image-task"}]}
            ),
            RuntimeError("APIMart network failed: ReadTimeout: temporary upstream timeout"),
            _Response(
                {
                    "code": 200,
                    "data": {
                        "id": "image-task",
                        "status": "completed",
                        "result": {"images": [{"url": "https://cdn.example/result.png"}]},
                    },
                }
            ),
        ]
    )

    class Client:
        def __init__(self, **_: Any) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: Any):
            return None

        async def post(self, *_: Any, **__: Any):
            return next(responses)

        async def get(self, *_: Any, **__: Any):
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return response

    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("boombuble.media.apimart.httpx.AsyncClient", Client)
    monkeypatch.setattr("boombuble.media.apimart.asyncio.sleep", no_sleep)
    client = APIMartClient(
        api_key="apimart-key",
        poll_interval_sec=0,
        task_query_retries=1,
    )

    result = await client.generate("测试重试")

    assert result.urls == ["https://cdn.example/result.png"]


async def test_apimart_video_uses_model_specific_reference_field(monkeypatch):
    responses = iter(
        [
            _Response(
                {
                    "code": 200,
                    "data": [{"status": "submitted", "task_id": "video-task"}],
                }
            ),
            _Response(
                {
                    "code": 200,
                    "data": {
                        "id": "video-task",
                        "status": "completed",
                        "result": {"videos": [{"url": "https://cdn.example/result.mp4"}]},
                    },
                }
            ),
        ]
    )
    bodies: list[dict[str, Any]] = []

    class Client:
        def __init__(self, **_: Any) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: Any):
            return None

        async def post(self, _: str, *, headers: dict[str, str], json: dict[str, Any]):
            assert headers["Authorization"] == "Bearer apimart-key"
            bodies.append(json)
            return next(responses)

        async def get(self, _: str, *, headers: dict[str, str]):
            assert headers["Authorization"] == "Bearer apimart-key"
            return next(responses)

    monkeypatch.setattr("boombuble.media.apimart.httpx.AsyncClient", Client)
    client = APIMartClient(
        api_key="apimart-key",
        video_model="MiniMax-Hailuo-2.3-Fast",
        poll_interval_sec=0,
    )

    result = await client.generate_i2v(
        prompt="角色转身看向镜头",
        image_urls=["https://cdn.example/first.png"],
        duration=6,
        ratio="9:16",
        resolution="1080p",
        generate_audio=True,
    )

    assert result.video_url == "https://cdn.example/result.mp4"
    assert bodies == [
        {
            "model": "MiniMax-Hailuo-2.3-Fast",
            "prompt": "角色转身看向镜头",
            "duration": 6,
            "resolution": "1080p",
            "first_frame_image": "https://cdn.example/first.png",
        }
    ]
