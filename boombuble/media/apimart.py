"""APIMart unified asynchronous image and video generation client.

Submit:
  POST {base}/images/generations
  POST {base}/videos/generations
Poll:
  GET  {base}/tasks/{task_id}
"""

from __future__ import annotations

import asyncio
import math
import time
from typing import Any

import httpx

from boombuble.logging_setup import get_logger
from boombuble.media.volc_image import ImageGenResult
from boombuble.media.volc_video import VideoTaskResult

log = get_logger(__name__)

_IMAGE_RATIOS = {
    "1:1",
    "3:2",
    "2:3",
    "4:3",
    "3:4",
    "5:4",
    "4:5",
    "16:9",
    "9:16",
    "2:1",
    "1:2",
    "3:1",
    "1:3",
    "21:9",
    "9:21",
}


def _normalize_image_size(size: str) -> str:
    """Prefer APIMart's portable ratio form over provider-specific pixels."""

    value = str(size or "").strip().lower().replace("：", ":")
    if value in _IMAGE_RATIOS or value == "auto":
        return value
    try:
        width_text, height_text = value.split("x", 1)
        width, height = int(width_text), int(height_text)
        divisor = math.gcd(width, height)
        ratio = f"{width // divisor}:{height // divisor}"
        return ratio if ratio in _IMAGE_RATIOS else value
    except (TypeError, ValueError, ZeroDivisionError):
        return value or "1:1"


def _task_id(payload: dict[str, Any]) -> str:
    data = payload.get("data")
    candidates = data if isinstance(data, list) else [data]
    for item in candidates:
        if isinstance(item, dict) and item.get("task_id"):
            return str(item["task_id"])
    if payload.get("task_id"):
        return str(payload["task_id"])
    raise RuntimeError(f"APIMart task response missing task_id: {payload}")


def _result_urls(result: dict[str, Any], kind: str) -> list[str]:
    values = result.get("images" if kind == "image" else "videos") or []
    urls: list[str] = []
    for item in values:
        if isinstance(item, str):
            urls.append(item)
            continue
        if not isinstance(item, dict):
            continue
        value = item.get("url") or item.get("video_url") or item.get("image_url")
        if isinstance(value, list):
            urls.extend(str(url) for url in value if url)
        elif value:
            urls.append(str(value))
    return list(dict.fromkeys(urls))


class APIMartClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.apimart.ai/v1",
        image_model: str = "gpt-image-2",
        video_model: str = "doubao-seedance-2.0",
        timeout_sec: float = 180.0,
        poll_interval_sec: float = 5.0,
        poll_timeout_sec: float = 900.0,
        task_query_retries: int = 3,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.image_model = image_model
        self.video_model = video_model
        self.timeout_sec = timeout_sec
        self.poll_interval_sec = poll_interval_sec
        self.poll_timeout_sec = poll_timeout_sec
        self.task_query_retries = max(0, int(task_query_retries))

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("APIMart API key missing")
        url = f"{self.base_url}/{path.lstrip('/')}"
        timeout = httpx.Timeout(
            connect=20.0,
            read=float(self.timeout_sec),
            write=60.0,
            pool=20.0,
        )
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                if method.upper() == "POST":
                    response = await client.post(url, headers=self._headers(), json=body)
                else:
                    response = await client.get(url, headers=self._headers())
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            raise RuntimeError(f"APIMart network failed: {type(exc).__name__}: {exc!r}") from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError(
                f"APIMart non-JSON HTTP {response.status_code}: {response.text[:400]}"
            ) from exc
        if response.status_code >= 400 or not isinstance(payload, dict):
            raise RuntimeError(f"APIMart HTTP {response.status_code}: {payload}")
        code = payload.get("code")
        if code is not None and int(code) >= 400:
            raise RuntimeError(f"APIMart API {code}: {payload}")
        return payload

    async def _wait_task(self, task_id: str, *, kind: str) -> dict[str, Any]:
        started_at = time.monotonic()
        last: dict[str, Any] = {}
        while time.monotonic() - started_at <= self.poll_timeout_sec:
            payload = await self._query_task(task_id)
            data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
            last = dict(data)
            status = str(data.get("status") or "").strip().lower()
            if status == "completed":
                result = data.get("result") if isinstance(data.get("result"), dict) else {}
                if not _result_urls(result, kind):
                    raise RuntimeError(f"APIMart {kind} task completed without result: {data}")
                return data
            if status in {"failed", "cancelled", "canceled"}:
                error = data.get("error") or data.get("message") or data
                raise RuntimeError(f"APIMart {kind} task failed: {error}")
            await asyncio.sleep(self.poll_interval_sec)
            elapsed = int(time.monotonic() - started_at)
            log.info(
                "apimart_task_poll",
                task_id=task_id,
                kind=kind,
                status=status or "pending",
                elapsed=int(elapsed),
            )
        raise RuntimeError(
            f"APIMart {kind} task timeout after {self.poll_timeout_sec}s: "
            f"{task_id} last_status={last.get('status') or 'unknown'}"
        )

    async def _query_task(self, task_id: str) -> dict[str, Any]:
        """Retry safe GETs after a task has already been accepted."""

        attempts = self.task_query_retries + 1
        for attempt in range(attempts):
            try:
                return await self._request_json("GET", f"tasks/{task_id}?language=zh")
            except RuntimeError as exc:
                message = str(exc)
                retryable = (
                    "APIMart network failed:" in message
                    or any(f"APIMart HTTP {code}" in message for code in (500, 502, 503, 504))
                    or any(f"APIMart API {code}" in message for code in (500, 502, 503, 504))
                )
                if not retryable or attempt >= attempts - 1:
                    raise
                delay = min(2.0 * (2**attempt), 8.0)
                log.warning(
                    "apimart_task_query_retry",
                    task_id=task_id,
                    attempt=attempt + 1,
                    delay=delay,
                    error=message[:300],
                )
                await asyncio.sleep(delay)
        raise AssertionError("unreachable")

    async def generate(
        self,
        prompt: str,
        *,
        size: str = "1:1",
        n: int = 1,
        watermark: bool = False,
        response_format: str = "url",
        image: str | list[str] | None = None,
        seed: int | None = None,
        model: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> ImageGenResult:
        del watermark, response_format
        if not prompt.strip():
            raise ValueError("empty image prompt")
        use_model = str(model or self.image_model).strip()
        body: dict[str, Any] = {
            "model": use_model,
            "prompt": prompt,
            "n": max(1, int(n or 1)),
            "size": _normalize_image_size(size),
        }
        references = [image] if isinstance(image, str) else list(image or [])
        if references:
            body["image_urls"] = references
        if seed is not None:
            body["seed"] = seed
        if extra:
            body.update(extra)
        submitted = await self._request_json("POST", "images/generations", body=body)
        task_id = _task_id(submitted)
        completed = await self._wait_task(task_id, kind="image")
        result = completed.get("result") or {}
        urls = _result_urls(result, "image")
        return ImageGenResult(
            urls=urls,
            model=use_model,
            raw={"task_id": task_id, **completed},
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
        use_model = str(model or self.video_model).strip()
        references = [url for url in (image_urls or []) if url]
        if image_url and image_url not in references:
            references.insert(0, image_url)
        if not references:
            raise ValueError("APIMart image-to-video requires a reference image")
        body: dict[str, Any] = {
            "model": use_model,
            "prompt": prompt,
            "duration": int(duration or 5),
        }
        normalized_model = use_model.lower()
        if resolution:
            body["resolution"] = str(resolution).lower()
        if "hailuo" in normalized_model or "minimax-video" in normalized_model:
            body["first_frame_image"] = references[0]
        else:
            body["image_urls"] = references
            if ratio:
                body["size"] = ratio.replace("：", ":")
        if generate_audio is not None and "hailuo" not in normalized_model:
            body["generate_audio"] = bool(generate_audio)
        if mode == "last_frame" and len(references) > 1:
            body["last_frame_image"] = references[-1]
        if extra:
            body.update(extra)
        submitted = await self._request_json("POST", "videos/generations", body=body)
        task_id = _task_id(submitted)
        completed = await self._wait_task(task_id, kind="video")
        result = completed.get("result") or {}
        urls = _result_urls(result, "video")
        return VideoTaskResult(
            task_id=task_id,
            status="completed",
            video_url=urls[0],
            model=use_model,
            raw=completed,
        )
