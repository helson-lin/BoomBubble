"""Volcengine Ark Seedance video generation (async tasks).

Create: POST {base}/contents/generations/tasks
Query:  GET  {base}/contents/generations/tasks/{id}
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

import httpx

from boombuble.logging_setup import get_logger

log = get_logger(__name__)


@dataclass
class VideoTaskResult:
    task_id: str
    status: str
    video_url: str | None = None
    model: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


class VolcArkVideoClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://ark.cn-beijing.volces.com/api/v3",
        model: str = "doubao-seedance-2-0-mini-260615",
        timeout_sec: float = 180.0,
        poll_interval_sec: float = 5.0,
        poll_timeout_sec: float = 900.0,
        max_retries: int = 3,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_sec = timeout_sec
        self.poll_interval_sec = poll_interval_sec
        self.poll_timeout_sec = poll_timeout_sec
        self.max_retries = max_retries

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _timeout(self) -> httpx.Timeout:
        # Seedance create/query can be slow under load; separate connect vs read.
        return httpx.Timeout(
            connect=30.0,
            read=float(self.timeout_sec),
            write=60.0,
            pool=30.0,
        )

    async def _request_json(
        self,
        method: str,
        url: str,
        *,
        json_body: dict[str, Any] | None = None,
        label: str = "video",
    ) -> dict[str, Any]:
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self._timeout()) as client:
                    if method.upper() == "POST":
                        resp = await client.post(url, headers=self._headers(), json=json_body)
                    else:
                        resp = await client.get(url, headers=self._headers())
                try:
                    data = resp.json()
                except Exception as exc:  # noqa: BLE001
                    raise RuntimeError(
                        f"{label} non-JSON HTTP {resp.status_code}: {resp.text[:400]}"
                    ) from exc
                if resp.status_code >= 400:
                    raise RuntimeError(f"{label} HTTP {resp.status_code}: {data}")
                if not isinstance(data, dict):
                    raise RuntimeError(f"{label} unexpected body type: {type(data)}")
                return data
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_exc = exc
                log.warning(
                    "volc_video_http_retry",
                    label=label,
                    attempt=attempt,
                    error=f"{type(exc).__name__}: {exc!r}",
                    url=url[-80:],
                )
                if attempt >= self.max_retries:
                    raise RuntimeError(
                        f"{label} network failed after {self.max_retries} tries: "
                        f"{type(exc).__name__}: {exc!r}"
                    ) from exc
                await asyncio.sleep(1.5 * attempt)
        raise RuntimeError(f"{label} failed: {last_exc!r}")

    async def create_i2v_task(
        self,
        *,
        prompt: str,
        image_url: str | None = None,
        image_urls: list[str] | None = None,
        duration: int = 5,
        ratio: str = "9:16",
        resolution: str | None = "720p",
        watermark: bool = False,
        camera_fixed: bool | None = None,
        generate_audio: bool | None = None,
        model: str | None = None,
        mode: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> str:
        """Create image-to-video task; returns task id.

        generate_audio: Seedance 2.0 native A/V (人声/音效/BGM). When None, omit
        field and let the API default apply.
        """
        if not self.api_key:
            raise RuntimeError("Volc Ark video API key missing")
        urls = [url for url in (image_urls or []) if url]
        if image_url and image_url not in urls:
            urls.insert(0, image_url)
        if not urls:
            raise ValueError("image_url required for i2v")

        use_model = (model or self.model or "").strip() or self.model
        from boombuble.media.model_catalog import validate_video_parameters

        constraint = validate_video_parameters(
            model_id=use_model,
            provider="volcengine",
            duration=int(duration or 5),
            resolution=resolution,
            aspect_ratio=ratio,
        )
        if constraint:
            raise ValueError(f"video_model_constraint: {constraint['message']}")
        text = prompt.strip()
        if "--ratio" not in text and ratio:
            text = f"{text} --ratio {ratio}".strip()
        if "--dur" not in text and duration:
            text = f"{text} --dur {duration}".strip()

        content: list[dict[str, Any]] = [
            {"type": "text", "text": text},
        ]
        # Seedance 2.0 requires a role on every image content: first_frame /
        # last_frame anchor one image; everything else (including the
        # multi-image "reference" mode) is a free reference image.
        is_v2 = "2-0" in use_model
        if is_v2:
            for i, url in enumerate(urls):
                item: dict[str, Any] = {
                    "type": "image_url",
                    "image_url": {"url": url},
                }
                if mode == "first_frame":
                    item["role"] = (
                        "first_frame" if i == 0 else "reference_image"
                    )
                elif mode == "last_frame":
                    item["role"] = (
                        "last_frame" if i == len(urls) - 1 else "reference_image"
                    )
                else:
                    # "reference" (or no mode): all images are free reference
                    # images (role enum: first_frame / last_frame / reference_image)
                    item["role"] = "reference_image"
                content.append(item)
        else:
            # Seedance 1.x: plain image contents; mode is a top-level field
            content.extend(
                {"type": "image_url", "image_url": {"url": url}}
                for url in urls
            )
        body: dict[str, Any] = {
            "model": use_model,
            "content": content,
        }
        if not is_v2 and mode:
            body["mode"] = mode
        if resolution:
            body["resolution"] = resolution
        if duration:
            body["duration"] = duration
        if ratio:
            body["ratio"] = ratio
        body["watermark"] = watermark
        if camera_fixed is not None:
            body["camera_fixed"] = camera_fixed
        # Seedance 2.0 / 1.5 pro: native soundtrack (default true on API)
        if generate_audio is not None:
            body["generate_audio"] = bool(generate_audio)
        if extra:
            body.update(extra)

        url = f"{self.base_url}/contents/generations/tasks"
        data = await self._request_json("POST", url, json_body=body, label="video create")

        task_id = data.get("id") or (data.get("data") or {}).get("id")
        if not task_id:
            raise RuntimeError(f"video create missing task id: {data}")
        log.info("volc_video_task_created", task_id=task_id, model=use_model)
        return str(task_id)

    async def get_task(self, task_id: str) -> VideoTaskResult:
        url = f"{self.base_url}/contents/generations/tasks/{task_id}"
        data = await self._request_json("GET", url, label="video query")

        status = str(data.get("status") or data.get("Status") or "unknown").lower()
        video_url = None
        content = data.get("content") or {}
        if isinstance(content, dict):
            video_url = content.get("video_url") or content.get("url")
        if not video_url:
            video_url = data.get("video_url")
        if not video_url and isinstance(data.get("output"), dict):
            video_url = data["output"].get("video_url") or data["output"].get("url")
        if not video_url and isinstance(data.get("results"), list) and data["results"]:
            first = data["results"][0]
            if isinstance(first, dict):
                video_url = first.get("url") or first.get("video_url")

        return VideoTaskResult(
            task_id=task_id,
            status=status,
            video_url=str(video_url) if video_url else None,
            model=str(data.get("model") or self.model),
            raw=data if isinstance(data, dict) else {},
        )

    async def wait_task(self, task_id: str) -> VideoTaskResult:
        """Poll until succeeded/failed or timeout."""
        elapsed = 0.0
        consecutive_errors = 0
        last: VideoTaskResult | None = None

        while elapsed <= self.poll_timeout_sec:
            try:
                last = await self.get_task(task_id)
                consecutive_errors = 0
            except Exception as exc:  # noqa: BLE001
                consecutive_errors += 1
                log.warning(
                    "volc_video_poll_error",
                    task_id=task_id,
                    consecutive_errors=consecutive_errors,
                    error=f"{type(exc).__name__}: {exc!r}",
                )
                if consecutive_errors >= 5:
                    raise RuntimeError(
                        f"video poll failed repeatedly for {task_id}: {exc!r}"
                    ) from exc
                await asyncio.sleep(self.poll_interval_sec)
                elapsed += self.poll_interval_sec
                continue

            status = last.status
            if status in ("succeeded", "success", "completed", "done"):
                if not last.video_url:
                    await asyncio.sleep(self.poll_interval_sec)
                    elapsed += self.poll_interval_sec
                    last = await self.get_task(task_id)
                if last.video_url:
                    log.info("volc_video_ok", task_id=task_id, url=last.video_url[:80])
                    return last
                raise RuntimeError(f"video succeeded but no url: {last.raw}")
            if status in ("failed", "error", "cancelled", "canceled"):
                raise RuntimeError(f"video task failed: {last.raw}")

            await asyncio.sleep(self.poll_interval_sec)
            elapsed += self.poll_interval_sec
            log.info(
                "volc_video_poll",
                task_id=task_id,
                status=status,
                elapsed=int(elapsed),
            )

        raise RuntimeError(
            f"video task timeout after {self.poll_timeout_sec}s: {task_id} "
            f"last_status={last.status if last else 'n/a'}"
        )

    async def generate_i2v(
        self,
        *,
        prompt: str,
        image_url: str | None = None,
        image_urls: list[str] | None = None,
        duration: int = 5,
        ratio: str = "9:16",
        resolution: str | None = "720p",
        generate_audio: bool | None = None,
        model: str | None = None,
        mode: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> VideoTaskResult:
        task_id = await self.create_i2v_task(
            prompt=prompt,
            image_url=image_url,
            image_urls=image_urls,
            duration=duration,
            ratio=ratio,
            resolution=resolution,
            generate_audio=generate_audio,
            model=model,
            mode=mode,
            extra=extra,
        )
        return await self.wait_task(task_id)
