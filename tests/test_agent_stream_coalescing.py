"""SSE delta coalescing for the Agent stream."""

from __future__ import annotations

import time

import pytest

from boombuble.api.routes_jobs import (
    AGENT_STREAM_DELTA_INTERVAL_SECONDS,
    _coalesce_agent_deltas,
)


def _delta(text: str) -> dict:
    return {"type": "message.delta", "delta": text}


async def _collect(events):
    return [event async for event in _coalesce_agent_deltas(_iter(events))]


async def _iter(events):
    for event in events:
        yield event


@pytest.mark.asyncio
async def test_deltas_merge_into_time_bounded_frames():
    events = [_delta("你"), _delta("好"), {"type": "message.done", "message": "你好"}]

    out = await _collect(events)

    # Text is preserved exactly; the burst coalesces into fewer frames than
    # events (the first flushes immediately for latency, the rest merge).
    deltas = [e for e in out if e["type"] == "message.delta"]
    assert len(deltas) < len(events)
    assert "".join(e["delta"] for e in deltas) == "你好"
    # Ordering preserved: pending buffer flushes before the done event.
    assert out[-1] == {"type": "message.done", "message": "你好"}


@pytest.mark.asyncio
async def test_slow_deltas_are_not_delayed():
    events = [_delta("a")]
    start = time.monotonic()
    out = await _collect(events)
    elapsed = time.monotonic() - start

    assert [e["delta"] for e in out if e["type"] == "message.delta"] == ["a"]
    # No artificial sleep: a lone delta flushes immediately (well under the
    # old per-event 35 ms pacing).
    assert elapsed < AGENT_STREAM_DELTA_INTERVAL_SECONDS


@pytest.mark.asyncio
async def test_non_delta_events_flush_pending_text_first():
    events = [
        _delta("部分"),
        {"type": "tool.call", "tool": "canvas_run_node"},
        _delta("继续"),
        _delta("文本"),
        {"type": "message.done", "message": "部分继续文本"},
    ]

    out = await _collect(events)

    types = [e["type"] for e in out]
    assert types == [
        "message.delta",
        "tool.call",
        "message.delta",
        "message.done",
    ]
    assert out[0]["delta"] == "部分"
    assert out[2]["delta"] == "继续文本"


@pytest.mark.asyncio
async def test_trailing_delta_is_flushed_at_stream_end():
    events = [{"type": "message.start"}, _delta("结尾")]

    out = await _collect(events)

    assert out[-1] == {"type": "message.delta", "delta": "结尾"}
