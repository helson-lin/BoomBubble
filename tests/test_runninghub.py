import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from PIL import Image

from boombuble.media.runninghub import (
    RunningHubClient,
    _published_endpoint_path,
    discover_processing_bindings,
    embed_mask_as_source_alpha,
    has_processing_workflow,
    validate_processing_config,
)


def _config() -> dict:
    return {
        "workflows": {
            "outpaint": {
                "endpoint": "/run/workflow/2002",
            },
            "upscale": {
                "endpoint": "/run/workflow/2003",
            },
            "inpaint": {
                "endpoint": "/run/workflow/2004148282525949953",
                "static_node_info": [
                    {"nodeId": "14", "fieldName": "steps", "fieldValue": 24}
                ],
            },
        }
    }


def _workflow_json() -> dict:
    return {
        "107": {
            "class_type": "LoadImage",
            "inputs": {"image": "source.png"},
            "_meta": {"title": "加载图像"},
        },
        "223": {
            "class_type": "PrimitiveStringMultiline",
            "inputs": {"value": "默认提示词"},
            "_meta": {"title": "String (Multiline)"},
        },
        "284": {
            "class_type": "TextEncodeQwenImageEditPlusCustom_lrzjason",
            "inputs": {
                "instruction": "固定指令",
                "prompt": ["223", 0],
                "image": ["107", 0],
            },
            "_meta": {"title": "TextEncodeQwenImageEditPlus"},
        },
        "323": {
            "class_type": "InpaintCrop",
            "inputs": {
                "image": ["107", 0],
                "mask": ["107", 1],
                "padding": 32,
                "blur_mask_pixels": 8,
            },
            "_meta": {"title": "局部重绘（裁剪）"},
        },
        "14": {
            "class_type": "KSampler",
            "inputs": {"steps": 20, "model": ["20", 0]},
        },
    }


def _png_bytes(*, mode: str, pixels: list, size: tuple[int, int]) -> bytes:
    image = Image.new(mode, size)
    image.putdata(pixels)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def test_runninghub_processing_config_allows_per_feature_endpoints():
    validate_processing_config(_config())
    assert has_processing_workflow(_config(), "remove_background") is False
    assert has_processing_workflow(_config(), "outpaint") is True
    with pytest.raises(ValueError, match="至少需要配置一个"):
        validate_processing_config({"workflows": {}})


def test_runninghub_discovers_processing_bindings_from_workflow_json():
    assert discover_processing_bindings(_workflow_json(), kind="inpaint") == {
        "input": "107.image",
        "mask_mode": "source_alpha",
        "prompt": "223.value",
    }


def test_runninghub_embeds_white_edit_mask_in_source_alpha():
    source = _png_bytes(
        mode="RGB",
        pixels=[(255, 0, 0), (0, 255, 0)],
        size=(2, 1),
    )
    mask = _png_bytes(mode="L", pixels=[255, 0], size=(2, 1))

    merged = embed_mask_as_source_alpha(source, mask)

    with Image.open(io.BytesIO(merged)) as image:
        assert image.mode == "RGBA"
        alpha = image.getchannel("A")
        assert [alpha.getpixel((x, 0)) for x in range(2)] == [0, 255]


async def test_runninghub_connection_validation_discovers_every_endpoint():
    workflow_ids: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/openapi/getJsonApiFormat"
        body = json.loads(request.content)
        workflow_ids.append(body["workflowId"])
        return httpx.Response(
            200,
            json={"code": 0, "data": {"prompt": json.dumps(_workflow_json())}},
        )

    client = RunningHubClient(
        api_key="rh-secret",
        transport=httpx.MockTransport(handler),
    )
    await client.validate_processing_workflows(_config())
    assert workflow_ids == ["2002", "2003", "2004148282525949953"]


def test_runninghub_published_endpoint_accepts_path_id_or_run_url_only():
    expected = "/run/workflow/2004148282525949953"
    assert _published_endpoint_path("2004148282525949953") == expected
    assert _published_endpoint_path(expected) == expected
    assert (
        _published_endpoint_path(
            "https://www.runninghub.cn/run/workflow/2004148282525949953"
        )
        == expected
    )
    with pytest.raises(ValueError, match="/run/workflow"):
        _published_endpoint_path(
            "https://www.runninghub.cn/call-api/api-detail/2004375142916210689"
        )


async def test_runninghub_uploads_inputs_submits_workflow_and_queries_v2_result():
    requests: list[httpx.Request] = []
    upload_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal upload_count
        requests.append(request)
        assert request.headers["authorization"] == "Bearer rh-secret"
        if request.url.path == "/api/openapi/getJsonApiFormat":
            body = json.loads(request.content)
            assert body == {
                "apiKey": "rh-secret",
                "workflowId": "2004148282525949953",
            }
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {"prompt": json.dumps(_workflow_json())},
                },
            )
        if request.url.path == "/openapi/v2/media/upload/binary":
            upload_count += 1
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "message": "success",
                    "data": {"fileName": f"openapi/input-{upload_count}.png"},
                },
            )
        if request.url.path == "/run/workflow/2004148282525949953":
            body = json.loads(request.content)
            assert "workflowId" not in body
            assert "apiKey" not in body
            assert "accessPassword" not in body
            assert body["nodeInfoList"] == [
                {"nodeId": "107", "fieldName": "image", "fieldValue": "openapi/input-1.png"},
                {"nodeId": "223", "fieldName": "value", "fieldValue": "重绘杯子"},
                {"nodeId": "14", "fieldName": "steps", "fieldValue": 24},
            ]
            return httpx.Response(
                200,
                json={
                    "taskId": "task-1",
                    "status": "RUNNING",
                    "results": None,
                },
            )
        if request.url.path == "/openapi/v2/query":
            return httpx.Response(
                200,
                json={
                    "taskId": "task-1",
                    "status": "SUCCESS",
                    "results": [{"url": "https://cdn.example/result.png", "outputType": "png"}],
                },
            )
        raise AssertionError(f"unexpected request: {request.url}")

    client = RunningHubClient(
        api_key="rh-secret",
        base_url="https://www.runninghub.cn",
        poll_interval_sec=0.1,
        transport=httpx.MockTransport(handler),
    )
    result = await client.run_processing_workflow(
        kind="inpaint",
        config=_config(),
        source_bytes=_png_bytes(
            mode="RGB",
            pixels=[(255, 0, 0), (0, 255, 0)],
            size=(2, 1),
        ),
        mask_bytes=_png_bytes(mode="L", pixels=[255, 0], size=(2, 1)),
        prompt="重绘杯子",
        operation_config={"repair_radius": 32},
        access_password="workflow-pass",
    )

    assert result.task_id == "task-1"
    assert result.urls == ["https://cdn.example/result.png"]
    assert [request.url.path for request in requests] == [
        "/api/openapi/getJsonApiFormat",
        "/openapi/v2/media/upload/binary",
        "/run/workflow/2004148282525949953",
        "/openapi/v2/query",
    ]


async def test_runninghub_keeps_legacy_workflow_id_submission_compatible():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/task/openapi/create"
        body = json.loads(request.content)
        assert body == {
            "apiKey": "rh-secret",
            "workflowId": "1904136902449209346",
            "nodeInfoList": [],
            "accessPassword": "workflow-pass",
        }
        return httpx.Response(200, json={"code": 0, "data": {"taskId": "legacy-1"}})

    client = RunningHubClient(
        api_key="rh-secret",
        transport=httpx.MockTransport(handler),
    )
    task_id = await client.create_workflow_task(
        workflow_id="1904136902449209346",
        node_info_list=[],
        access_password="workflow-pass",
    )
    assert task_id == "legacy-1"


async def test_runninghub_account_probe_and_cancel_use_documented_endpoints():
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/uc/openapi/accountStatus":
            return httpx.Response(
                200,
                json={"code": 0, "data": {"remainCoins": "99", "currency": "CNY"}},
            )
        if request.url.path == "/task/openapi/cancel":
            return httpx.Response(200, json={"code": 0, "msg": "success", "data": None})
        raise AssertionError(f"unexpected request: {request.url}")

    client = RunningHubClient(
        api_key="rh-secret",
        transport=httpx.MockTransport(handler),
    )
    assert (await client.account_status())["remainCoins"] == "99"
    assert await client.cancel_task("task-1") is True
    assert paths == ["/uc/openapi/accountStatus", "/task/openapi/cancel"]


async def test_runninghub_result_is_copied_to_durable_canvas_storage(monkeypatch):
    from boombuble.agents import free_node

    storage = SimpleNamespace(put_bytes=AsyncMock(return_value="file:///stored/result.png"))
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    monkeypatch.setattr(free_node, "_media_bytes", AsyncMock(return_value=b"png-result"))

    output = await free_node._persist_runninghub_processing(
        job_id="job",
        version=2,
        node_id="upscale",
        kind="upscale",
        prompt="",
        task_id="task-1",
        remote_url="https://cdn.example/result.png?signature=short-lived",
    )

    assert output["provider_task_id"] == "task-1"
    assert output["variants"][0]["local_uri"] == "file:///stored/result.png"
    assert output["variants"][0]["remote_url"].startswith("https://cdn.example/")
    assert "RunningHub AI 超分" in output["message"]
    storage.put_bytes.assert_awaited_once()


async def test_runninghub_private_oss_result_uses_authorized_media_reader(monkeypatch):
    from boombuble.agents import free_node

    storage = SimpleNamespace(put_bytes=AsyncMock(return_value="file:///stored/result.png"))
    media_bytes = AsyncMock(return_value=b"png-result")
    monkeypatch.setattr(free_node, "get_storage", lambda: storage)
    monkeypatch.setattr(free_node, "_media_bytes", media_bytes)

    await free_node._persist_runninghub_processing(
        job_id="job",
        version=2,
        node_id="upscale",
        kind="upscale",
        prompt="",
        task_id="task-1",
        remote_url="https://oss.helson-lin.cn/jobs/result.png",
    )

    media_bytes.assert_awaited_once_with("https://oss.helson-lin.cn/jobs/result.png")
