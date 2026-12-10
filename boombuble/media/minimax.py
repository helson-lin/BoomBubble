"""MiniMax native image and image-to-video generation clients."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

import httpx


@dataclass
class MiniMaxImageResult:
    urls: list[str] = field(default_factory=list)
    b64_list: list[str] = field(default_factory=list)
    model: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class MiniMaxVideoResult:
    task_id: str
    video_url: str | None = None
    model: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


class MiniMaxClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.minimax.io",
        image_model: str = "image-01",
        video_model: str = "MiniMax-Hailuo-2.3-Fast",
        timeout_sec: float = 600.0,
        poll_interval_sec: float = 5.0,
        poll_timeout_sec: float = 900.0,
    ) -> None:
        self.api_key = api_key
        # Accept either https://api.minimax.io or https://api.minimax.io/v1.
        self.base_url = base_url.rstrip("/")
        if self.base_url.endswith("/v1"):
            self.api_root = self.base_url[:-3]
        else:
            self.api_root = self.base_url
        self.image_model = image_model
        self.video_model = video_model
        self.timeout_sec = timeout_sec
        self.poll_interval_sec = poll_interval_sec
        self.poll_timeout_sec = poll_timeout_sec

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("MiniMax API key missing")
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _timeout(self) -> httpx.Timeout:
        return httpx.Timeout(
            connect=30.0,
            read=float(self.timeout_sec),
            write=60.0,
            pool=30.0,
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self._timeout()) as client:
            response = await client.request(
                method,
                f"{self.api_root}{path}",
                headers=self._headers(),
                json=json_body,
                params=params,
            )
        try:
            data = response.json()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"MiniMax non-JSON HTTP {response.status_code}: {response.text[:400]}"
            ) from exc
        if response.status_code >= 400:
            raise RuntimeError(f"MiniMax HTTP {response.status_code}: {data}")
        if not isinstance(data, dict):
            raise RuntimeError(f"MiniMax unexpected response: {type(data)}")
        base_resp = data.get("base_resp")
        if isinstance(base_resp, dict) and int(base_resp.get("status_code") or 0) != 0:
            raise RuntimeError(
                f"MiniMax API error {base_resp.get('status_code')}: {base_resp.get('status_msg')}"
            )
        return data

    async def generate_image(
        self,
        prompt: str,
        *,
        aspect_ratio: str = "9:16",
        n: int = 1,
        model: str | None = None,
        image: str | None = None,
    ) -> MiniMaxImageResult:
        if not prompt.strip():
            raise ValueError("empty image prompt")
        body: dict[str, Any] = {
            "model": model or self.image_model,
            "prompt": prompt,
            "aspect_ratio": aspect_ratio.replace("：", ":"),
            "response_format": "url",
            "n": max(1, min(9, int(n or 1))),
            "prompt_optimizer": False,
        }
        # image-01 currently has a text-to-image contract. Keep a reference
        # field only for compatible gateways/models that explicitly accept it.
        if image:
            body["image_url"] = image
        data = await self._request("POST", "/v1/image_generation", json_body=body)
        payload = data.get("data") or {}
        urls = [str(item) for item in payload.get("image_urls") or [] if item]
        b64s = [str(item) for item in payload.get("image_base64") or [] if item]
        if not urls and not b64s:
            raise RuntimeError(f"MiniMax image generation returned no images: {data}")
        return MiniMaxImageResult(
            urls=urls,
            b64_list=b64s,
            model=str(data.get("model") or model or self.image_model),
            raw=data,
        )

    async def generate(
        self,
        prompt: str,
        *,
        size: str = "1440x2560",
        n: int = 1,
        watermark: bool = False,
        response_format: str = "url",
        image: str | list[str] | None = None,
        seed: int | None = None,
        model: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> MiniMaxImageResult:
        """Expose the same shape as the Ark image adapter for canvas runners."""

        ratio = "9:16"
        try:
            width, height = (int(item) for item in size.lower().split("x", 1))
            if width and height:
                ratio = min(
                    {
                        "1:1": abs(width / height - 1),
                        "16:9": abs(width / height - 16 / 9),
                        "9:16": abs(width / height - 9 / 16),
                        "4:3": abs(width / height - 4 / 3),
                        "3:4": abs(width / height - 3 / 4),
                    },
                    key=lambda key: abs(
                        width / height
                        - float(key.split(":")[0]) / float(key.split(":")[1])
                    ),
                )
        except (TypeError, ValueError, ZeroDivisionError):
            pass
        reference = image[0] if isinstance(image, list) and image else image
        return await self.generate_image(
            prompt,
            aspect_ratio=ratio,
            n=n,
            model=model,
            image=reference,
        )

    async def generate_i2v(
        self,
        *,
        image_url: str | None = None,
        image_urls: list[str] | None = None,
        prompt: str,
        duration: int = 6,
        ratio: str = "9:16",
        resolution: str | None = None,
        generate_audio: bool | None = None,
        model: str | None = None,
        mode: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> MiniMaxVideoResult:
        image_url = image_url or next((item for item in (image_urls or []) if item), None)
        if not image_url:
            raise ValueError("MiniMax image-to-video requires a reference image")
        use_model = model or self.video_model
        selected_resolution = resolution or "768P"
        from boombuble.media.model_catalog import validate_video_parameters

        constraint = validate_video_parameters(
            model_id=use_model,
            provider="minimax",
            duration=int(duration or 6),
            resolution=selected_resolution,
        )
        if constraint:
            raise ValueError(f"video_model_constraint: {constraint['message']}")
        if use_model == "MiniMax-H3":
            content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": image_url},
                    "role": "first_frame",
                }
            )
            data = await self._request(
                "POST",
                "/v2/video_generation",
                json_body={
                    "model": use_model,
                    "content": content,
                    "duration": int(duration or 5),
                    "resolution": selected_resolution,
                    "ratio": "adaptive",
                },
            )
            task_id = data.get("task_id")
            if not task_id:
                raise RuntimeError(f"MiniMax video task missing task_id: {data}")
            return await self.wait_video_v2(str(task_id), model=use_model)
        data = await self._request(
            "POST",
            "/v1/video_generation",
            json_body={
                "model": use_model,
                "first_frame_image": image_url,
                "prompt": prompt,
                "duration": int(duration or 6),
                "resolution": selected_resolution,
                "prompt_optimizer": False,
            },
        )
        task_id = data.get("task_id") or (data.get("data") or {}).get("task_id")
        if not task_id:
            raise RuntimeError(f"MiniMax video task missing task_id: {data}")
        return await self.wait_video(str(task_id), model=use_model)

    async def wait_video_v2(
        self,
        task_id: str,
        *,
        model: str | None = None,
    ) -> MiniMaxVideoResult:
        elapsed = 0.0
        while elapsed <= self.poll_timeout_sec:
            data = await self._request("GET", f"/v2/query/video_generation/{task_id}")
            task = data.get("task") or {}
            status = str(task.get("status") or "").lower()
            if status == "succeeded":
                url = (task.get("content") or {}).get("url")
                if not url:
                    raise RuntimeError(f"MiniMax video succeeded without content URL: {data}")
                return MiniMaxVideoResult(
                    task_id=task_id,
                    video_url=str(url),
                    model=str(task.get("model") or model or self.video_model),
                    raw=data,
                )
            if status in {"failed", "cancelled"}:
                raise RuntimeError(f"MiniMax video task failed: {data}")
            await asyncio.sleep(self.poll_interval_sec)
            elapsed += self.poll_interval_sec
        raise RuntimeError(f"MiniMax video task timeout: {task_id}")

    async def wait_video(
        self,
        task_id: str,
        *,
        model: str | None = None,
    ) -> MiniMaxVideoResult:
        elapsed = 0.0
        while elapsed <= self.poll_timeout_sec:
            data = await self._request(
                "GET", "/v1/query/video_generation", params={"task_id": task_id}
            )
            status = str(data.get("status") or "").lower()
            if status == "success":
                file_id = data.get("file_id")
                if not file_id:
                    raise RuntimeError(f"MiniMax video succeeded without file_id: {data}")
                file_data = await self._request(
                    "GET", "/v1/files/retrieve", params={"file_id": file_id}
                )
                file_obj = file_data.get("file") or {}
                url = file_obj.get("download_url")
                if not url:
                    raise RuntimeError(f"MiniMax file has no download_url: {file_data}")
                return MiniMaxVideoResult(
                    task_id=task_id,
                    video_url=str(url),
                    model=str(model or self.video_model),
                    raw={"task": data, "file": file_data},
                )
            if status in {"fail", "failed", "error"}:
                raise RuntimeError(f"MiniMax video task failed: {data}")
            await asyncio.sleep(self.poll_interval_sec)
            elapsed += self.poll_interval_sec
        raise RuntimeError(f"MiniMax video task timeout: {task_id}")
