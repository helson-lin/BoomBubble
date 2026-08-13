"""Durable lifecycle helpers shared by Agent SSE and background workers."""

from __future__ import annotations

import json
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.agents.event_security import sanitize_agent_payload
from boombuble.agents.llm_budget import decimal_or_none
from boombuble.agents.media_usage import (
    MEDIA_RESERVATION_KEY,
    PAID_MEDIA_KINDS,
    AgentMediaUsageSnapshot,
    aggregate_agent_media_usage,
)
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
    llm_provider_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a bounded recovery checkpoint without prompts, graphs or media bytes."""

    scope = turn_scope if isinstance(turn_scope, dict) else {}

    def ids(name: str) -> list[str]:
        return [str(value)[:120] for value in (scope.get(name) or [])[:50] if str(value)]

    checkpoint: dict[str, Any] = {
        "schema_version": 2,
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
    if llm_provider_snapshot:
        safe_snapshot = sanitize_agent_payload(llm_provider_snapshot)
        if isinstance(safe_snapshot, dict):
            checkpoint["llm_provider_snapshot"] = safe_snapshot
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


def _merge_rate_snapshots(
    prior: list[dict[str, Any]], current: tuple[dict[str, Any], ...]
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    signatures: set[str] = set()
    for item in [*prior, *current]:
        if not isinstance(item, dict):
            continue
        signature = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)
        if signature in signatures:
            continue
        signatures.add(signature)
        merged.append(dict(item))
    return merged[-20:]


async def reconcile_agent_run_media_usage(
    session: AsyncSession,
    run: AgentRun,
    *,
    dependencies: list[JobTask] | None = None,
) -> AgentMediaUsageSnapshot:
    """Rebuild every media field from linked task reservations and evidence."""

    if dependencies is None:
        dependencies = list(
            (
                await session.scalars(
                    select(JobTask)
                    .join(AgentRunTask, AgentRunTask.task_id == JobTask.id)
                    .where(AgentRunTask.agent_run_id == run.id)
                )
            ).all()
        )
    snapshot = aggregate_agent_media_usage(dependencies)
    paid_dependencies = [
        task
        for task in dependencies
        if str(getattr(task, "kind", "") or "") in PAID_MEDIA_KINDS
    ]
    has_legacy_unknown = any(
        MEDIA_RESERVATION_KEY
        not in (
            getattr(task, "input_json", {})
            if isinstance(getattr(task, "input_json", {}), dict)
            else {}
        )
        for task in paid_dependencies
    )
    # Pre-reservation runs cannot reconstruct the per-task estimate. Preserve
    # their prior conservative amount only while a linked task is unresolved.
    if has_legacy_unknown:
        prior_estimate = float(getattr(run, "media_estimated_cost_cny", None) or 0.0)
        estimated = max(snapshot.estimated_cost_cny, prior_estimate)
        known = snapshot.known_cost_cny
        if snapshot.cost_unknown:
            known = max(known, float(getattr(run, "media_cost_cny", None) or 0.0))
        snapshot = replace(
            snapshot,
            known_cost_cny=round(known, 6),
            estimated_cost_cny=round(estimated, 6),
        )

    run.media_cost_cny = snapshot.known_cost_cny if paid_dependencies else None
    run.media_estimated_cost_cny = (
        decimal_or_none(snapshot.estimated_cost_cny) if paid_dependencies else None
    )
    settled_cost = decimal_or_none(snapshot.settled_cost_cny)
    run.media_settled_cost_cny = (
        settled_cost.quantize(Decimal("0.000001")) if settled_cost is not None else None
    )
    run.media_cost_unknown = snapshot.cost_unknown
    run.media_task_count = snapshot.task_count
    run.media_output_count = snapshot.output_count

    prior_sources = [
        str(source)
        for source in (getattr(run, "unknown_cost_sources", []) or [])
        if not str(source).startswith("media_task:")
        and str(source) != "media:provider_rate_or_settlement"
    ]
    run.unknown_cost_sources = [*prior_sources, *snapshot.unknown_task_sources]
    rate_snapshot = dict(getattr(run, "rate_snapshot", {}) or {})
    prior_media_rates = (
        list(rate_snapshot.get("media") or [])
        if isinstance(rate_snapshot.get("media"), list)
        else []
    )
    merged_media_rates = _merge_rate_snapshots(prior_media_rates, snapshot.rate_snapshots)
    if merged_media_rates or "media" in rate_snapshot:
        rate_snapshot["media"] = merged_media_rates
    run.rate_snapshot = rate_snapshot
    return snapshot


async def lock_agent_run_for_finalization(
    session: AsyncSession,
    run_id: uuid.UUID,
    *,
    resume_generation: int | None = None,
) -> AgentRun | None:
    """Fence a running run before reading task facts for a terminal write.

    Task completion reconciliation uses the same row lock. Taking it before
    aggregating linked tasks prevents a finalizer from overwriting a newer
    actual or explicit-zero settlement with an earlier pending estimate.
    Callers that also touch project state must acquire the Project lock first.
    """

    filters = [AgentRun.id == run_id, AgentRun.status == "running"]
    if resume_generation is not None:
        filters.append(AgentRun.resume_generation == resume_generation)
    return await session.scalar(
        select(AgentRun)
        .where(*filters)
        .with_for_update()
        .execution_options(populate_existing=True)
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
        await reconcile_agent_run_media_usage(
            session,
            run,
            dependencies=dependencies,
        )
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
