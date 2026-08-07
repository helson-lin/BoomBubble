"""LLM client contract for Script / Storyboard / Compliance agents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

MessageContent = str | list[dict[str, Any]]


@dataclass
class ChatMessage:
    role: Literal["system", "user", "assistant"]
    # OpenAI-compatible multimodal messages accept either plain text or an
    # ordered list of content parts (text/image_url/video_url, depending on
    # the channel's model).
    content: MessageContent


@dataclass
class LLMResponse:
    content: str
    model: str
    provider: str
    usage: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


class LLMClient(ABC):
    provider: str
    supports_multimodal: bool = True

    @abstractmethod
    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        response_format_json: bool = False,
        model: str | None = None,
    ) -> LLMResponse:
        """Chat completion; optionally request JSON object mode."""

    async def chat_json(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        model: str | None = None,
    ) -> LLMResponse:
        return await self.chat(
            messages,
            temperature=temperature,
            response_format_json=True,
            model=model,
        )
