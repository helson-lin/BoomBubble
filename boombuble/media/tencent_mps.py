"""Tencent Cloud MPS aggregated image-to-video client."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from boombuble.tts.tencent import _tc3_authorization


@dataclass
class TencentMpsVideoResult:
    task_id: str
    video_url: str | None = None
    model: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


_MODEL_PARAMS: dict[str, tuple[str, str]] = {
    "kling-video-v3": ("Kling", "3.0"),
    "minimax-video-v2.3": ("Hailuo", "2.3"),
    "vidu-video-q3": ("Vidu", "Q3"),
}


class TencentMpsVideoClient:
    def __init__(
        self,
        *,
        secret_id: str,
        secret_key: str,
        base_url: str = "https://mps.tencentcloudapi.com",
        model: str = "kling-video-v3",
        region: str = "ap-guangzhou",
        version: str = "2019-06-12",
        timeout_sec: float = 180.0,
        poll_interval_sec: float = 5.0,
        poll_timeout_sec: float = 900.0,
    ) -> None:
        self.secret_id = secret_id
        self.secret_key = secret_key
        self.base_url = base_url.rstrip("/")
        self.host = self.base_url.split("//", 1)[-1].split("/", 1)[0]
        self.model = model
        self.region = region
        self.version = version
        self.timeout_sec = timeout_sec
        self.poll_interval_sec = poll_interval_sec
        self.poll_timeout_sec = poll_timeout_sec

    async def _call(self, action: str, body: dict[str, Any]) -> dict[str, Any]:
        if not self.secret_id or not self.secret_key:
            raise RuntimeError("Tencent MPS video credentials missing")
        payload = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        headers = _tc3_authorization(
            secret_id=self.secret_id,
            secret_key=self.secret_key,
            service="mps",
            host=self.host,
            action=action,
            version=self.version,
            region=self.region,
            payload=payload,
            timestamp=int(time.time()),
        )
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=20.0,
                read=float(self.timeout_sec),
                write=30.0,
                pool=20.0,
            )
        ) as client:
            response = await client.post(
                self.base_url,
                headers=headers,
                content=payload.encode("utf-8"),
            )
        try:
            data = response.json()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"Tencent MPS non-JSON HTTP {response.status_code}: {response.text[:400]}"
            ) from exc
        if response.status_code >= 400:
            raise RuntimeError(f"Tencent MPS HTTP {response.status_code}: {data}")
        result = data.get("Response") if isinstance(data, dict) else None
        if not isinstance(result, dict):
            raise RuntimeError(f"Tencent MPS unexpected response: {data}")
        error = result.get("Error")
        if isinstance(error, dict):
            raise RuntimeError(f"Tencent MPS {error.get('Code')}: {error.get('Message')}")
        return result

    @staticmethod
    def _public_reference(url: str) -> str:
        if url.startswith(("http://", "https://")):
            return url
        raise RuntimeError(
            "腾讯云 MPS 视频需要可公网访问的参考图 URL；请为对象存储配置公开 CDN 域名后重试"
        )

    async def generate_i2v(
        self,
        *,
        image_url: str | None = None,
        image_urls: list[str] | None = None,
        prompt: str,
        duration: int = 5,
        ratio: str = "9:16",
        resolution: str | None = "720P",
        generate_audio: bool | None = None,
        model: str | None = None,
        mode: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> TencentMpsVideoResult:
        use_model = (model or self.model).strip().lower()
        try:
            model_name, model_version = _MODEL_PARAMS[use_model]
        except KeyError as exc:
            raise RuntimeError(f"unsupported Tencent video model: {use_model}") from exc

        references = [item for item in (image_urls or []) if item]
        if image_url and image_url not in references:
            references.insert(0, image_url)
        if not references:
            raise ValueError("Tencent MPS image-to-video requires a reference image")
        references = [self._public_reference(item) for item in references]

        from boombuble.media.model_catalog import (
            get_video_model_spec,
            validate_video_parameters,
        )

        selected_duration = int(duration or 5)
        selected_resolution = (resolution or "720P").upper()
        constraint = validate_video_parameters(
            model_id=use_model,
            provider="tencent",
            duration=selected_duration,
            resolution=selected_resolution,
            aspect_ratio=ratio,
        )
        if constraint:
            raise ValueError(f"video_model_constraint: {constraint['message']}")
        model_spec = get_video_model_spec(use_model, "tencent") or {}

        body: dict[str, Any] = {
            "ModelName": model_name,
            "ModelVersion": model_version,
            "Prompt": prompt,
            "ImageUrl": references[0],
            "Duration": selected_duration,
            "ExtraParameters": {
                "EnableAudio": bool(generate_audio),
                "Resolution": selected_resolution,
            },
        }
        if model_spec.get("aspect_ratios"):
            body["ExtraParameters"]["AspectRatio"] = ratio.replace("：", ":")
        if use_model == "vidu-video-q3" and mode == "reference":
            body.pop("ImageUrl", None)
            body["ImageInfos"] = [
                {
                    "ImageUrl": item,
                    "ReferenceType": f"subject_{index + 1}",
                }
                for index, item in enumerate(references[:7])
            ]
        elif len(references) > 1 and mode in {"last_frame", "reference"}:
            body["LastImageUrl"] = references[1]
        if extra:
            body.update(extra)

        submitted = await self._call("CreateAigcVideoTask", body)
        task_id = str(submitted.get("TaskId") or "")
        if not task_id:
            raise RuntimeError(f"Tencent MPS video task missing TaskId: {submitted}")

        elapsed = 0.0
        while elapsed <= self.poll_timeout_sec:
            result = await self._call(
                "DescribeAigcVideoTask",
                {"TaskId": task_id},
            )
            status = str(result.get("Status") or "").upper()
            if status == "DONE":
                urls = [str(item) for item in result.get("VideoUrls") or [] if item]
                if not urls and result.get("VideoUrl"):
                    urls = [str(result["VideoUrl"])]
                if not urls:
                    raise RuntimeError(f"Tencent MPS video task has no output: {result}")
                return TencentMpsVideoResult(
                    task_id=task_id,
                    video_url=urls[0],
                    model=use_model,
                    raw=result,
                )
            if status == "FAIL":
                raise RuntimeError(
                    f"Tencent MPS video task failed: {result.get('Message') or result}"
                )
            await asyncio.sleep(self.poll_interval_sec)
            elapsed += self.poll_interval_sec
        raise RuntimeError(f"Tencent MPS video task timeout: {task_id}")
