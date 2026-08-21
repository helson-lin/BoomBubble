"""Batched hot-path optimizations: URI auth, outbox dispatch, session summaries."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from boombuble.api.authorization import ensure_uris_access
from boombuble.api.routes_jobs import _agent_session_summaries
from boombuble.outbox import dispatch_pending_events, record_task_dispatches


def _user(role: str = "user") -> SimpleNamespace:
    return SimpleNamespace(id=str(uuid.uuid4()), role=role)


def _result(rows: list) -> SimpleNamespace:
    return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))


def _rows(rows: list) -> SimpleNamespace:
    return SimpleNamespace(all=lambda: rows)


@pytest.mark.asyncio
async def test_ensure_uris_access_authorizes_assets_in_one_round_trip():
    uris = [f"s3://bucket/jobs/j/{i}.png" for i in range(5)]
    user = _user()
    session = SimpleNamespace(
        execute=AsyncMock(return_value=_result(list(uris))),
    )

    await ensure_uris_access(session, uris, user)

    assert session.execute.await_count == 1


@pytest.mark.asyncio
async def test_ensure_uris_access_falls_back_to_artifacts_in_second_query():
    private = ["s3://bucket/a.png", "s3://bucket/b.png"]
    artifact_uri = "s3://bucket/b.png"
    user = _user()
    session = SimpleNamespace(
        execute=AsyncMock(
            side_effect=[
                _result(["s3://bucket/a.png"]),
                _result([artifact_uri]),
            ]
        ),
    )

    await ensure_uris_access(session, private, user)

    assert session.execute.await_count == 2


@pytest.mark.asyncio
async def test_ensure_uris_access_rejects_unknown_private_uri():
    user = _user()
    session = SimpleNamespace(
        execute=AsyncMock(side_effect=[_result([]), _result([])]),
    )

    with pytest.raises(HTTPException) as exc_info:
        await ensure_uris_access(session, ["s3://bucket/missing.png"], user)

    assert exc_info.value.status_code == 404


def _outbox_event(event_type: str, payload: dict) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        aggregate_id=uuid.uuid4(),
        event_type=event_type,
        payload=payload,
        status="pending",
        available_at=None,
        created_at=None,
    )


@pytest.mark.asyncio
async def test_dispatch_pending_events_batches_bookkeeping_into_one_commit():
    events = [
        _outbox_event("pipeline.task", {"task_name": "a", "version": 1})
        for _ in range(3)
    ]
    session = SimpleNamespace(
        execute=AsyncMock(
            side_effect=[
                _result(list(events)),  # claim select ...for_update
                SimpleNamespace(),  # batched sent-update
            ]
        ),
        commit=AsyncMock(),
    )
    redis = SimpleNamespace(enqueue_job=AsyncMock())

    delivered = await dispatch_pending_events(session, redis)

    assert delivered == 3
    assert redis.enqueue_job.await_count == 3
    # One claim + ONE batched bookkeeping write instead of one per event.
    assert session.execute.await_count == 2
    # Claim commit + single final commit (previously one commit per event).
    assert session.commit.await_count == 2


@pytest.mark.asyncio
async def test_record_task_dispatches_uses_two_round_trips_total():
    job_id = uuid.uuid4()

    async def fake_execute(stmt, *args, **kwargs):
        compiled = str(stmt)
        if "INSERT" in compiled.upper():
            return SimpleNamespace()
        rows = [
            SimpleNamespace(
                dedupe_key=f"pipeline.task:{job_id}:b:1",
                status="pending",
                error_message=None,
                processed_at=None,
                available_at=datetime.now(UTC),
            ),
        ]
        return _result(rows)

    session = SimpleNamespace(
        execute=AsyncMock(side_effect=fake_execute),
        add=MagicMock(),
    )

    events = await record_task_dispatches(
        session, job_id, ["a", "b", "a", "c"], 1
    )

    # Two round-trips regardless of task count.
    assert session.execute.await_count == 2
    assert [e.dedupe_key for e in events] == [
        f"pipeline.task:{job_id}:{name}:1" for name in ("a", "b", "c")
    ]
    # "b" reused its existing row; "a"/"c" were materialized as new events.
    assert session.add.call_count == 2


@pytest.mark.asyncio
async def test_agent_session_summaries_bounded_queries_and_ordering():
    cid1, cid2 = uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)
    conversations = [
        SimpleNamespace(id=cid1, created_at=now, updated_at=now),
        SimpleNamespace(id=cid2, created_at=now, updated_at=now),
    ]
    session = SimpleNamespace(
        execute=AsyncMock(
            side_effect=[
                _rows([(cid1, 3), (cid2, 1)]),
                _rows([(cid1, "第一句话")]),
                _rows([(cid1, "最后回复"), (cid2, "只有一条")]),
            ]
        )
    )

    summaries = await _agent_session_summaries(session, conversations)

    assert session.execute.await_count == 3
    assert [s.id for s in summaries] == [str(cid1), str(cid2)]
    assert summaries[0].title.startswith("第一句话")
    assert summaries[0].preview == "最后回复"
    assert summaries[0].message_count == 3
    assert summaries[1].title == "新会话"
    assert summaries[1].preview == "只有一条"
    assert summaries[1].message_count == 1
