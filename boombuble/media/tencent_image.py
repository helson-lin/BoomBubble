"""Tencent Hunyuan image generation client using TC3-HMAC-SHA256."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from boombuble.logging_setup import get_logger
from boombuble.tts.tencent import _tc3_authorization

log = get_logger(__name__)


@dataclass
class TencentImageResult:
    urls: list[str] = field(default_factory=list)
    b64_list: list[str] = field(default_factory=list)
    model: str = "hunyuan-image"
    raw: dict[str, Any] = field(default_factory=dict)


class TencentHunyuanImageClient:
    def __init__(
        self,
        *,
        secret_id: str,
        secret_key: str,
        base_url: str = "https://hunyuan.tencentcloudapi.com",
        region: str = "ap-guangzhou",
        version: str = "2023-09-01",
        timeout_sec: float = 180.0,
        poll_interval_sec: float = 4.0,
        poll_timeout_sec: float = 600.0,
    ) -> None:
        self.secret_id = secret_id
        self.secret_key = secret_key
        self.base_url = base_url.rstrip("/")
        self.host = self.base_url.split("//", 1)[-1].split("/", 1)[0]
        self.region = region
        self.version = version
        self.timeout_sec = timeout_sec
        self.poll_interval_sec = poll_interval_sec
        self.poll_timeout_sec = poll_timeout_sec

    @staticmethod
    def _content_image(image: str | None) -> dict[str, str] | None:
        if not image:
            return None
        if image.startswith("data:") and "," in image:
            return {"Base64": image.split(",", 1)[1]}
        if image.startswith("http://") or image.startswith("https://"):
            return {"URL": image}
        # Accept a raw base64 reference for callers that have already loaded it.
        return {"Base64": image}

    async def _call(
        self,
        action: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        payload = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        headers = _tc3_authorization(
            secret_id=self.secret_id,
            secret_key=self.secret_key,
            service="hunyuan",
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
                f"Tencent Hunyuan non-JSON HTTP {response.status_code}: {response.text[:400]}"
            ) from exc
        if response.status_code >= 400:
            raise RuntimeError(f"Tencent Hunyuan HTTP {response.status_code}: {data}")
        error = (data.get("Response") or {}).get("Error")
        if error:
            raise RuntimeError(
                f"Tencent Hunyuan {error.get('Code')}: {error.get('Message')}"
            )
        return data.get("Response") or data

    async def generate(
        self,
        prompt: str,
        *,
        resolution: str = "720:1280",
        n: int = 1,
        image: str | None = None,
        model: str | None = None,
    ) -> TencentImageResult:
        if not self.secret_id or not self.secret_key:
            raise RuntimeError("Tencent Hunyuan image credentials missing")
        body: dict[str, Any] = {
            "Prompt": prompt,
            "Resolution": resolution.replace("x", ":"),
            "Num": max(1, min(4, int(n or 1))),
            "LogoAdd": 0,
            "Revise": 1,
        }
        content_image = self._content_image(image)
        if content_image:
            body["ContentImage"] = content_image
        submitted = await self._call("SubmitHunyuanImageJob", body)
        job_id = submitted.get("JobId") or submitted.get("JobID")
        if not job_id:
            raise RuntimeError(f"Tencent Hunyuan image task missing JobId: {submitted}")

        elapsed = 0.0
        while elapsed <= self.poll_timeout_sec:
            result = await self._call(
                "QueryHunyuanImageJob",
                {"JobId": str(job_id)},
            )
            status = str(result.get("JobStatusCode") or "")
            if status == "5":
                urls = [str(item) for item in result.get("ResultImage") or [] if item]
                if not urls:
                    raise RuntimeError(f"Tencent Hunyuan image has no ResultImage: {result}")
                return TencentImageResult(
                    urls=urls,
                    model=model or "hunyuan-image",
                    raw=result,
                )
            if status == "4":
                raise RuntimeError(
                    f"Tencent Hunyuan image failed: {result.get('JobErrorMsg') or result}"
                )
            await asyncio.sleep(self.poll_interval_sec)
            elapsed += self.poll_interval_sec
        raise RuntimeError(f"Tencent Hunyuan image task timeout: {job_id}")
