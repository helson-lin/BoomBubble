import uuid
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock

import pytest
from fastapi import HTTPException

from boombuble.api import routes_jobs
from boombuble.schemas.api import TextNodeLlmChatRequest


def _user():
    return SimpleNamespace(id=str(uuid.uuid4()), role="owner")


def _job():
    return SimpleNamespace(
        meta={"work_mode": "free"},
        project_id=uuid.uuid4(),
    )


@pytest.mark.asyncio
async def test_text_node_llm_chat_uses_standalone_llm_not_agent(monkeypatch):
    node_id = "text-1"
    job = _job()
    session = SimpleNamespace()
    chat = AsyncMock(
        return_value=("独立生成的剧本", {"provider": "minimax", "model": "MiniMax-M2.1"})
    )
    skill = AsyncMock()
    stream = AsyncMock()
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(
        routes_jobs.CanvasService,
        "get_graph",
        AsyncMock(return_value={"nodes": [{"id": node_id, "kind": "text"}]}),
    )
    monkeypatch.setattr(
        routes_jobs,
        "validate_llm_selection",
        lambda provider, model: (provider, model),
    )
    monkeypatch.setattr(
        "boombuble.llm.factory.get_llm_client",
        lambda provider: SimpleNamespace(provider=provider),
    )
    monkeypatch.setattr("boombuble.llm.service.chat_plain_text", chat)
    monkeypatch.setattr(routes_jobs, "_resolve_conversation_skill", skill)
    monkeypatch.setattr(routes_jobs, "stream_agent_message", stream)

    result = await routes_jobs.chat_text_node_llm(
        str(uuid.uuid4()),
        node_id,
        TextNodeLlmChatRequest(
            message="帮我生成一个剧本",
            current_text="",
            llm_provider="minimax",
            llm_model="MiniMax-M2.1",
        ),
        SimpleNamespace(base_url="http://testserver/"),
        session,
        _user(),
    )

    assert result.text == "独立生成的剧本"
    assert result.provider == "minimax"
    assert result.model == "MiniMax-M2.1"
    chat.assert_awaited_once()
    skill.assert_not_called()
    stream.assert_not_called()
    user_prompt = chat.await_args.kwargs["user"]
    assert "帮我生成一个剧本" in user_prompt
    assert "Agent" not in chat.await_args.kwargs["system"]


@pytest.mark.asyncio
async def test_text_node_llm_chat_authorizes_attachments_and_rejects_non_text(
    monkeypatch,
):
    job = _job()
    session = SimpleNamespace()
    authorize = AsyncMock()
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))
    monkeypatch.setattr(routes_jobs, "refresh_provider_overrides", AsyncMock())
    monkeypatch.setattr(routes_jobs, "ensure_uris_access", authorize)
    monkeypatch.setattr(
        routes_jobs.CanvasService,
        "get_graph",
        AsyncMock(return_value={"nodes": [{"id": "image-1", "kind": "gen_image"}]}),
    )

    with pytest.raises(HTTPException) as rejected:
        await routes_jobs.chat_text_node_llm(
            str(uuid.uuid4()),
            "image-1",
            TextNodeLlmChatRequest(
                message="写旁白",
                llm_provider="minimax",
                llm_model="MiniMax-M2.1",
                reference_images=["file:///uploads/ref.png"],
            ),
            SimpleNamespace(base_url="http://testserver/"),
            session,
            _user(),
        )

    assert rejected.value.status_code == 400
    authorize.assert_not_awaited()
    monkeypatch.setattr(
        routes_jobs.CanvasService,
        "get_graph",
        AsyncMock(return_value={"nodes": [{"id": "text-1", "kind": "text"}]}),
    )
    monkeypatch.setattr(
        routes_jobs,
        "validate_llm_selection",
        lambda provider, model: (provider, model),
    )
    monkeypatch.setattr(
        "boombuble.llm.factory.get_llm_client",
        lambda provider: SimpleNamespace(provider=provider),
    )
    monkeypatch.setattr(
        "boombuble.llm.service.chat_plain_text",
        AsyncMock(return_value=("旁白", {"provider": "minimax", "model": "MiniMax-M2.1"})),
    )
    monkeypatch.setattr(
        "boombuble.agents.attachment_context.load_attachment_context",
        AsyncMock(return_value=[]),
    )

    await routes_jobs.chat_text_node_llm(
        str(uuid.uuid4()),
        "text-1",
        TextNodeLlmChatRequest(
            message="写旁白",
            llm_provider="minimax",
            llm_model="MiniMax-M2.1",
            reference_images=["file:///uploads/ref.png"],
            attachments=[
                {
                    "uri": "file:///uploads/brief.md",
                    "name": "brief.md",
                    "mime_type": "text/markdown",
                }
            ],
        ),
        SimpleNamespace(base_url="http://testserver/"),
        session,
        _user(),
    )
    authorize.assert_awaited_once_with(
        session,
        ["file:///uploads/ref.png", "file:///uploads/brief.md"],
        ANY,
    )
