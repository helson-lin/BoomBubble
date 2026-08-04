"""Base agent contract for pipeline workers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID


@dataclass
class AgentContext:
    job_id: UUID
    task_name: str
    version: int
    product_brief: dict[str, Any]
    input_data: dict[str, Any] = field(default_factory=dict)
    trace_id: str = ""


@dataclass
class AgentResult:
    success: bool
    output: dict[str, Any] = field(default_factory=dict)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    retryable: bool = True


class BaseAgent(ABC):
    name: str = "base_agent"

    @abstractmethod
    async def run(self, ctx: AgentContext) -> AgentResult:
        ...
