"""LLM client contract for Script / Storyboard / Compliance agents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass
class ChatMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass
class LLMResponse:
    content: str
    model: str
    provider: str
    usage: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


class LLMClient(ABC):
    provider: str

    @abstractmethod
    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        response_format_json: bool = False,
        model: str | None = None,
    ) -> LLMResponse:
        """Chat completion. When response_format_json=True, request JSON object mode if supported."""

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
