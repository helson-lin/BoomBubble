"""Transactional task dispatch intents and safe Redis delivery."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import bindparam, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.db.models import OutboxEvent


def task_dedupe_key(job_id: uuid.UUID, task_name: str, version: int) -> str:
    return f"pipeline.task:{job_id}:{task_name}:{version}"


async def record_agent_resume_dispatch(
    session: AsyncSession,
    run_id: uuid.UUID,
    generation: int,
) -> OutboxEvent:
    """Persist one idempotent background Agent continuation intent."""

    dedupe_key = f"agent.resume:{run_id}:{generation}"
    payload = {"run_id": str(run_id), "generation": int(generation)}
    await session.execute(
        pg_insert(OutboxEvent)
        .values(
            aggregate_type="agent_run",
            aggregate_id=run_id,
            event_type="agent.resume",
            dedupe_key=dedupe_key,
            payload=payload,
            status="pending",
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
    )
    event = await session.scalar(
        select(OutboxEvent).where(OutboxEvent.dedupe_key == dedupe_key)
    )
    if event is None:
        event = OutboxEvent(
            aggregate_type="agent_run",
            aggregate_id=run_id,
            event_type="agent.resume",
            dedupe_key=dedupe_key,
            payload=payload,
            status="pending",
        )
        session.add(event)
    return event


async def record_canvas_dispatch(
    session: AsyncSession,
    task_id: uuid.UUID,
    *,
    control: str | None = None,
    redelivery: bool = False,
    delay_seconds: int = 0,
) -> OutboxEvent:
    """Persist one idempotent canvas generation or cancellation intent."""

    prefix = "canvas.cancel" if control == "cancel" else "canvas.task"
    dedupe_key = f"{prefix}:{task_id}"
    payload = {"task_id": str(task_id)}
    available_at = datetime.now(UTC) + timedelta(seconds=max(0, delay_seconds))
    if control:
        payload["control"] = control
    await session.execute(
        pg_insert(OutboxEvent)
        .values(
            aggregate_type="canvas_task",
            aggregate_id=task_id,
            event_type=prefix,
            dedupe_key=dedupe_key,
            payload=payload,
            status="pending",
            available_at=available_at,
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
    )
    event = await session.scalar(select(OutboxEvent).where(OutboxEvent.dedupe_key == dedupe_key))
    if event is None:
        event = OutboxEvent(
            aggregate_type="canvas_task",
            aggregate_id=task_id,
            event_type=prefix,
            dedupe_key=dedupe_key,
            payload=payload,
            status="pending",
            available_at=available_at,
        )
        session.add(event)
    elif event.status in {"sent", "processing"} and not redelivery:
        return event
    else:
        event.status = "pending"
        event.error_message = None
        event.processed_at = None
        event.available_at = available_at
    return event


async def record_task_dispatch(
    session: AsyncSession,
    job_id: uuid.UUID,
    task_name: str,
    version: int,
    *,
    redelivery: bool = False,
) -> OutboxEvent:
    """Insert a task dispatch intent idempotently within the current transaction."""

    dedupe_key = task_dedupe_key(job_id, task_name, version)
    await session.execute(
        pg_insert(OutboxEvent)
        .values(
            aggregate_type="video_job",
            aggregate_id=job_id,
            event_type="pipeline.task",
            dedupe_key=dedupe_key,
            payload={"task_name": task_name, "version": version},
            status="pending",
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
    )
    event = await session.scalar(select(OutboxEvent).where(OutboxEvent.dedupe_key == dedupe_key))
    if event is None:
        event = OutboxEvent(
            aggregate_type="video_job",
            aggregate_id=job_id,
            event_type="pipeline.task",
            dedupe_key=dedupe_key,
            payload={"task_name": task_name, "version": version},
            status="pending",
        )
        session.add(event)
    elif event.status in {"sent", "processing"} and not redelivery:
        return event
    else:
        event.status = "pending"
        event.error_message = None
        event.processed_at = None
        event.available_at = datetime.now(UTC)
    return event


async def record_task_dispatches(
    session: AsyncSession,
    job_id: uuid.UUID,
    task_names: list[str],
    version: int,
) -> list[OutboxEvent]:
    """Insert dispatch intents for many tasks with two round-trips total."""

    unique_tasks = list(dict.fromkeys(task_names))
    if not unique_tasks:
        return []
    keys = [task_dedupe_key(job_id, task_name, version) for task_name in unique_tasks]
    await session.execute(
        pg_insert(OutboxEvent)
        .values(
            [
                {
                    "aggregate_type": "video_job",
                    "aggregate_id": job_id,
                    "event_type": "pipeline.task",
                    "dedupe_key": key,
                    "payload": {"task_name": task_name, "version": version},
                    "status": "pending",
                }
                for task_name, key in zip(unique_tasks, keys)
            ]
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
    )
    rows = (
        await session.execute(select(OutboxEvent).where(OutboxEvent.dedupe_key.in_(keys)))
    ).scalars().all()
    by_key = {row.dedupe_key: row for row in rows}
    now = datetime.now(UTC)
    events: list[OutboxEvent] = []
    for task_name, key in zip(unique_tasks, keys):
        event = by_key.get(key)
        if event is None:
            event = OutboxEvent(
                aggregate_type="video_job",
                aggregate_id=job_id,
                event_type="pipeline.task",
                dedupe_key=key,
                payload={"task_name": task_name, "version": version},
                status="pending",
            )
            session.add(event)
        elif event.status not in {"sent", "processing"}:
            event.status = "pending"
            event.error_message = None
            event.processed_at = None
            event.available_at = now
        events.append(event)
    return events


async def dispatch_pending_events(
    session: AsyncSession,
    redis: Any,
    *,
    limit: int = 50,
) -> int:
    """Claim and send pending events.

    The database state is the source of truth. A crash after Redis accepts a
    job but before marking the event sent can cause a duplicate delivery; the
    worker's task claim is idempotent and prevents a second model execution.
    """

    now = datetime.now(UTC)
    stmt = (
        select(OutboxEvent)
        .where(
            or_(
                OutboxEvent.status == "pending",
                OutboxEvent.status == "processing",
            ),
            OutboxEvent.available_at <= now,
        )
        .order_by(OutboxEvent.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    events = list((await session.execute(stmt)).scalars().all())
    if not events:
        return 0
    # ``expire_on_commit=True`` is intentional for worker concurrency. Snapshot
    # every value needed for delivery before committing the claim transaction;
    # reading ORM attributes after that commit would trigger an implicit async
    # refresh and fail with MissingGreenlet.
    deliveries = [
        (
            event.id,
            event.aggregate_id,
            event.event_type,
            event.payload if isinstance(event.payload, dict) else {},
        )
        for event in events
    ]
    for event_id, aggregate_id, _event_type, _payload in deliveries:
        event = next(row for row in events if row.id == event_id)
        event.status = "processing"
        event.available_at = datetime.now(UTC) + timedelta(seconds=60)
    await session.commit()

    delivered = 0
    sent_ids: list[Any] = []
    failed_rows: list[dict[str, Any]] = []
    for event_id, aggregate_id, event_type, payload in deliveries:
        try:
            if event_type == "canvas.task":
                await redis.enqueue_job("run_canvas_task", str(payload["task_id"]))
            elif event_type == "canvas.cancel":
                await redis.enqueue_job("cancel_canvas_task", str(payload["task_id"]))
            elif event_type == "agent.resume":
                await redis.enqueue_job(
                    "resume_agent_run",
                    str(payload["run_id"]),
                    int(payload["generation"]),
                )
            else:
                await redis.enqueue_job(
                    "run_pipeline_task",
                    str(aggregate_id),
                    str(payload["task_name"]),
                    int(payload["version"]),
                )
        except Exception as exc:  # noqa: BLE001
            failed_rows.append(
                {
                    "_id": event_id,
                    "status": "pending",
                    "retry_count": 1,
                    "error_message": str(exc)[:2000],
                    "available_at": datetime.now(UTC),
                }
            )
            continue
        sent_ids.append(event_id)
        delivered += 1

    # Batch the bookkeeping writes so a full batch costs two round-trips
    # instead of two per event.
    if failed_rows:
        await session.execute(
            update(OutboxEvent)
            .where(OutboxEvent.id == bindparam("_id"))
            .values(
                status=bindparam("status"),
                retry_count=OutboxEvent.retry_count + bindparam("retry_count"),
                error_message=bindparam("error_message"),
                available_at=bindparam("available_at"),
            ),
            failed_rows,
        )
    if sent_ids:
        await session.execute(
            update(OutboxEvent)
            .where(OutboxEvent.id.in_(sent_ids))
            .values(status="sent", processed_at=datetime.now(UTC), error_message=None)
        )
    if failed_rows or sent_ids:
        await session.commit()
    return delivered
