"""High-level LLM helpers used by agents."""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel, ValidationError

from boombuble.config import get_settings
from boombuble.llm.base import ChatMessage, LLMClient
from boombuble.llm.factory import get_llm_client
from boombuble.llm.json_util import extract_json_object
from boombuble.logging_setup import get_logger

log = get_logger(__name__)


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


def _schema_contract(schema: type[BaseModel]) -> str:
    """Build a compact, schema-specific contract for JSON-only gateways.

    The OpenAI-compatible client currently requests JSON object mode rather
    than provider-specific JSON Schema mode. The model therefore still needs
    an explicit contract in the prompt. Keep this summary small enough for
    nested script/storyboard schemas while preserving required fields and
    enum values such as ReactDecision.action.
    """

    try:
        schema_json = schema.model_json_schema()
    except Exception:  # noqa: BLE001
        return f"schema={schema.__name__}; 必须输出该模型可解析的 JSON 对象。"

    properties = schema_json.get("properties") or {}
    required = [str(item) for item in schema_json.get("required") or []]
    fields: list[str] = []
    for name, spec in properties.items():
        if not isinstance(spec, dict):
            fields.append(str(name))
            continue
        descriptor = str(name)
        enum = spec.get("enum")
        if isinstance(enum, list) and enum:
            descriptor += "=" + "|".join(str(item) for item in enum)
        elif spec.get("type"):
            descriptor += f":{spec['type']}"
        fields.append(descriptor)

    required_text = ", ".join(required) or "无（使用模型默认值）"
    fields_text = ", ".join(fields) or "见模型定义"
    return (
        f"schema={schema.__name__}; 必填顶层字段: {required_text}; "
        f"允许/可用顶层字段: {fields_text}"
    )


async def chat_structured[T: BaseModel](
    *,
    system: str,
    user: str,
    schema: type[T],
    client: LLMClient | None = None,
    model: str | None = None,
    image_urls: list[str] | None = None,
    temperature: float | None = None,
    max_retries: int | None = None,
) -> tuple[T, dict[str, Any]]:
    """Call LLM and validate response as Pydantic model with repair retries."""
    settings = get_settings()
    llm = client or get_llm_client()
    retries = settings.llm_max_retries if max_retries is None else max_retries
    temp = settings.llm_temperature if temperature is None else temperature
    contract = _schema_contract(schema)
    structured_system = (
        f"{system.rstrip()}\n\n"
        "【结构化输出硬约束】\n"
        f"当前任务只要求 schema={schema.__name__}。{contract}\n"
        "只输出一个 JSON 对象；不要输出其他任务的字段，不要输出 markdown，"
        "不要把合规、脚本、分镜或其他 Agent 的结果当作当前 schema。"
    )

    user_content: str | list[dict[str, Any]] = user
    safe_image_urls = [
        str(url).strip() for url in (image_urls or []) if str(url).strip()
    ] if getattr(llm, "supports_multimodal", True) else []
    if safe_image_urls:
        user_content = [
            {"type": "text", "text": user},
            *(
                {
                    "type": "image_url",
                    "image_url": {"url": url, "detail": "auto"},
                }
                for url in safe_image_urls[:9]
            ),
        ]
    messages = [
        ChatMessage(role="system", content=structured_system),
        ChatMessage(role="user", content=user_content),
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
                model=model,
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
                        model=model,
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
                ChatMessage(role="system", content=structured_system),
                ChatMessage(role="user", content=user_content),
                ChatMessage(role="assistant", content=(resp.content or "")[:2000]),
                ChatMessage(
                    role="user",
                    content=(
                        "上一次输出无法通过当前 schema 校验。请重新生成，"
                        "只输出一个合法 JSON 对象，不要 markdown，不要沿用其他任务的字段。"
                        f"\n当前契约: {contract}\n错误: {exc}"
                    ),
                ),
            ]

    raise RuntimeError(f"LLM structured output failed after retries: {last_error}")
