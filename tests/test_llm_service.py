from collections.abc import Sequence

import pytest

from boombuble.agents.react_agent import ReactDecision
from boombuble.llm.base import ChatMessage, LLMResponse
from boombuble.llm.service import chat_plain_text, chat_structured


class _FakeLLM:
    provider = "test"

    def __init__(self, contents: Sequence[str], usage: dict | None = None):
        self.contents = list(contents)
        self.usage = usage
        self.messages: list[list[ChatMessage]] = []

    async def chat(self, messages, **_kwargs):  # type: ignore[no-untyped-def]
        self.messages.append(list(messages))
        content = self.contents.pop(0)
        return LLMResponse(
            content=content,
            model="test-model",
            provider=self.provider,
            usage=dict(self.usage or {}),
        )


@pytest.mark.asyncio
async def test_chat_structured_repair_prompt_uses_requested_schema():
    llm = _FakeLLM(
        [
            '{"risk_level":"low","is_compliant":true}',
            '{"action":"respond","summary":"完成","message":"已完成"}',
        ]
    )

    result, _meta = await chat_structured(
        system="你是画布 Agent。",
        user="请完成当前任务。",
        schema=ReactDecision,
        client=llm,  # type: ignore[arg-type]
        max_retries=1,
    )

    assert result.action == "respond"
    assert len(llm.messages) == 2
    repair = llm.messages[1][-1].content
    assert "schema=ReactDecision" in repair
    assert "action=tool|ask|respond" in repair
    assert "必填字段: risk_level" not in repair
    assert "approved_script" not in repair


@pytest.mark.asyncio
async def test_chat_structured_initial_prompt_names_requested_schema():
    llm = _FakeLLM(
        ['{"action":"ask","message":"需要确认","options":["继续"]}']
    )

    result, _meta = await chat_structured(
        system="你是画布 Agent。",
        user="请询问必要信息。",
        schema=ReactDecision,
        client=llm,  # type: ignore[arg-type]
        max_retries=0,
    )

    assert result.action == "ask"
    system_prompt = llm.messages[0][0].content
    assert "当前任务只要求 schema=ReactDecision" in system_prompt
    assert "action=tool|ask|respond" in system_prompt


@pytest.mark.asyncio
async def test_chat_structured_distinguishes_missing_usage_from_zero():
    missing = _FakeLLM(
        ['{"action":"respond","summary":"ok","message":"done"}'],
        usage={},
    )
    _result, meta = await chat_structured(
        system="sys",
        user="user",
        schema=ReactDecision,
        client=missing,  # type: ignore[arg-type]
        max_retries=0,
    )
    assert meta["usage_present"] is False
    assert meta["usage"] == {}

    zero = _FakeLLM(
        ['{"action":"respond","summary":"ok","message":"done"}'],
        usage={"prompt_tokens": 0, "completion_tokens": 0},
    )
    _result2, meta2 = await chat_structured(
        system="sys",
        user="user",
        schema=ReactDecision,
        client=zero,  # type: ignore[arg-type]
        max_retries=0,
    )
    assert meta2["usage_present"] is True
    assert meta2["usage"]["prompt_tokens"] == 0
    assert meta2["usage"]["completion_tokens"] == 0
    assert meta2["usage"]["input_tokens"] == 0
    assert meta2["usage"]["output_tokens"] == 0


@pytest.mark.asyncio
async def test_chat_plain_text_strips_think_blocks_from_node_copy():
    llm = _FakeLLM(
        ["<think>内部推理</think>\n第一场：清晨的巷口。"]
    )

    text, _meta = await chat_plain_text(
        system="只输出最终文本。",
        user="写一场戏。",
        client=llm,  # type: ignore[arg-type]
        max_retries=0,
    )

    assert text == "第一场：清晨的巷口。"
    assert "内部推理" not in text
    assert "<think>" not in text


@pytest.mark.asyncio
async def test_chat_plain_text_returns_model_copy_without_schema_wrapping():
    llm = _FakeLLM(["第一场：清晨的巷口。"])

    text, meta = await chat_plain_text(
        system="只输出最终文本。",
        user="写一场戏。",
        client=llm,  # type: ignore[arg-type]
        model="minimax-m2.1",
        max_retries=0,
    )

    assert text == "第一场：清晨的巷口。"
    assert meta["provider"] == "test"
    assert llm.messages[0][0].content == "只输出最终文本。"
    assert "schema=" not in llm.messages[0][0].content


@pytest.mark.asyncio
async def test_chat_plain_text_attaches_image_urls_for_vision_models():
    llm = _FakeLLM(["根据参考图写旁白。"])
    llm.supports_multimodal = True

    await chat_plain_text(
        system="只输出最终文本。",
        user="根据附图写一句。",
        client=llm,  # type: ignore[arg-type]
        image_urls=["https://cdn.example/ref.png"],
        max_retries=0,
    )

    content = llm.messages[0][1].content
    assert isinstance(content, list)
    assert content[0] == {"type": "text", "text": "根据附图写一句。"}
    assert content[1]["image_url"]["url"] == "https://cdn.example/ref.png"
