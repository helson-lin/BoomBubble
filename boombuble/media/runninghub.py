"""RunningHub workflow client for canvas image-processing nodes."""

from __future__ import annotations

import asyncio
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageOps

RUNNINGHUB_PROCESSING_KINDS = ("outpaint", "upscale", "inpaint")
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


def _workflow_id_from_endpoint(value: Any) -> str:
    return _published_endpoint_path(value).rsplit("/", 1)[-1]


def _node_sort_key(node_id: str) -> tuple[int, int | str]:
    return (0, int(node_id)) if node_id.isdigit() else (1, node_id)


def discover_processing_bindings(
    workflow_json: dict[str, Any], *, kind: str
) -> dict[str, Any]:
    """Infer editable inputs from a ComfyUI API-format workflow."""

    media: list[tuple[str, str, bool]] = []
    prompts: list[tuple[str, str, bool]] = []
    scalar_fields: list[tuple[str, str]] = []
    linked_inputs: list[tuple[str, int, str, str, str]] = []
    for raw_node_id, raw_node in sorted(
        workflow_json.items(), key=lambda item: _node_sort_key(str(item[0]))
    ):
        if not isinstance(raw_node, dict):
            continue
        node_id = str(raw_node_id)
        inputs = raw_node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        meta = raw_node.get("_meta") if isinstance(raw_node.get("_meta"), dict) else {}
        descriptor = " ".join(
            (
                str(raw_node.get("class_type") or ""),
                str(meta.get("title") or ""),
            )
        ).lower()
        for raw_field_name, value in inputs.items():
            if isinstance(value, list):
                if value:
                    try:
                        output_index = int(value[1]) if len(value) > 1 else 0
                    except (TypeError, ValueError):
                        output_index = 0
                    linked_inputs.append(
                        (
                            str(value[0]),
                            output_index,
                            node_id,
                            str(raw_field_name),
                            descriptor,
                        )
                    )
                continue
            if isinstance(value, dict):
                continue
            field_name = str(raw_field_name)
            normalized = field_name.lower()
            scalar_fields.append((node_id, field_name))
            if normalized in {
                "image",
                "images",
                "image_path",
                "image_url",
                "mask",
                "mask_image",
            }:
                media.append(
                    (
                        node_id,
                        field_name,
                        "mask" in normalized or "mask" in descriptor,
                    )
                )
            if normalized in {
                "text",
                "prompt",
                "positive_prompt",
                "instruction",
            } or (
                normalized == "value"
                and any(marker in descriptor for marker in ("string", "text", "prompt"))
            ):
                prompts.append(
                    (
                        node_id,
                        field_name,
                        "negative" in descriptor or "negative" in normalized,
                    )
                )

    source_candidates = [item for item in media if not item[2]]
    mask_candidates = [item for item in media if item[2]]
    if kind == "inpaint" and not mask_candidates and len(source_candidates) >= 2:
        mask_candidates = [source_candidates[1]]
        source_candidates = [source_candidates[0], *source_candidates[2:]]
    if not source_candidates:
        raise ValueError(f"RunningHub 无法自动识别 {kind} 的输入图片节点")

    bindings: dict[str, Any] = {
        "input": f"{source_candidates[0][0]}.{source_candidates[0][1]}"
    }
    if kind == "inpaint":
        source_id = source_candidates[0][0]
        uses_source_alpha_as_mask = any(
            linked_source_id == source_id
            and output_index == 1
            and ("mask" in target_field.lower() or "mask" in target_descriptor)
            for (
                linked_source_id,
                output_index,
                _target_id,
                target_field,
                target_descriptor,
            ) in linked_inputs
        )
        if mask_candidates:
            bindings["mask"] = f"{mask_candidates[0][0]}.{mask_candidates[0][1]}"
        elif uses_source_alpha_as_mask:
            bindings["mask_mode"] = "source_alpha"
        else:
            raise ValueError("RunningHub 无法自动识别局部重绘的遮罩节点")
    positive_prompts = [item for item in prompts if not item[2]]
    if positive_prompts:
        bindings["prompt"] = f"{positive_prompts[0][0]}.{positive_prompts[0][1]}"

    parameter_names = {
        "remove_background": {"background_threshold": ("background_threshold", "threshold")},
        "outpaint": {
            "expand_pixels": ("expand_pixels", "pixels", "padding"),
            "fill_mode": ("fill_mode",),
        },
        "upscale": {"scale_factor": ("scale_factor", "scale_by", "upscale_by")},
        "inpaint": {"repair_radius": ("repair_radius", "radius", "grow_mask_by")},
    }.get(kind, {})
    parameters: dict[str, str] = {}
    for semantic_name, candidates in parameter_names.items():
        match = next(
            (
                (node_id, field_name)
                for node_id, field_name in scalar_fields
                if field_name.lower() in candidates
            ),
            None,
        )
        if match:
            parameters[semantic_name] = f"{match[0]}.{match[1]}"
    if parameters:
        bindings["parameters"] = parameters
    return bindings


def embed_mask_as_source_alpha(source_bytes: bytes, mask_bytes: bytes) -> bytes:
    """Encode a white-is-edit mask for ComfyUI LoadImage's mask output."""

    with Image.open(io.BytesIO(source_bytes)) as source_image:
        source = source_image.convert("RGBA")
    with Image.open(io.BytesIO(mask_bytes)) as mask_image:
        mask = mask_image.convert("L")
    if mask.size != source.size:
        mask = mask.resize(source.size, Image.Resampling.LANCZOS)
    # ComfyUI LoadImage exposes mask as 1 - alpha, so white edit regions
    # need transparent alpha and black protected regions need opaque alpha.
    source.putalpha(ImageOps.invert(mask))
    output = io.BytesIO()
    source.save(output, format="PNG")
    return output.getvalue()


def validate_processing_config(config: dict[str, Any]) -> None:
    workflows = config.get("workflows")
    if not isinstance(workflows, dict):
        raise ValueError("RunningHub 缺少 workflows 配置")
    configured_count = 0
    for kind in RUNNINGHUB_PROCESSING_KINDS:
        workflow = workflows.get(kind)
        if workflow is None:
            continue
        if not isinstance(workflow, dict):
            raise ValueError(f"RunningHub {kind} 配置必须是对象")
        endpoint = workflow.get("endpoint")
        legacy_workflow_id = str(workflow.get("workflow_id") or "").strip()
        if not endpoint and not legacy_workflow_id:
            continue
        configured_count += 1
        if endpoint:
            _published_endpoint_path(endpoint)
        parameters = workflow.get("parameters") or {}
        if not isinstance(parameters, dict):
            raise ValueError(f"RunningHub {kind}.parameters 必须是对象")
        for key, value in parameters.items():
            _binding(value, label=f"{kind}.parameters.{key}")
    if configured_count == 0:
        raise ValueError("RunningHub 至少需要配置一个素材处理 Endpoint")


def has_processing_workflow(config: dict[str, Any], kind: str) -> bool:
    if kind not in RUNNINGHUB_PROCESSING_KINDS:
        return False
    workflows = config.get("workflows")
    workflow = workflows.get(kind) if isinstance(workflows, dict) else None
    return bool(
        isinstance(workflow, dict)
        and (workflow.get("endpoint") or workflow.get("workflow_id"))
    )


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

    async def get_workflow_json(self, endpoint: str) -> dict[str, Any]:
        workflow_id = _workflow_id_from_endpoint(endpoint)
        payload = await self._request(
            "POST",
            "/api/openapi/getJsonApiFormat",
            json_body={"apiKey": self.api_key, "workflowId": workflow_id},
        )
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        prompt = data.get("prompt")
        if isinstance(prompt, str):
            try:
                prompt = json.loads(prompt)
            except json.JSONDecodeError as exc:
                raise RuntimeError("RunningHub 工作流 JSON 无法解析") from exc
        if not isinstance(prompt, dict):
            raise RuntimeError("RunningHub 未返回可识别的工作流 JSON")
        return prompt

    async def resolve_processing_workflow(
        self, *, kind: str, workflow: dict[str, Any]
    ) -> dict[str, Any]:
        resolved = dict(workflow)
        has_required_bindings = bool(resolved.get("input")) and (
            kind != "inpaint"
            or bool(resolved.get("mask"))
            or resolved.get("mask_mode") == "source_alpha"
        )
        if has_required_bindings:
            return resolved
        endpoint = resolved.get("endpoint")
        if not endpoint:
            raise ValueError(f"RunningHub {kind} 的旧配置缺少节点映射")
        discovered = discover_processing_bindings(
            await self.get_workflow_json(str(endpoint)), kind=kind
        )
        resolved = {**discovered, **resolved}
        resolved["parameters"] = {
            **dict(discovered.get("parameters") or {}),
            **dict(resolved.get("parameters") or {}),
        }
        return resolved

    async def validate_processing_workflows(self, config: dict[str, Any]) -> None:
        validate_processing_config(config)
        for kind in RUNNINGHUB_PROCESSING_KINDS:
            if not has_processing_workflow(config, kind):
                continue
            await self.resolve_processing_workflow(
                kind=kind,
                workflow=dict(config["workflows"][kind]),
            )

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
        workflow = await self.resolve_processing_workflow(
            kind=kind,
            workflow=dict(config["workflows"][kind]),
        )
        source_upload = source_bytes
        if workflow.get("mask_mode") == "source_alpha":
            if mask_bytes is None:
                raise ValueError("RunningHub 局部重绘需要遮罩图")
            source_upload = embed_mask_as_source_alpha(source_bytes, mask_bytes)
        source_name = await self.upload_image(
            source_upload, filename=f"{kind}_source.png"
        )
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
