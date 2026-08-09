"""RunningHub workflow client for canvas image-processing nodes."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

PROCESSING_KINDS = ("remove_background", "outpaint", "upscale", "inpaint")
_PUBLISHED_ENDPOINT = re.compile(r"/run/workflow/([0-9]+)")


@dataclass
class RunningHubTaskResult:
    task_id: str
    status: str
    urls: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


def _binding(value: Any, *, label: str) -> tuple[str, str]:
    if isinstance(value, dict):
        node_id = str(value.get("node_id") or value.get("nodeId") or "").strip()
        field_name = str(value.get("field_name") or value.get("fieldName") or "").strip()
    else:
        node_id, separator, field_name = str(value or "").strip().partition(".")
        if not separator:
            field_name = ""
    if not node_id or not field_name:
        raise ValueError(f"RunningHub {label} 映射应为 nodeId.fieldName")
    return node_id, field_name


def _node_override(binding: Any, value: Any, *, label: str) -> dict[str, Any]:
    node_id, field_name = _binding(binding, label=label)
    return {"nodeId": node_id, "fieldName": field_name, "fieldValue": value}


def _published_endpoint_path(value: Any) -> str:
    raw = str(value or "").strip()
    if raw.isdigit():
        return f"/run/workflow/{raw}"
    parsed = urlparse(raw)
    if parsed.scheme or parsed.netloc:
        if parsed.scheme != "https" or parsed.netloc not in {
            "runninghub.cn",
            "www.runninghub.cn",
        }:
            raise ValueError("RunningHub Endpoint 必须属于 runninghub.cn")
        path = parsed.path
    else:
        path = raw
    match = _PUBLISHED_ENDPOINT.fullmatch(path.rstrip("/"))
    if not match:
        raise ValueError("RunningHub Endpoint 应为 /run/workflow/<数字 ID>")
    return f"/run/workflow/{match.group(1)}"


def validate_processing_config(config: dict[str, Any]) -> None:
    workflows = config.get("workflows")
    if not isinstance(workflows, dict):
        raise ValueError("RunningHub 缺少 workflows 配置")
    for kind in PROCESSING_KINDS:
        workflow = workflows.get(kind)
        if not isinstance(workflow, dict):
            raise ValueError(f"RunningHub 缺少 {kind} 工作流")
        endpoint = workflow.get("endpoint")
        legacy_workflow_id = str(workflow.get("workflow_id") or "").strip()
        if endpoint:
            _published_endpoint_path(endpoint)
        elif not legacy_workflow_id:
            raise ValueError(f"RunningHub {kind} 缺少 endpoint")
        _binding(workflow.get("input"), label=f"{kind}.input")
        if kind == "inpaint":
            _binding(workflow.get("mask"), label="inpaint.mask")
            _binding(workflow.get("prompt"), label="inpaint.prompt")
        parameters = workflow.get("parameters") or {}
        if not isinstance(parameters, dict):
            raise ValueError(f"RunningHub {kind}.parameters 必须是对象")
        for key, value in parameters.items():
            _binding(value, label=f"{kind}.parameters.{key}")


class RunningHubClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://www.runninghub.cn",
        timeout_sec: float = 600.0,
        poll_interval_sec: float = 3.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout_sec = max(10.0, float(timeout_sec))
        self.poll_interval_sec = max(0.1, float(poll_interval_sec))
        self.transport = transport

    def _headers(self, *, json_content: bool = True) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("RunningHub API Key 未配置")
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if json_content:
            headers["Content-Type"] = "application/json"
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
    ) -> dict[str, Any]:
        timeout = httpx.Timeout(connect=30.0, read=90.0, write=90.0, pool=30.0)
        async with httpx.AsyncClient(timeout=timeout, transport=self.transport) as client:
            response = await client.request(
                method,
                f"{self.base_url}{path}",
                headers=self._headers(json_content=files is None),
                json=json_body,
                files=files,
            )
        try:
            payload = response.json()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"RunningHub 返回非 JSON 响应（HTTP {response.status_code}）"
            ) from exc
        if response.status_code >= 400:
            raise RuntimeError(f"RunningHub HTTP {response.status_code}: {payload}")
        if not isinstance(payload, dict):
            raise RuntimeError("RunningHub 返回格式无效")
        code = payload.get("code")
        if code not in {None, 0, 200}:
            message = payload.get("message") or payload.get("msg") or "unknown error"
            raise RuntimeError(f"RunningHub API error {code}: {message}")
        return payload

    async def account_status(self) -> dict[str, Any]:
        payload = await self._request(
            "POST",
            "/uc/openapi/accountStatus",
            json_body={"apikey": self.api_key},
        )
        data = payload.get("data")
        if not isinstance(data, dict):
            raise RuntimeError("RunningHub 账户接口未返回账户信息")
        return data

    async def upload_image(self, image_bytes: bytes, *, filename: str) -> str:
        if image_bytes.startswith(b"\xff\xd8\xff"):
            suffix, mime_type = ".jpg", "image/jpeg"
        elif image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP":
            suffix, mime_type = ".webp", "image/webp"
        else:
            suffix, mime_type = ".png", "image/png"
        upload_name = f"{Path(filename).stem}{suffix}"
        payload = await self._request(
            "POST",
            "/openapi/v2/media/upload/binary",
            files={"file": (upload_name, image_bytes, mime_type)},
        )
        data = payload.get("data") or {}
        file_name = data.get("fileName") or data.get("filename")
        if not file_name:
            raise RuntimeError("RunningHub 上传成功但未返回 fileName")
        return str(file_name)

    async def create_workflow_task(
        self,
        *,
        workflow_id: str,
        node_info_list: list[dict[str, Any]],
        access_password: str | None = None,
        retain_seconds: int | None = None,
    ) -> str:
        body: dict[str, Any] = {
            "apiKey": self.api_key,
            "workflowId": workflow_id,
            "nodeInfoList": node_info_list,
        }
        if access_password:
            body["accessPassword"] = access_password
        if retain_seconds is not None:
            body["retainSeconds"] = max(10, min(180, int(retain_seconds)))
        payload = await self._request("POST", "/task/openapi/create", json_body=body)
        data = payload.get("data") or payload
        task_id = data.get("taskId") or data.get("task_id")
        if not task_id:
            raise RuntimeError("RunningHub 提交成功但未返回 taskId")
        return str(task_id)

    async def create_published_workflow_task(
        self,
        *,
        endpoint: str,
        node_info_list: list[dict[str, Any]],
        options: dict[str, Any] | None = None,
    ) -> str:
        """Submit a catalog-published workflow API.

        Published API pages expose ``/run/workflow/<id>``. The workflow is
        encoded in that endpoint, so neither ``workflowId`` nor ``apiKey`` is
        sent in the JSON body; authentication remains in the bearer header.
        """

        body: dict[str, Any] = {"nodeInfoList": node_info_list}
        allowed_options = {
            "addMetadata": "add_metadata",
            "instanceType": "instance_type",
            "usePersonalQueue": "use_personal_queue",
            "retainSeconds": "retain_seconds",
            "webhookUrl": "webhook_url",
        }
        configured = dict(options or {})
        for api_name, config_name in allowed_options.items():
            if configured.get(config_name) is not None:
                body[api_name] = configured[config_name]
        if body.get("retainSeconds") is not None:
            body["retainSeconds"] = max(10, min(180, int(body["retainSeconds"])))
        payload = await self._request(
            "POST",
            _published_endpoint_path(endpoint),
            json_body=body,
        )
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        task_id = data.get("taskId") or data.get("task_id")
        if not task_id:
            raise RuntimeError("RunningHub 提交成功但未返回 taskId")
        return str(task_id)

    async def query_task(self, task_id: str) -> RunningHubTaskResult:
        payload = await self._request(
            "POST", "/openapi/v2/query", json_body={"taskId": task_id}
        )
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        status = str(data.get("status") or "RUNNING").upper()
        results = data.get("results")
        if results is None and isinstance(payload.get("data"), list):
            results = payload["data"]
            status = "SUCCESS"
        urls = [
            str(item.get("url") or item.get("fileUrl") or "")
            for item in results or []
            if isinstance(item, dict) and (item.get("url") or item.get("fileUrl"))
        ]
        if status in {"FAILED", "FAIL", "ERROR", "CANCELLED", "CANCELED"}:
            message = data.get("errorMessage") or data.get("errorCode") or "任务失败"
            raise RuntimeError(f"RunningHub task failed: {message}")
        return RunningHubTaskResult(task_id=task_id, status=status, urls=urls, raw=payload)

    async def wait_task(self, task_id: str) -> RunningHubTaskResult:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.timeout_sec
        while loop.time() <= deadline:
            result = await self.query_task(task_id)
            if result.status in {"SUCCESS", "SUCCEEDED", "COMPLETED", "DONE"}:
                if not result.urls:
                    raise RuntimeError("RunningHub 任务成功但没有图片结果")
                return result
            await asyncio.sleep(self.poll_interval_sec)
        raise RuntimeError(f"RunningHub task timeout: {task_id}")

    async def cancel_task(self, task_id: str) -> bool:
        payload = await self._request(
            "POST",
            "/task/openapi/cancel",
            json_body={"apiKey": self.api_key, "taskId": task_id},
        )
        return payload.get("code") in {None, 0, 200}

    async def run_processing_workflow(
        self,
        *,
        kind: str,
        config: dict[str, Any],
        source_bytes: bytes,
        mask_bytes: bytes | None,
        prompt: str,
        operation_config: dict[str, Any],
        access_password: str | None = None,
    ) -> RunningHubTaskResult:
        validate_processing_config(config)
        workflow = dict(config["workflows"][kind])
        source_name = await self.upload_image(source_bytes, filename=f"{kind}_source.png")
        node_info: list[dict[str, Any]] = [
            _node_override(workflow["input"], source_name, label=f"{kind}.input")
        ]
        if workflow.get("mask"):
            if mask_bytes is None:
                raise ValueError("RunningHub 局部重绘需要遮罩图")
            mask_name = await self.upload_image(mask_bytes, filename=f"{kind}_mask.png")
            node_info.append(
                _node_override(workflow["mask"], mask_name, label=f"{kind}.mask")
            )
        if workflow.get("prompt"):
            node_info.append(
                _node_override(workflow["prompt"], prompt, label=f"{kind}.prompt")
            )
        for key, binding in (workflow.get("parameters") or {}).items():
            if key in operation_config and operation_config[key] is not None:
                node_info.append(
                    _node_override(binding, operation_config[key], label=f"{kind}.{key}")
                )
        for item in workflow.get("static_node_info") or []:
            if isinstance(item, dict):
                node_info.append(dict(item))
        if workflow.get("endpoint"):
            task_id = await self.create_published_workflow_task(
                endpoint=str(workflow["endpoint"]),
                node_info_list=node_info,
                options=workflow,
            )
        else:
            # Compatibility for configs saved by the first integration and
            # private workflows that still use /task/openapi/create.
            task_id = await self.create_workflow_task(
                workflow_id=str(workflow["workflow_id"]),
                node_info_list=node_info,
                access_password=access_password,
                retain_seconds=(
                    int(workflow.get("retain_seconds"))
                    if workflow.get("retain_seconds") is not None
                    else None
                ),
            )
        return await self.wait_task(task_id)
