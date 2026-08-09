"""Durable lifecycle helpers shared by Agent SSE and background workers."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.agents.event_security import sanitize_agent_payload
from boombuble.db.models import AgentRun, AgentRunTask, JobTask
from boombuble.outbox import record_agent_resume_dispatch

AGENT_ACTIVE_STATUSES = frozenset({"running", "waiting_task", "resume_pending"})
AGENT_TERMINAL_STATUSES = frozenset(
    {"waiting_user", "completed", "failed", "cancelled", "limit_reached", "superseded"}
)
TASK_TERMINAL_STATUSES = frozenset({"success", "failed", "cancelled", "cached", "skipped"})


def runtime_status_to_run_status(status: str, wait_reason: str | None = None) -> str:
    if status == "failed":
        return "failed"
    if status == "waiting" and wait_reason == "task":
        return "waiting_task"
    if status == "waiting":
        return "waiting_user"
    if status == "limit":
        return "limit_reached"
    if status == "cancelled":
        return "cancelled"
    return "completed"


def build_agent_checkpoint(
    *,
    execution_mode: str,
    wait_reason: str | None,
    turn_scope: dict[str, Any] | None,
    pending_approval: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build a bounded recovery checkpoint without prompts, graphs or media bytes."""

    scope = turn_scope if isinstance(turn_scope, dict) else {}

    def ids(name: str) -> list[str]:
        return [str(value)[:120] for value in (scope.get(name) or [])[:50] if str(value)]

    checkpoint: dict[str, Any] = {
        "schema_version": 1,
        "execution_mode": execution_mode,
        "wait_reason": wait_reason,
        "turn_scope": {
            "mutated_node_ids": ids("mutated_node_ids"),
            "run_node_ids": ids("run_node_ids"),
            "task_ids": ids("task_ids"),
        },
    }
    if pending_approval:
        checkpoint["pending_approval"] = sanitize_agent_payload(pending_approval)
    return checkpoint


async def link_agent_run_task(
    session: AsyncSession,
    *,
    run_id: uuid.UUID | None,
    task: JobTask,
) -> None:
    if run_id is None:
        return
    existing = await session.get(AgentRunTask, (run_id, task.id))
    if existing is None:
        session.add(
            AgentRunTask(
                agent_run_id=run_id,
                task_id=task.id,
                node_id=task.node_id,
            )
        )


async def schedule_agent_resumes_for_task(
    session: AsyncSession,
    task_id: uuid.UUID,
) -> list[tuple[uuid.UUID, int]]:
    """Move waiting runs to resume_pending exactly once when dependencies finish."""

    run_ids = list(
        (
            await session.scalars(
                select(AgentRunTask.agent_run_id).where(AgentRunTask.task_id == task_id)
            )
        ).all()
    )
    scheduled: list[tuple[uuid.UUID, int]] = []
    for run_id in dict.fromkeys(run_ids):
        run = await session.scalar(
            select(AgentRun).where(AgentRun.id == run_id).with_for_update()
        )
        if run is None:
            continue
        dependencies = list(
            (
                await session.scalars(
                    select(JobTask)
                    .join(AgentRunTask, AgentRunTask.task_id == JobTask.id)
                    .where(AgentRunTask.agent_run_id == run.id)
                )
            ).all()
        )
        all_dependencies_terminal = bool(dependencies) and all(
            str(task.status) in TASK_TERMINAL_STATUSES for task in dependencies
        )
        settled = Decimal("0")
        has_settlement = False
        unknown_task_sources: list[str] = []
        for dependency in dependencies:
            if str(dependency.status) not in TASK_TERMINAL_STATUSES:
                continue
            output_json = getattr(dependency, "output_json", {})
            raw_cost = (
                output_json.get("cost_cny")
                if isinstance(output_json, dict)
                else None
            )
            if raw_cost is not None:
                try:
                    settled += Decimal(str(raw_cost))
                    has_settlement = True
                    continue
                except (InvalidOperation, ValueError):
                    pass
            if str(getattr(dependency, "kind", "") or "") in {
                "gen_image",
                "gen_video",
                "tts",
                "bgm",
                "remove_background",
                "outpaint",
                "upscale",
                "inpaint",
            }:
                unknown_task_sources.append(
                    f"media_task:{getattr(dependency, 'id', 'unknown')}"
                )
        if all_dependencies_terminal:
            run.media_settled_cost_cny = settled if has_settlement else None
            sources = [
                str(source)
                for source in (getattr(run, "unknown_cost_sources", []) or [])
                if not str(source).startswith("media_task:")
                and str(source) != "media:provider_rate_or_settlement"
            ]
            run.unknown_cost_sources = [*sources, *unknown_task_sources]
            run.media_cost_unknown = bool(unknown_task_sources)
        if run.status != "waiting_task":
            continue
        if not all_dependencies_terminal:
            continue
        run.resume_generation = int(run.resume_generation or 0) + 1
        run.status = "resume_pending"
        run.resume_requested_at = datetime.now(UTC)
        run.last_event_at = datetime.now(UTC)
        await record_agent_resume_dispatch(session, run.id, run.resume_generation)
        scheduled.append((run.id, run.resume_generation))
    return scheduled


async def schedule_ready_agent_resumes(
    session: AsyncSession,
) -> list[tuple[uuid.UUID, int]]:
    """Recover a missed task-completion wakeup from durable associations."""

    task_ids = list(
        (
            await session.scalars(
                select(AgentRunTask.task_id)
                .join(AgentRun, AgentRun.id == AgentRunTask.agent_run_id)
                .join(JobTask, JobTask.id == AgentRunTask.task_id)
                .where(
                    AgentRun.status == "waiting_task",
                    JobTask.status.in_(TASK_TERMINAL_STATUSES),
                )
                .distinct()
            )
        ).all()
    )
    scheduled: list[tuple[uuid.UUID, int]] = []
    for task_id in task_ids:
        scheduled.extend(await schedule_agent_resumes_for_task(session, task_id))
    return scheduled


async def recover_stale_agent_resumes(
    session: AsyncSession,
    *,
    stale_before: datetime,
) -> list[tuple[uuid.UUID, int]]:
    """Requeue crashed background resumes using a new fenced generation."""

    runs = list(
        (
            await session.scalars(
                select(AgentRun)
                .where(
                    AgentRun.status == "running",
                    AgentRun.resume_generation > 0,
                    AgentRun.last_event_at < stale_before,
                )
                .with_for_update(skip_locked=True)
            )
        ).all()
    )
    recovered: list[tuple[uuid.UUID, int]] = []
    now = datetime.now(UTC)
    for run in runs:
        run.resume_generation = int(run.resume_generation or 0) + 1
        run.status = "resume_pending"
        run.resume_requested_at = now
        run.last_event_at = now
        await record_agent_resume_dispatch(session, run.id, run.resume_generation)
        recovered.append((run.id, run.resume_generation))
    return recovered
