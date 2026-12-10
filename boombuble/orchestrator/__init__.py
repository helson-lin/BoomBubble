"""Orchestrator package.

Keep this module light so submodules such as ``canvas_ports`` can be imported
from schemas without pulling the full service graph (and a circular import
through ``schemas.api``).
"""

from __future__ import annotations

from typing import Any

from boombuble.orchestrator.dag import DAG_STEPS, agent_for_task, next_tasks_after

__all__ = [
    "DAG_STEPS",
    "OrchestratorService",
    "agent_for_task",
    "next_tasks_after",
]


def __getattr__(name: str) -> Any:
    if name == "OrchestratorService":
        from boombuble.orchestrator.service import OrchestratorService

        return OrchestratorService
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
