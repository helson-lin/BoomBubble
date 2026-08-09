import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from boombuble.agents.run_lifecycle import (
    build_agent_checkpoint,
    recover_stale_agent_resumes,
    runtime_status_to_run_status,
    schedule_agent_resumes_for_task,
)
from boombuble.db.models import OutboxEvent
from boombuble.outbox import dispatch_pending_events


@pytest.mark.parametrize(
    ("runtime_status", "wait_reason", "expected"),
    [
        ("complete", None, "completed"),
        ("waiting", "user_input", "waiting_user"),
        ("waiting", "approval", "waiting_user"),
        ("waiting", "task", "waiting_task"),
        ("limit", None, "limit_reached"),
        ("failed", None, "failed"),
        ("cancelled", None, "cancelled"),
    ],
)
def test_runtime_status_mapping_is_lossless(runtime_status, wait_reason, expected):
    assert runtime_status_to_run_status(runtime_status, wait_reason) == expected


def test_checkpoint_is_bounded_and_excludes_graph_or_media_payloads():
    checkpoint = build_agent_checkpoint(
        execution_mode="execute",
        wait_reason="task",
        turn_scope={
            "mutated_node_ids": [f"node-{index}" for index in range(80)],
            "run_node_ids": ["target"],
            "task_ids": ["task"],
            "free_graph": {"nodes": ["must-not-persist"]},
            "data_url": "data:image/png;base64,private",
        },
        pending_approval={
            "id": "approval",
            "operation": "media_cost",
            "target": "target",
            "token": "secret",
        },
    )

    assert checkpoint["schema_version"] == 1
    assert len(checkpoint["turn_scope"]["mutated_node_ids"]) == 50
    assert "free_graph" not in checkpoint["turn_scope"]
    assert "data_url" not in checkpoint["turn_scope"]
    assert checkpoint["pending_approval"]["token"] == "[redacted]"


async def test_task_completion_schedules_one_generation_and_duplicate_is_noop():
    run_id = uuid.uuid4()
    task_id = uuid.uuid4()
    run = SimpleNamespace(
        id=run_id,
        status="waiting_task",
        resume_generation=0,
        resume_requested_at=None,
        last_event_at=None,
    )
    dependency = SimpleNamespace(status="success")
    session = SimpleNamespace(
        scalars=AsyncMock(
            side_effect=[
                SimpleNamespace(all=lambda: [run_id]),
                SimpleNamespace(all=lambda: [dependency]),
                SimpleNamespace(all=lambda: [run_id]),
                SimpleNamespace(all=lambda: [dependency]),
            ]
        ),
        scalar=AsyncMock(side_effect=[run, None, run]),
        execute=AsyncMock(),
        add=MagicMock(),
    )

    first = await schedule_agent_resumes_for_task(session, task_id)
    second = await schedule_agent_resumes_for_task(session, task_id)

    assert first == [(run_id, 1)]
    assert second == []
    assert run.status == "resume_pending"
    assert run.resume_generation == 1
    event = session.add.call_args.args[0]
    assert isinstance(event, OutboxEvent)
    assert event.dedupe_key == f"agent.resume:{run_id}:1"


async def test_task_completion_replaces_unknown_estimate_with_known_settlement():
    run_id = uuid.uuid4()
    task_id = uuid.uuid4()
    run = SimpleNamespace(
        id=run_id,
        status="waiting_task",
        resume_generation=0,
        resume_requested_at=None,
        last_event_at=None,
        media_cost_unknown=True,
        media_settled_cost_cny=None,
        unknown_cost_sources=[
            "llm:provider/model",
            "media:provider_rate_or_settlement",
        ],
    )
    dependency = SimpleNamespace(
        id=task_id,
        status="success",
        kind="gen_image",
        output_json={"cost_cny": "1.250000"},
    )
    session = SimpleNamespace(
        scalars=AsyncMock(
            side_effect=[
                SimpleNamespace(all=lambda: [run_id]),
                SimpleNamespace(all=lambda: [dependency]),
            ]
        ),
        scalar=AsyncMock(side_effect=[run, None]),
        execute=AsyncMock(),
        add=MagicMock(),
    )

    scheduled = await schedule_agent_resumes_for_task(session, task_id)

    assert scheduled == [(run_id, 1)]
    assert str(run.media_settled_cost_cny) == "1.250000"
    assert run.media_cost_unknown is False
    assert run.unknown_cost_sources == ["llm:provider/model"]


async def test_bgm_without_settlement_remains_explicitly_unknown():
    run_id = uuid.uuid4()
    task_id = uuid.uuid4()
    run = SimpleNamespace(
        id=run_id,
        status="waiting_task",
        resume_generation=0,
        resume_requested_at=None,
        last_event_at=None,
        media_cost_unknown=True,
        media_settled_cost_cny=None,
        unknown_cost_sources=["media:provider_rate_or_settlement"],
    )
    dependency = SimpleNamespace(
        id=task_id,
        status="success",
        kind="bgm",
        output_json={},
    )
    session = SimpleNamespace(
        scalars=AsyncMock(
            side_effect=[
                SimpleNamespace(all=lambda: [run_id]),
                SimpleNamespace(all=lambda: [dependency]),
            ]
        ),
        scalar=AsyncMock(side_effect=[run, None]),
        execute=AsyncMock(),
        add=MagicMock(),
    )

    await schedule_agent_resumes_for_task(session, task_id)

    assert run.media_settled_cost_cny is None
    assert run.media_cost_unknown is True
    assert run.unknown_cost_sources == [f"media_task:{task_id}"]


async def test_agent_resume_outbox_dispatches_generation_to_worker():
    event = SimpleNamespace(
        id=uuid.uuid4(),
        aggregate_id=uuid.uuid4(),
        event_type="agent.resume",
        payload={"run_id": str(uuid.uuid4()), "generation": 4},
        status="pending",
        available_at=None,
        created_at=None,
    )
    session = SimpleNamespace(
        execute=AsyncMock(
            side_effect=[
                SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [event])),
                SimpleNamespace(),
                SimpleNamespace(),
            ]
        ),
        commit=AsyncMock(),
    )
    redis = SimpleNamespace(enqueue_job=AsyncMock())

    delivered = await dispatch_pending_events(session, redis)

    assert delivered == 1
    redis.enqueue_job.assert_awaited_once_with(
        "resume_agent_run",
        event.payload["run_id"],
        4,
    )


async def test_stale_resume_recovery_uses_a_new_fenced_generation():
    run_id = uuid.uuid4()
    run = SimpleNamespace(
        id=run_id,
        status="running",
        resume_generation=2,
        resume_requested_at=None,
        last_event_at=None,
    )
    session = SimpleNamespace(
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [run])),
        scalar=AsyncMock(return_value=None),
        execute=AsyncMock(),
        add=MagicMock(),
    )

    recovered = await recover_stale_agent_resumes(
        session,
        stale_before=datetime.now(UTC),
    )

    assert recovered == [(run_id, 3)]
    assert run.status == "resume_pending"
    assert run.resume_generation == 3
    event = session.add.call_args.args[0]
    assert event.dedupe_key == f"agent.resume:{run_id}:3"
