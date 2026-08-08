import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from boombuble.api import routes_jobs
from boombuble.schemas.api import AgentMessageRequest


def _user():
    return SimpleNamespace(id=str(uuid.uuid4()), role="owner")


@pytest.mark.parametrize("work_mode", ["agent", "free"])
async def test_agent_stream_reuses_canvas_projects(monkeypatch, work_mode):
    authorize = AsyncMock(return_value=SimpleNamespace(meta={"work_mode": work_mode}))
    monkeypatch.setattr(routes_jobs, "get_authorized_job", authorize)
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())

    response = await routes_jobs.stream_agent_message(
        str(uuid.uuid4()),
        AgentMessageRequest(message="继续处理当前画布"),
        SimpleNamespace(),
        object(),
        _user(),
    )

    assert isinstance(response, StreamingResponse)
    assert authorize.await_args.kwargs["write"] is True
    await response.body_iterator.aclose()


@pytest.mark.parametrize("meta", [{"work_mode": "pipeline"}, {}])
async def test_agent_stream_rejects_non_canvas_projects(monkeypatch, meta):
    monkeypatch.setattr(
        routes_jobs,
        "get_authorized_job",
        AsyncMock(return_value=SimpleNamespace(meta=meta)),
    )
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())

    with pytest.raises(HTTPException) as caught:
        await routes_jobs.stream_agent_message(
            str(uuid.uuid4()),
            AgentMessageRequest(message="继续处理当前画布"),
            SimpleNamespace(),
            object(),
            _user(),
        )

    assert caught.value.status_code == 400
    assert caught.value.detail == "job is not canvas mode"


async def test_legacy_planner_message_stays_agent_only(monkeypatch):
    monkeypatch.setattr(
        routes_jobs,
        "get_authorized_job",
        AsyncMock(return_value=SimpleNamespace(meta={"work_mode": "free"})),
    )

    with pytest.raises(HTTPException) as caught:
        await routes_jobs.send_agent_message(
            str(uuid.uuid4()),
            AgentMessageRequest(message="继续处理当前画布"),
            object(),
            _user(),
        )

    assert caught.value.status_code == 400
    assert caught.value.detail == "job is not an agent project"
