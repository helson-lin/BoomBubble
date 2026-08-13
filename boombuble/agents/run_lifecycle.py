"""Durable lifecycle helpers shared by Agent SSE and background workers."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.agents.event_security import sanitize_agent_payload
from boombuble.agents.llm_budget import decimal_or_none
from boombuble.agents.media_usage import (
    MEDIA_RESERVATION_KEY,
    PAID_MEDIA_KINDS,
    AgentMediaUsageSnapshot,
    aggregate_agent_media_usage,
)
from boombuble.agents.react_context import checkpoint_asset_refs
from boombuble.agents.usage_persistence import AgentUsageAccumulator
from boombuble.db.models import (
    AgentApproval,
    AgentRun,
    AgentRunTask,
    Conversation,
    JobTask,
    Message,
    Project,
)
from boombuble.outbox import record_agent_resume_dispatch

AGENT_ACTIVE_STATUSES = frozenset({"running", "waiting_task", "resume_pending"})
AGENT_TERMINAL_STATUSES = frozenset(
    {"waiting_user", "completed", "failed", "cancelled", "limit_reached", "superseded"}
)
TASK_TERMINAL_STATUSES = frozenset({"success", "failed", "cancelled", "cached", "skipped"})


@dataclass
class AgentRunEventState:
    """Canonical terminal state collected from one Runtime event stream."""

    final_message: str = ""
    runtime_status: str = "failed"
    wait_reason: str | None = None
    pending_approval: dict[str, Any] | None = None
    question_options: list[str] = field(default_factory=list)
    turn_scope: dict[str, Any] = field(default_factory=dict)
    failure_stage: str | None = None
    terminal_event: dict[str, Any] | None = None

    def absorb(self, event: dict[str, Any]) -> None:
        """Absorb user-visible state without owning trace or artifact persistence."""

        if isinstance(event.get("turn_scope"), dict):
            self.turn_scope = dict(event["turn_scope"])
        if event.get("failure_stage"):
            self.failure_stage = str(event["failure_stage"])

        event_type = str(event.get("type") or "")
        if event_type == "tool.result":
            output = event.get("output")
            if isinstance(output, dict) and output.get("approval_consumed"):
                self.pending_approval = None
        elif event_type == "message.done":
            self.final_message = str(event.get("message") or "")
        elif event_type == "question":
            # Limit turns emit the explanatory response before the shorter
            # continuation question. Preserve the explanatory response.
            if not self.final_message:
                self.final_message = str(event.get("message") or "")
            self.question_options = [str(item) for item in event.get("options") or []]
            self.pending_approval = (
                dict(event.get("approval") or {})
                if isinstance(event.get("approval"), dict)
                else None
            )
        elif event_type == "done":
            self.runtime_status = str(event.get("status") or "failed")
            self.wait_reason = str(event.get("wait_reason") or "") or None
            self.terminal_event = dict(event)
        elif event_type == "error" and not self.final_message:
            self.final_message = str(event.get("message") or "")

    @property
    def run_status(self) -> str:
        return runtime_status_to_run_status(self.runtime_status, self.wait_reason)

    @property
    def continuation(self) -> bool:
        return self.run_status in {"waiting_task", "waiting_user", "limit_reached"} and bool(
            self.turn_scope
        )

    def message_meta(
        self,
        *,
        trace: list[dict[str, Any]],
        resumed: bool,
    ) -> dict[str, Any]:
        meta: dict[str, Any] = {
            "question_options": list(self.question_options),
            "pending_approval": self.pending_approval,
            "trace": trace[-40:],
            "limit_reached": self.run_status == "limit_reached",
            "continuation": self.continuation,
            "turn_scope": dict(self.turn_scope),
        }
        if resumed:
            meta["resumed"] = True
        return meta


@dataclass(frozen=True)
class AgentRunFinalizationResult:
    run_status: str
    persisted_run_status: str
    checkpoint: dict[str, Any]
    completed_at: datetime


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
            "turn_assets": checkpoint_asset_refs(scope.get("turn_assets") or []),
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


def build_agent_turn_job_meta(
    current: dict[str, Any],
    *,
    conversation_id: uuid.UUID,
    state: AgentRunEventState,
    usage: AgentUsageAccumulator,
    trace: list[dict[str, Any]],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build the compatibility metadata mirrored by both Agent entrypoints."""

    return {
        **current,
        "agent_runtime": "react",
        "agent_session_id": str(conversation_id),
        "agent_interaction": (
            "continue"
            if state.run_status == "limit_reached"
            else "clarify"
            if state.question_options
            else "respond"
        ),
        "agent_response": state.final_message,
        "agent_questions": [state.final_message] if state.question_options else [],
        "agent_question_options": list(state.question_options),
        "agent_messages": history[-20:],
        "agent_trace": trace[-40:],
        "agent_limit_reached": state.run_status == "limit_reached",
        "agent_continuation": state.continuation,
        "agent_usage": {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
        },
        "agent_failure_stage": state.failure_stage,
    }


def _approval_expiry(payload: dict[str, Any], *, fallback: datetime) -> datetime:
    try:
        timestamp = int(payload.get("expires_at") or 0)
        if timestamp <= 0:
            return fallback
        return datetime.fromtimestamp(timestamp, tz=UTC)
    except (TypeError, ValueError, OSError):
        return fallback


async def persist_pending_agent_approval(
    session: AsyncSession,
    *,
    run_id: uuid.UUID,
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    assistant_message_id: uuid.UUID | None,
    pending_approval: dict[str, Any] | None,
    completed_at: datetime,
) -> None:
    if not pending_approval:
        return
    approval_id = str(pending_approval.get("id") or "")
    if not approval_id or await session.get(AgentApproval, approval_id) is not None:
        return
    session.add(
        AgentApproval(
            id=approval_id,
            project_id=project_id,
            conversation_id=conversation_id,
            issued_by_run_id=run_id,
            source_message_id=assistant_message_id,
            operation=str(pending_approval.get("operation") or ""),
            target=str(pending_approval.get("target") or ""),
            canvas_revision=int(pending_approval.get("revision") or 0),
            max_cost_cny=pending_approval.get("max_cost_cny"),
            fingerprint=str(pending_approval.get("fingerprint") or ""),
            expires_at=_approval_expiry(pending_approval, fallback=completed_at),
        )
    )


async def finalize_agent_run_turn(
    session: AsyncSession,
    *,
    run_id: uuid.UUID,
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    assistant_message_id: uuid.UUID | None,
    execution_mode: str,
    llm_provider_snapshot: dict[str, Any],
    llm_provider: str | None,
    llm_model: str | None,
    llm_config_version: int,
    state: AgentRunEventState,
    usage: AgentUsageAccumulator,
    trace: list[dict[str, Any]],
    resumed: bool,
    resume_generation: int | None = None,
    completed_at: datetime | None = None,
    run_error_message: str | None = None,
) -> AgentRunFinalizationResult | None:
    """Persist one Runtime terminal transition under Project→AgentRun locks."""

    resolved_at = completed_at or datetime.now(UTC)
    await session.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    run = await lock_agent_run_for_finalization(
        session,
        run_id,
        resume_generation=resume_generation,
    )
    if run is None:
        return None

    usage.replace_media(await reconcile_agent_run_media_usage(session, run))
    usage_values = usage.persistence_values(
        llm_provider=llm_provider,
        llm_model=llm_model,
        llm_config_version=llm_config_version,
    )
    checkpoint = build_agent_checkpoint(
        execution_mode=execution_mode,
        wait_reason=state.wait_reason,
        turn_scope=state.turn_scope,
        pending_approval=state.pending_approval,
        llm_provider_snapshot=llm_provider_snapshot,
    )
    await persist_pending_agent_approval(
        session,
        run_id=run_id,
        project_id=project_id,
        conversation_id=conversation_id,
        assistant_message_id=assistant_message_id,
        pending_approval=state.pending_approval,
        completed_at=resolved_at,
    )

    if assistant_message_id is not None:
        message_status = (
            "failed"
            if state.run_status == "failed"
            else "cancelled"
            if state.run_status == "cancelled"
            else "completed"
        )
        await session.execute(
            update(Message)
            .where(Message.id == assistant_message_id)
            .values(
                content=state.final_message,
                status=message_status,
                meta=state.message_meta(trace=trace, resumed=resumed),
                completed_at=resolved_at,
            )
        )
    await session.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(updated_at=resolved_at)
    )

    run.status = state.run_status
    run.wait_reason = state.wait_reason
    run.checkpoint_json = checkpoint
    run.last_event_at = resolved_at
    run.finished_at = None if state.run_status == "waiting_task" else resolved_at
    run.failure_stage = state.failure_stage
    run.error_message = (
        run_error_message if state.run_status in {"failed", "cancelled"} else None
    )
    if run.error_message is None and state.run_status == "failed":
        run.error_message = state.final_message or None
    for name, value in usage_values.items():
        setattr(run, name, value)
    await session.flush()

    persisted_run_status = state.run_status
    if state.run_status == "waiting_task":
        for raw_task_id in checkpoint["turn_scope"]["task_ids"]:
            try:
                scheduled = await schedule_agent_resumes_for_task(
                    session,
                    uuid.UUID(raw_task_id),
                )
            except ValueError:
                continue
            if any(scheduled_run_id == run_id for scheduled_run_id, _ in scheduled):
                persisted_run_status = "resume_pending"

    return AgentRunFinalizationResult(
        run_status=state.run_status,
        persisted_run_status=persisted_run_status,
        checkpoint=checkpoint,
        completed_at=resolved_at,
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
