import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from boombuble.media.runninghub import (
    RunningHubClient,
    _published_endpoint_path,
    validate_processing_config,
)


def _config() -> dict:
    return {
        "workflows": {
            "remove_background": {
                "endpoint": "/run/workflow/2001",
                "input": "10.image",
            },
            "outpaint": {
                "endpoint": "/run/workflow/2002",
                "input": "10.image",
                "prompt": "11.text",
                "parameters": {
                    "expand_pixels": "12.pixels",
                    "fill_mode": "13.mode",
                },
            },
            "upscale": {
                "endpoint": "/run/workflow/2003",
                "input": "10.image",
                "parameters": {"scale_factor": "12.scale_by"},
            },
            "inpaint": {
                "endpoint": "/run/workflow/2004148282525949953",
                "input": "10.image",
                "mask": "11.image",
                "prompt": "12.text",
                "parameters": {"repair_radius": "13.radius"},
                "static_node_info": [
                    {"nodeId": "14", "fieldName": "steps", "fieldValue": 24}
                ],
            },
        }
    }


def test_runninghub_processing_config_requires_all_workflows_and_bindings():
    validate_processing_config(_config())
    broken = _config()
    del broken["workflows"]["inpaint"]["mask"]
    with pytest.raises(ValueError, match="inpaint.mask"):
        validate_processing_config(broken)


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
                {"nodeId": "10", "fieldName": "image", "fieldValue": "openapi/input-1.png"},
                {"nodeId": "11", "fieldName": "image", "fieldValue": "openapi/input-2.png"},
                {"nodeId": "12", "fieldName": "text", "fieldValue": "重绘杯子"},
                {"nodeId": "13", "fieldName": "radius", "fieldValue": 32},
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
        source_bytes=b"source",
        mask_bytes=b"mask",
        prompt="重绘杯子",
        operation_config={"repair_radius": 32},
        access_password="workflow-pass",
    )

    assert result.task_id == "task-1"
    assert result.urls == ["https://cdn.example/result.png"]
    assert [request.url.path for request in requests] == [
        "/openapi/v2/media/upload/binary",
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
    monkeypatch.setattr(free_node, "download_bytes", AsyncMock(return_value=b"png-result"))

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
