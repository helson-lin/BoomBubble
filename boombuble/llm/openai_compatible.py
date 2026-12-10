"""OpenAI-compatible multimodal Chat Completions client."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from boombuble.llm.base import ChatMessage, LLMClient, LLMResponse
from boombuble.llm.json_util import strip_think_content
from boombuble.logging_setup import get_logger

log = get_logger(__name__)

# Gateway / provider transient failures (Cloudflare 524 = origin timeout)
_RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504, 520, 522, 524})


def _parse_sse_chat_completion(raw_text: str) -> dict[str, Any]:
    """Aggregate OpenAI-style SSE chunks into a single completion-like dict."""
    content_parts: list[str] = []
    model = ""
    usage: dict[str, Any] = {}
    finish_reason = None
    last_id = ""

    for line in raw_text.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if not data_str or data_str == "[DONE]":
            continue
        try:
            chunk = json.loads(data_str)
        except json.JSONDecodeError:
            continue
        if not isinstance(chunk, dict):
            continue
        last_id = chunk.get("id") or last_id
        model = chunk.get("model") or model
        if chunk.get("usage"):
            usage = chunk["usage"]
        for choice in chunk.get("choices") or []:
            if not isinstance(choice, dict):
                continue
            delta = choice.get("delta") or {}
            if isinstance(delta, dict) and delta.get("content"):
                content_parts.append(str(delta["content"]))
            msg = choice.get("message") or {}
            if isinstance(msg, dict) and msg.get("content") and not delta:
                content_parts.append(str(msg["content"]))
            if choice.get("finish_reason"):
                finish_reason = choice.get("finish_reason")

    content = "".join(content_parts)
    if not content and not model:
        raise ValueError("empty SSE stream")
    return {
        "id": last_id,
        "object": "chat.completion",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": finish_reason or "stop",
            }
        ],
        "usage": usage,
    }


def _normalize_completion_payload(data: Any, raw_text: str) -> dict[str, Any]:
    """Accept standard JSON completion or SSE stream body."""
    if isinstance(data, dict) and data.get("choices") is not None:
        return data
    # APIMart keeps the OpenAI completion object inside a success envelope.
    # Unwrap only when the nested value is itself completion-shaped so other
    # OpenAI-compatible gateways keep their existing behavior.
    nested = data.get("data") if isinstance(data, dict) else None
    if isinstance(nested, dict) and nested.get("choices") is not None:
        return nested

    text = ""
    if isinstance(data, dict) and "raw_text" in data:
        text = str(data["raw_text"])
    elif isinstance(data, str):
        text = data
    else:
        text = raw_text or ""

    if "data:" in text:
        return _parse_sse_chat_completion(text)

    if isinstance(data, dict):
        return data
    raise ValueError(f"unrecognized completion payload: {text[:300]}")


class OpenAICompatibleClient(LLMClient):
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        provider: str = "openai_compatible",
        supports_multimodal: bool = True,
        timeout_sec: float = 180.0,
        default_temperature: float = 0.4,
        max_http_retries: int = 3,
    ) -> None:
        self.provider = provider
        self.supports_multimodal = supports_multimodal
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_sec = timeout_sec
        self.default_temperature = default_temperature
        self.max_http_retries = max(1, max_http_retries)

    def _timeout(self) -> httpx.Timeout:
        # Separate connect/read: gateways often need long read (524 risk if short)
        read = max(30.0, float(self.timeout_sec))
        return httpx.Timeout(connect=20.0, read=read, write=60.0, pool=20.0)

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        response_format_json: bool = False,
        model: str | None = None,
    ) -> LLMResponse:
        if not self.api_key:
            raise RuntimeError(
                f"LLM API key missing for provider={self.provider}. "
                "Set the provider-specific *_LLM_API_KEY (or LLM_API_KEY) in .env"
            )
        use_model = model or self.model
        if not use_model:
            raise RuntimeError(
                f"LLM model missing for provider={self.provider}. "
                "Set the provider-specific *_LLM_MODEL (or LLM_MODEL) in .env"
            )

        payload: dict[str, Any] = {
            "model": use_model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": self.default_temperature if temperature is None else temperature,
            "stream": False,
        }
        if response_format_json:
            payload["response_format"] = {"type": "json_object"}

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        last_err: Exception | None = None
        for attempt in range(1, self.max_http_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self._timeout()) as client:
                    resp = await client.post(url, headers=headers, json=payload)
                    raw_text = resp.text
                    try:
                        data: Any = resp.json()
                    except Exception:  # noqa: BLE001
                        data = {"raw_text": raw_text}

                    if resp.status_code >= 400:
                        retryable = resp.status_code in _RETRYABLE_STATUS
                        log.error(
                            "llm_http_error",
                            provider=self.provider,
                            status=resp.status_code,
                            attempt=attempt,
                            retryable=retryable,
                            body=str(data)[:400],
                        )
                        err = RuntimeError(
                            f"LLM HTTP {resp.status_code} provider={self.provider}: {data}"
                        )
                        if retryable and attempt < self.max_http_retries:
                            # 524/504: wait longer before retry
                            delay = min(
                                20.0,
                                1.5 * attempt + (4.0 if resp.status_code == 524 else 0),
                            )
                            log.warning(
                                "llm_http_retry",
                                status=resp.status_code,
                                attempt=attempt,
                                sleep=delay,
                            )
                            await asyncio.sleep(delay)
                            last_err = err
                            continue
                        raise err

            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_err = RuntimeError(
                    f"LLM network {type(exc).__name__} provider={self.provider}: {exc!r}"
                )
                log.warning(
                    "llm_transport_retry",
                    attempt=attempt,
                    error=str(last_err),
                )
                if attempt < self.max_http_retries:
                    await asyncio.sleep(1.5 * attempt)
                    continue
                raise last_err from exc

            # success path
            try:
                data = _normalize_completion_payload(data, raw_text)
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(
                    f"Unexpected LLM response shape: {str(data)[:400]}"
                ) from exc

            content = ""
            try:
                message = data["choices"][0]["message"] or {}
                content = message.get("content") or ""
            except (KeyError, IndexError, TypeError) as exc:
                raise RuntimeError(f"Unexpected LLM response shape: {data}") from exc
            # Reasoning models (MiniMax-M2, DeepSeek-R1) may put <think> in
            # content. Never fall back to reasoning_content for the visible reply.
            content = strip_think_content(str(content))

            if not str(content).strip():
                # Empty body after 200 is also flaky — retry
                last_err = RuntimeError(
                    f"LLM empty content provider={self.provider} model={use_model}"
                )
                if attempt < self.max_http_retries:
                    log.warning("llm_empty_content_retry", attempt=attempt)
                    await asyncio.sleep(1.0 * attempt)
                    continue
                raise last_err

            usage = data.get("usage") or {}
            return LLMResponse(
                content=content,
                model=data.get("model") or use_model,
                provider=self.provider,
                usage=usage if isinstance(usage, dict) else {},
                raw=data if isinstance(data, dict) else {},
            )

        raise last_err or RuntimeError("LLM request failed")
