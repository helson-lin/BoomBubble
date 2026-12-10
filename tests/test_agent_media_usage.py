import uuid
from types import SimpleNamespace

import pytest

from boombuble.agents.media_usage import (
    MEDIA_RESERVATION_KEY,
    AgentMediaLedger,
    AgentMediaReservation,
    aggregate_agent_media_usage,
)


def _media_task(
    *,
    status: str,
    estimate: float = 3.5,
    outputs: int = 2,
    estimate_unknown: bool = False,
    actual: float | None = None,
    provider_invoked: bool | None = None,
    started: bool = True,
):
    output_json = {}
    if actual is not None:
        output_json["cost_cny"] = actual
    if provider_invoked is not None:
        output_json["provider_invoked"] = provider_invoked
    return SimpleNamespace(
        id=uuid.uuid4(),
        kind="gen_image",
        status=status,
        started_at=object() if started else None,
        input_json={
            "variant_count": outputs,
            MEDIA_RESERVATION_KEY: AgentMediaReservation(
                outputs=outputs,
                estimated_cost_cny=estimate,
                cost_unknown=estimate_unknown,
                rate_snapshot={"provider": "test", "unit": "image"},
            ).to_payload(),
        },
        output_json=output_json,
    )


@pytest.mark.parametrize(
    (
        "task",
        "known",
        "estimated",
        "settled",
        "unknown",
        "task_count",
        "output_count",
    ),
    [
        (_media_task(status="pending"), 3.5, 3.5, None, False, 1, 2),
        (
            _media_task(status="running", estimate=0, estimate_unknown=True),
            0,
            0,
            None,
            True,
            1,
            2,
        ),
        (_media_task(status="cached"), 0, 3.5, 0, False, 0, 0),
        (_media_task(status="skipped"), 0, 3.5, 0, False, 0, 0),
        (
            _media_task(status="cancelled", started=False),
            0,
            3.5,
            0,
            False,
            0,
            0,
        ),
        (_media_task(status="success", actual=1.25), 1.25, 3.5, 1.25, False, 1, 2),
        (_media_task(status="success", actual=5), 5, 3.5, 5, False, 1, 2),
        (_media_task(status="success", actual=0), 0, 3.5, 0, False, 1, 2),
        (_media_task(status="failed"), 3.5, 3.5, None, True, 1, 2),
        (
            _media_task(status="failed", provider_invoked=False),
            0,
            3.5,
            0,
            False,
            0,
            0,
        ),
    ],
)
def test_task_evidence_rebuilds_agent_media_usage(
    task,
    known,
    estimated,
    settled,
    unknown,
    task_count,
    output_count,
):
    snapshot = aggregate_agent_media_usage([task])

    assert snapshot.known_cost_cny == known
    assert snapshot.estimated_cost_cny == estimated
    assert snapshot.settled_cost_cny == settled
    assert snapshot.cost_unknown is unknown
    assert snapshot.task_count == task_count
    assert snapshot.output_count == output_count
    assert bool(snapshot.unknown_task_sources) is unknown
    assert snapshot.rate_snapshots == ({"provider": "test", "unit": "image"},)


def test_runtime_ledger_replaces_estimate_with_actual_before_next_approval():
    task = _media_task(status="success", estimate=3.5, actual=1.25)
    reservation = AgentMediaReservation.from_payload(
        task.input_json[MEDIA_RESERVATION_KEY]
    )
    ledger = AgentMediaLedger()
    ledger.reserve(str(task.id), reservation)

    assert ledger.known_cost_cny == 3.5
    ledger.settle(str(task.id), status=task.status, task=task)

    assert ledger.known_cost_cny == 1.25
    assert ledger.estimated_cost_cny == 3.5
    assert ledger.settled_cost_cny == 1.25
    assert ledger.cost_unknown is False


@pytest.mark.parametrize("status", ["cached", "skipped", "cancelled"])
def test_runtime_ledger_releases_zero_cost_terminal_reservation(status):
    task = _media_task(status=status, started=status != "cancelled")
    reservation = AgentMediaReservation.from_payload(
        task.input_json[MEDIA_RESERVATION_KEY]
    )
    ledger = AgentMediaLedger()
    ledger.reserve(str(task.id), reservation)

    ledger.settle(str(task.id), status=task.status, task=task)

    assert ledger.known_cost_cny == 0
    assert ledger.estimated_cost_cny == 3.5
    assert ledger.settled_cost_cny == 0
    assert ledger.task_count == 0
    assert ledger.output_count == 0
    assert ledger.cost_unknown is False
