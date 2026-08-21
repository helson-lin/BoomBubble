import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from boombuble.agents import free_node
from boombuble.schemas.api import FreeGraphNodeIn, FreeNodeRunRequest


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://127.0.0.1:8000/api/v1/media", False),
        ("http://localhost:8000/api/v1/media", False),
        ("http://192.168.1.8/image.png", False),
        ("https://cdn.example.com/image.png", True),
    ],
)
def test_public_http_url_detection(url: str, expected: bool):
    assert free_node._is_public_http_url(url) is expected


async def test_parent_image_keeps_public_https_when_worker_cannot_fetch(monkeypatch):
    storage = SimpleNamespace(
        resolve_local_path=lambda _uri: None,
        get_bytes=AsyncMock(side_effect=RuntimeError("NoSuchKey")),
    )
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    monkeypatch.setattr(
        free_node,
        "download_bytes",
        AsyncMock(side_effect=RuntimeError("403 Forbidden")),
    )

    parents = await free_node._load_parent_image_bytes(
        ["https://cdn.example.com/jobs/img.jpg"]
    )

    assert parents == [(b"", "https://cdn.example.com/jobs/img.jpg")]


async def test_parent_image_reads_private_oss_with_storage_credentials(monkeypatch):
    png = b"\x89PNG\r\n\x1a\ncontent"
    storage = SimpleNamespace(
        resolve_local_path=lambda _uri: None,
        get_bytes=AsyncMock(return_value=png),
    )
    download = AsyncMock(side_effect=RuntimeError("403 Forbidden"))
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    monkeypatch.setattr(free_node, "download_bytes", download)

    parents = await free_node._load_parent_image_bytes(
        ["https://oss.helson-lin.cn/jobs/img.jpg"]
    )

    assert parents[0][0] == png
    storage.get_bytes.assert_awaited_once_with("https://oss.helson-lin.cn/jobs/img.jpg")
    download.assert_not_awaited()


async def test_parent_image_uses_storage_when_http_download_fails(monkeypatch):
    png = b"\x89PNG\r\n\x1a\ncontent"
    storage = SimpleNamespace(
        resolve_local_path=lambda _uri: None,
        get_bytes=AsyncMock(return_value=png),
    )
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    monkeypatch.setattr(
        free_node,
        "download_bytes",
        AsyncMock(side_effect=RuntimeError("403 Forbidden")),
    )

    parents = await free_node._load_parent_image_bytes(
        ["https://oss.example.com/jobs/img.jpg"]
    )

    assert parents[0][0] == png
    storage.get_bytes.assert_awaited_once_with("https://oss.example.com/jobs/img.jpg")


async def test_media_bytes_reads_private_oss_alias_from_storage(monkeypatch):
    png = b"png-data"
    storage = SimpleNamespace(
        resolve_local_path=lambda _uri: None,
        get_bytes=AsyncMock(return_value=png),
    )
    download = AsyncMock(side_effect=RuntimeError("certificate mismatch"))
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    monkeypatch.setattr(free_node, "download_bytes", download)

    result = await free_node._media_bytes("https://oss.helson-lin.cn/jobs/img.jpg")

    assert result == png
    storage.get_bytes.assert_awaited_once_with("https://oss.helson-lin.cn/jobs/img.jpg")
    download.assert_not_awaited()


async def test_parent_image_reads_storage_when_local_path_is_outside_root(monkeypatch):
    png = b"\x89PNG\r\n\x1a\ncontent"

    def resolve(_uri: str):
        raise ValueError("storage URI is outside the configured local root")

    storage = SimpleNamespace(
        resolve_local_path=resolve,
        get_bytes=AsyncMock(return_value=png),
    )
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)

    parents = await free_node._load_parent_image_bytes(["file:///generated.png"])

    assert parents == [(png, None)]
    storage.get_bytes.assert_awaited_once_with("file:///generated.png")


async def test_local_media_proxy_is_materialized_as_bytes(monkeypatch):
    png = b"\x89PNG\r\n\x1a\ncontent"
    storage = SimpleNamespace(
        resolve_local_path=lambda _uri: None,
        get_bytes=AsyncMock(return_value=png),
    )
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    parents = await free_node._load_parent_image_bytes(
        ["http://127.0.0.1:8000/api/v1/media?uri=file%3A%2F%2Fupload.png"]
    )

    assert parents == [(png, None)]
    storage.get_bytes.assert_awaited_once_with("file://upload.png")
    assert free_node._image_data_url(png).startswith("data:image/png;base64,")


async def test_video_sends_presigned_https_instead_of_data_url(monkeypatch):
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 80
    signed = (
        "https://boombubble.oss-cn-shanghai.aliyuncs.com/jobs/img.jpg"
        "?OSSAccessKeyId=ak&Expires=1700000000&Signature=abc"
    )
    storage = SimpleNamespace(
        resolve_local_path=lambda _uri: None,
        get_bytes=AsyncMock(return_value=png),
        presign_get_url=lambda *_args, **_kwargs: signed,
        put_bytes=AsyncMock(return_value="file:///out.mp4"),
    )
    captured: dict[str, list[str]] = {}

    async def generate_i2v(**kwargs):
        captured["image_urls"] = list(kwargs.get("image_urls") or [])
        return SimpleNamespace(video_url="https://cdn.example.com/v.mp4", model="seedance")

    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    monkeypatch.setattr(
        free_node,
        "get_video_client",
        lambda *_args, **_kwargs: SimpleNamespace(generate_i2v=generate_i2v),
    )
    monkeypatch.setattr(free_node, "download_bytes", AsyncMock(return_value=b"video"))

    output = await free_node.run_gen_video(
        job_id="job",
        version=1,
        node_id="video",
        prompt="镜头推进",
        parent_uris=["https://oss.helson-lin.cn/jobs/img.jpg"],
        product_brief={},
        video_model="doubao-seedance-1-5-pro-251215",
        video_provider="volcengine",
        duration_sec=5,
        aspect_ratio="9:16",
        resolution="720p",
        mode="first_frame",
    )

    assert captured["image_urls"] == [signed]
    assert not captured["image_urls"][0].startswith("data:")
    assert output["ok"] is True


async def test_video_rejects_more_character_references_than_model_supports():
    with pytest.raises(RuntimeError, match="最多支持 1 张参考图"):
        await free_node.run_gen_video(
            job_id="job",
            version=1,
            node_id="video",
            prompt="两个人对话",
            parent_uris=["file:///one.jpg", "file:///two.jpg"],
            product_brief={},
            video_model="doubao-seedance-1-5-pro-251215",
            style_lock="写实电影感统一风格",
            required_reference_count=2,
        )


def test_free_node_run_defaults_to_one_variant():
    request = FreeNodeRunRequest(node_id="image", kind="gen_image")
    assert request.variant_count == 1


def test_free_graph_node_defaults_variant_count_to_one_when_created():
    node = FreeGraphNodeIn(kind="gen_image", prompt="一张图")
    assert node.variant_count is None


def test_free_media_generation_does_not_require_style_lock():
    assert free_node.optional_style_lock(None, {}) == ""
    assert free_node.optional_style_lock("", {"style_lock": ""}) == ""
    assert free_node.optional_style_lock("写实电影感", {}) == "写实电影感"


async def test_image_candidates_fill_provider_short_batch_response():
    requests: list[int] = []

    async def generate(count: int):
        requests.append(count)
        return SimpleNamespace(
            urls=[f"https://example.com/{len(requests)}.jpg"],
            b64_list=[],
        )

    results = await free_node._collect_image_results(generate, 3)

    assert requests == [3, 2, 1]
    assert sum(len(result.urls) for result in results) == 3


async def test_image_candidates_request_only_missing_batch_outputs():
    requests: list[int] = []

    async def generate(count: int):
        requests.append(count)
        urls = ["one", "two"] if len(requests) == 1 else ["three"]
        return SimpleNamespace(urls=urls, b64_list=[])

    results = await free_node._collect_image_results(generate, 3)

    assert requests == [3, 1]
    assert sum(len(result.urls) for result in results) == 3


async def test_video_timeout_query_persists_existing_provider_result(monkeypatch):
    get_task = AsyncMock(
        return_value=SimpleNamespace(
            status="succeeded",
            video_url="https://cdn.example.com/result.mp4",
            model="seedance",
        )
    )
    storage = SimpleNamespace(put_bytes=AsyncMock(return_value="file:///result.mp4"))
    client_calls: list[tuple[str | None, str | None]] = []

    def fake_video_client(provider: str | None, snapshot_json: str | None = None):
        client_calls.append((provider, snapshot_json))
        return SimpleNamespace(get_task=get_task)

    monkeypatch.setattr(
        free_node,
        "get_video_client",
        fake_video_client,
    )
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    monkeypatch.setattr(free_node, "download_bytes", AsyncMock(return_value=b"video"))

    output = await free_node.query_generation(
        request={
            "job_id": "job",
            "version": 2,
            "node_id": "video",
            "kind": "gen_video",
            "provider": "volcengine",
            "prompt": "镜头",
            "provider_config_snapshot": {
                "name": "volcengine",
                "capability": "video",
                "base_url": "https://queued.example/v3",
                "verified_at_enqueue": True,
            },
        },
        provider_task_id="task-123",
    )

    assert output["provider_task_id"] == "task-123"
    assert output["primary_video_uri"] == "file:///result.mp4"
    get_task.assert_awaited_once_with("task-123")
    storage.put_bytes.assert_awaited_once()
    assert client_calls[0][0] == "volcengine"
    assert json.loads(client_calls[0][1] or "{}") == {
        "name": "volcengine",
        "capability": "video",
        "base_url": "https://queued.example/v3",
        "verified_at_enqueue": True,
    }


async def test_runninghub_query_and_cancel_reuse_the_queued_provider_identity(monkeypatch):
    snapshot = {
        "name": "runninghub",
        "capability": "processing",
        "source": "database",
        "config_id": "runninghub-row",
        "config_version": 3,
        "base_url": "https://runninghub.example",
        "verified_at_enqueue": True,
    }
    resolved_snapshots: list[dict] = []

    def resolve(_provider, _capability, queued):
        resolved_snapshots.append(dict(queued))
        return {
            "api_key": "rotated-key",
            "base_url": "https://runninghub.example",
        }

    client = SimpleNamespace(
        query_task=AsyncMock(
            return_value=SimpleNamespace(
                status="SUCCESS",
                urls=["https://cdn.example/result.png"],
            )
        ),
        cancel_task=AsyncMock(return_value=True),
    )
    monkeypatch.setattr(free_node, "effective_execution_config", resolve)
    monkeypatch.setattr(free_node, "ensure_execution_enabled", lambda *_args: None)
    monkeypatch.setattr("boombuble.media.runninghub.RunningHubClient", lambda **_kwargs: client)
    monkeypatch.setattr(
        free_node,
        "_persist_runninghub_processing",
        AsyncMock(return_value={"ok": True}),
    )

    output = await free_node.query_generation(
        request={
            "job_id": "job",
            "version": 1,
            "node_id": "cutout",
            "kind": "remove_background",
            "provider": "runninghub",
            "provider_config_snapshot": snapshot,
        },
        provider_task_id="provider-task",
    )
    cancelled = await free_node.cancel_generation(
        kind="remove_background",
        provider="runninghub",
        provider_task_id="provider-task",
        provider_config_snapshot=snapshot,
    )

    assert output == {"ok": True}
    assert cancelled is True
    assert resolved_snapshots == [snapshot, snapshot]
    client.query_task.assert_awaited_once_with("provider-task")
    client.cancel_task.assert_awaited_once_with("provider-task")
