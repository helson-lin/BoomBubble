"""High-level LLM helpers used by agents."""

from __future__ import annotations

import asyncio
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from boombuble.config import get_settings
from boombuble.llm.base import ChatMessage, LLMClient
from boombuble.llm.factory import get_llm_client
from boombuble.llm.json_util import extract_json_object
from boombuble.logging_setup import get_logger

log = get_logger(__name__)
T = TypeVar("T", bound=BaseModel)


def is_transient_llm_error(exc: BaseException) -> bool:
    s = str(exc)
    markers = (
        "HTTP 408",
        "HTTP 425",
        "HTTP 429",
        "HTTP 500",
        "HTTP 502",
        "HTTP 503",
        "HTTP 504",
        "HTTP 520",
        "HTTP 522",
        "HTTP 524",
        "Timeout",
        "timeout",
        "ReadTimeout",
        "ConnectError",
        "network",
        "empty content",
        "TransportError",
    )
    return any(m in s for m in markers)


async def chat_structured(
    *,
    system: str,
    user: str,
    schema: type[T],
    client: LLMClient | None = None,
    temperature: float | None = None,
    max_retries: int | None = None,
) -> tuple[T, dict[str, Any]]:
    """Call LLM and validate response as Pydantic model with repair retries."""
    settings = get_settings()
    llm = client or get_llm_client()
    retries = settings.llm_max_retries if max_retries is None else max_retries
    temp = settings.llm_temperature if temperature is None else temperature

    messages = [
        ChatMessage(role="system", content=system),
        ChatMessage(role="user", content=user),
    ]
    last_error: Exception | None = None
    meta: dict[str, Any] = {"provider": llm.provider, "attempts": []}

    for attempt in range(retries + 1):
        # Prefer json_object once; after gateway errors skip it (smaller request surface)
        use_json_mode = attempt == 0
        try:
            resp = await llm.chat(
                messages,
                temperature=temp,
                response_format_json=use_json_mode,
            )
        except Exception as exc:  # noqa: BLE001
            # Some gateways reject response_format — fall back without it
            if use_json_mode and "response_format" in str(exc).lower():
                log.warning("llm_json_mode_failed", error=str(exc))
                try:
                    resp = await llm.chat(
                        messages,
                        temperature=temp,
                        response_format_json=False,
                    )
                except Exception as exc2:  # noqa: BLE001
                    last_error = exc2
                    meta["attempts"].append({"error": str(exc2), "phase": "http"})
                    if is_transient_llm_error(exc2) and attempt < retries:
                        await asyncio.sleep(min(12.0, 2.0 * (attempt + 1)))
                    continue
            else:
                last_error = exc
                meta["attempts"].append({"error": str(exc), "phase": "http"})
                if is_transient_llm_error(exc) and attempt < retries:
                    delay = min(15.0, 2.0 * (attempt + 1))
                    if "524" in str(exc):
                        delay = max(delay, 6.0)
                    log.warning(
                        "llm_structured_transient_retry",
                        attempt=attempt,
                        sleep=delay,
                        error=str(exc)[:200],
                    )
                    await asyncio.sleep(delay)
                continue

        meta["model"] = resp.model
        meta["usage"] = resp.usage
        meta["attempts"].append(
            {
                "phase": "parse",
                "content_preview": (resp.content or "")[:300],
            }
        )
        try:
            data = extract_json_object(resp.content)
            model = schema.model_validate(data)
            meta["raw_content"] = resp.content
            return model, meta
        except (ValueError, ValidationError, TypeError) as exc:
            last_error = exc
            log.warning(
                "llm_schema_retry",
                attempt=attempt,
                error=str(exc),
                schema=schema.__name__,
            )
            # Repair turn — keep payload small
            messages = [
                ChatMessage(role="system", content=system),
                ChatMessage(role="user", content=user),
                ChatMessage(role="assistant", content=(resp.content or "")[:2000]),
                ChatMessage(
                    role="user",
                    content=(
                        "上一次输出无法通过 schema 校验。请只输出合法 JSON 对象，不要 markdown。"
                        f"\n错误: {exc}\n"
                        "必需字段: risk_level, issues, approved, approved_script, summary "
                        "（若是脚本任务则 hooks/main_script/cta/cover_titles）"
                    ),
                ),
            ]

    raise RuntimeError(f"LLM structured output failed after retries: {last_error}")
