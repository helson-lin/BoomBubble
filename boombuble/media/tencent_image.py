"""Tencent Hunyuan image clients for TokenHub Bearer and legacy TC3 APIs."""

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


class TencentTokenHubImageClient:
    """Tencent TokenHub adapter for HY-Image-Lite and HY-Image-V3.0."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://tokenhub.tencentmaas.com/v1",
        model: str = "hy-image-lite",
        version: str = "2023-09-01",
        timeout_sec: float = 180.0,
        poll_interval_sec: float = 4.0,
        poll_timeout_sec: float = 600.0,
    ) -> None:
        self.api_key = api_key
        root = base_url.rstrip("/")
        for suffix in ("/api/image/lite", "/api/image/submit", "/api/image/query"):
            if root.endswith(suffix):
                root = root[: -len(suffix)]
        self.api_root = root if root.endswith("/v1") else f"{root}/v1"
        self.model = model
        self.version = str(version or "2023-09-01").strip() or "2023-09-01"
        self.timeout_sec = timeout_sec
        self.poll_interval_sec = poll_interval_sec
        self.poll_timeout_sec = poll_timeout_sec

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("Tencent TokenHub image API key missing")
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "X-TC-Version": self.version,
        }

    async def _request(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=20.0,
                read=float(self.timeout_sec),
                write=30.0,
                pool=20.0,
            )
        ) as client:
            response = await client.post(
                f"{self.api_root}{path}",
                headers=self._headers(),
                json=body,
            )
        try:
            data = response.json()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"Tencent TokenHub image non-JSON HTTP {response.status_code}: "
                f"{response.text[:400]}"
            ) from exc
        if response.status_code >= 400:
            raise RuntimeError(f"Tencent TokenHub image HTTP {response.status_code}: {data}")
        if not isinstance(data, dict):
            raise RuntimeError(f"Tencent TokenHub image unexpected response: {type(data)}")
        response = data.get("Response")
        if isinstance(response, dict) and isinstance(response.get("Error"), dict):
            error = response["Error"]
            raise RuntimeError(
                "Tencent TokenHub image API "
                f"{error.get('Code')}: {error.get('Message')}"
            )
        return data

    @staticmethod
    def _image_urls(data: dict[str, Any]) -> list[str]:
        payload = data.get("data")
        if isinstance(payload, list):
            return [
                str(item.get("url"))
                for item in payload
                if isinstance(item, dict) and item.get("url")
            ]
        return []

    async def _generate_v3(
        self,
        *,
        prompt: str,
        resolution: str,
        images: list[str],
        model: str,
    ) -> tuple[list[str], dict[str, Any]]:
        body: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "resolution": resolution,
            "logo_add": 0,
            "revise": 1,
        }
        if images:
            body["images"] = images[:3]
        submitted = await self._request("/api/image/submit", body)
        job_id = str(submitted.get("id") or "")
        if not job_id:
            raise RuntimeError(f"Tencent TokenHub image task missing id: {submitted}")

        elapsed = 0.0
        while elapsed <= self.poll_timeout_sec:
            result = await self._request(
                "/api/image/query",
                {"model": model, "id": job_id},
            )
            status = str(result.get("status") or "").lower()
            if status == "completed":
                urls = self._image_urls(result)
                if not urls:
                    raise RuntimeError(f"Tencent TokenHub image task has no output: {result}")
                return urls, result
            if status in {"failed", "cancelled", "canceled"}:
                raise RuntimeError(
                    f"Tencent TokenHub image task failed: {result.get('message') or result}"
                )
            await asyncio.sleep(self.poll_interval_sec)
            elapsed += self.poll_interval_sec
        raise RuntimeError(f"Tencent TokenHub image task timeout: {job_id}")

    async def generate(
        self,
        prompt: str,
        *,
        resolution: str = "720:1280",
        n: int = 1,
        image: str | list[str] | None = None,
        model: str | None = None,
    ) -> TencentImageResult:
        use_model = (model or self.model).strip().lower()
        references = (
            [item for item in image if item]
            if isinstance(image, list)
            else [image]
            if image
            else []
        )
        urls: list[str] = []
        last_raw: dict[str, Any] = {}
        for _ in range(max(1, min(4, int(n or 1)))):
            if use_model == "hy-image-lite":
                result = await self._request(
                    "/api/image/lite",
                    {
                        "model": use_model,
                        "prompt": prompt,
                        "resolution": resolution,
                        "logo_add": 0,
                        "rsp_img_type": "url",
                    },
                )
                generated = self._image_urls(result)
                if not generated:
                    raise RuntimeError(f"Tencent TokenHub image returned no output: {result}")
                urls.extend(generated)
                last_raw = result
            elif use_model == "hy-image-v3.0":
                generated, last_raw = await self._generate_v3(
                    prompt=prompt,
                    resolution=resolution,
                    images=references,
                    model=use_model,
                )
                urls.extend(generated)
            else:
                raise RuntimeError(f"unsupported Tencent image model: {use_model}")
        return TencentImageResult(urls=urls, model=use_model, raw=last_raw)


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
            return {"ImageBase64": image.split(",", 1)[1]}
        if image.startswith("http://") or image.startswith("https://"):
            return {"ImageUrl": image}
        # Accept a raw base64 reference for callers that have already loaded it.
        return {"ImageBase64": image}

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


class TencentAiartImageClient:
    """Tencent Cloud AIArt adapter for HY-Image-Lite and HY-Image-V3.0."""

    def __init__(
        self,
        *,
        secret_id: str,
        secret_key: str,
        base_url: str = "https://aiart.tencentcloudapi.com",
        model: str = "hy-image-lite",
        region: str = "ap-guangzhou",
        version: str = "2022-12-29",
        timeout_sec: float = 180.0,
        poll_interval_sec: float = 4.0,
        poll_timeout_sec: float = 600.0,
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
            raise RuntimeError("Tencent AIArt image credentials missing")
        payload = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        headers = _tc3_authorization(
            secret_id=self.secret_id,
            secret_key=self.secret_key,
            service="aiart",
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
                f"Tencent AIArt non-JSON HTTP {response.status_code}: {response.text[:400]}"
            ) from exc
        if response.status_code >= 400:
            raise RuntimeError(f"Tencent AIArt HTTP {response.status_code}: {data}")
        result = data.get("Response") if isinstance(data, dict) else None
        if not isinstance(result, dict):
            raise RuntimeError(f"Tencent AIArt unexpected response: {data}")
        error = result.get("Error")
        if isinstance(error, dict):
            raise RuntimeError(
                f"Tencent AIArt {error.get('Code')}: {error.get('Message')}"
            )
        return result

    @staticmethod
    def _reference_value(image: str) -> str:
        if image.startswith("data:") and "," in image:
            return image.split(",", 1)[1]
        return image

    async def _generate_v3(
        self,
        *,
        prompt: str,
        resolution: str,
        images: list[str],
    ) -> tuple[list[str], dict[str, Any]]:
        body: dict[str, Any] = {
            "Prompt": prompt,
            "Resolution": resolution,
            "LogoAdd": 0,
            "Revise": 1,
        }
        if images:
            body["Images"] = [self._reference_value(item) for item in images[:3]]
        submitted = await self._call("SubmitTextToImageJob", body)
        job_id = str(submitted.get("JobId") or "")
        if not job_id:
            raise RuntimeError(f"Tencent AIArt image task missing JobId: {submitted}")

        elapsed = 0.0
        while elapsed <= self.poll_timeout_sec:
            result = await self._call("QueryTextToImageJob", {"JobId": job_id})
            status = str(result.get("JobStatusCode") or "")
            if status == "5":
                urls = [str(item) for item in result.get("ResultImage") or [] if item]
                if not urls:
                    raise RuntimeError(f"Tencent AIArt image task has no output: {result}")
                return urls, result
            if status == "4":
                raise RuntimeError(
                    f"Tencent AIArt image task failed: {result.get('JobErrorMsg') or result}"
                )
            await asyncio.sleep(self.poll_interval_sec)
            elapsed += self.poll_interval_sec
        raise RuntimeError(f"Tencent AIArt image task timeout: {job_id}")

    async def generate(
        self,
        prompt: str,
        *,
        resolution: str = "720:1280",
        n: int = 1,
        image: str | list[str] | None = None,
        model: str | None = None,
    ) -> TencentImageResult:
        use_model = (model or self.model).strip().lower()
        references = (
            [item for item in image if item]
            if isinstance(image, list)
            else [image]
            if image
            else []
        )
        urls: list[str] = []
        last_raw: dict[str, Any] = {}
        for _ in range(max(1, min(4, int(n or 1)))):
            if use_model == "hy-image-lite":
                result = await self._call(
                    "TextToImageLite",
                    {
                        "Prompt": prompt,
                        "Resolution": resolution,
                        "LogoAdd": 0,
                        "RspImgType": "url",
                    },
                )
                output = str(result.get("ResultImage") or "")
                if not output:
                    raise RuntimeError(f"Tencent AIArt image returned no output: {result}")
                urls.append(output)
                last_raw = result
            elif use_model == "hy-image-v3.0":
                generated, last_raw = await self._generate_v3(
                    prompt=prompt,
                    resolution=resolution,
                    images=references,
                )
                urls.extend(generated)
            else:
                raise RuntimeError(f"unsupported Tencent AIArt image model: {use_model}")
        return TencentImageResult(urls=urls, model=use_model, raw=last_raw)
