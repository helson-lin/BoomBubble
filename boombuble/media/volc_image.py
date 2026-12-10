"""Volcengine Ark Seedream image generation.

POST {base}/images/generations
Auth: Bearer API Key
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx

from boombuble.logging_setup import get_logger

log = get_logger(__name__)


@dataclass
class ImageGenResult:
    urls: list[str] = field(default_factory=list)
    b64_list: list[str] = field(default_factory=list)
    model: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


class VolcArkImageClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://ark.cn-beijing.volces.com/api/v3",
        model: str = "doubao-seedream-4-0-250828",
        timeout_sec: float = 180.0,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_sec = timeout_sec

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
    ) -> ImageGenResult:
        if not self.api_key:
            raise RuntimeError(
                "Volc Ark image API key missing "
                "(VOLC_ARK_API_KEY / VOLC_LLM_API_KEY)"
            )
        if not prompt.strip():
            raise ValueError("empty image prompt")

        use_model = (model or self.model or "").strip() or self.model
        body: dict[str, Any] = {
            "model": use_model,
            "prompt": prompt,
            "size": size,
            "n": n,
            "response_format": response_format,
            "watermark": watermark,
        }
        # image-to-image / reference (Seedream 4.x supports image field)
        if image:
            body["image"] = image
        if seed is not None:
            body["seed"] = seed
        if extra:
            body.update(extra)

        url = f"{self.base_url}/images/generations"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        timeout = httpx.Timeout(
            connect=20.0, read=float(self.timeout_sec), write=30.0, pool=20.0
        )
        last_exc: Exception | None = None
        data: Any = None
        for attempt in range(1, 4):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(url, headers=headers, json=body)
                try:
                    data = resp.json()
                except Exception as exc:  # noqa: BLE001
                    raise RuntimeError(f"image gen non-JSON: {resp.text[:400]}") from exc
                if resp.status_code >= 400:
                    raise RuntimeError(f"image gen HTTP {resp.status_code}: {data}")
                break
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_exc = exc
                log.warning(
                    "volc_image_retry",
                    attempt=attempt,
                    error=f"{type(exc).__name__}: {exc!r}",
                )
                if attempt >= 3:
                    raise RuntimeError(
                        f"image gen network failed: {type(exc).__name__}: {exc!r}"
                    ) from exc
        if data is None:
            raise RuntimeError(f"image gen failed: {last_exc!r}")

        urls: list[str] = []
        b64s: list[str] = []
        for item in data.get("data") or []:
            if not isinstance(item, dict):
                continue
            if item.get("url"):
                urls.append(str(item["url"]))
            if item.get("b64_json"):
                b64s.append(str(item["b64_json"]))

        if not urls and not b64s:
            raise RuntimeError(f"image gen empty result: {data}")

        log.info(
            "volc_image_ok",
            model=use_model,
            urls=len(urls),
            b64=len(b64s),
            prompt_preview=prompt[:80],
        )
        return ImageGenResult(
            urls=urls,
            b64_list=b64s,
            model=str(data.get("model") or use_model),
            raw=data if isinstance(data, dict) else {},
        )
