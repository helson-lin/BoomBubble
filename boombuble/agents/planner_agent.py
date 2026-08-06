"""General-purpose Agent router: choose a direct action, clarification, or plan."""

from __future__ import annotations

import json
from typing import Any

from boombuble.agents.base import AgentContext, AgentResult, BaseAgent
from boombuble.agents.demo import _artifact, _put_json
from boombuble.config import get_settings
from boombuble.llm.service import chat_structured, is_transient_llm_error
from boombuble.prompts.templates import (
    PLANNER_SYSTEM,
    PLANNER_USER,
    PROMPT_DESIGN_SYSTEM,
    PROMPT_DESIGN_USER,
)
from boombuble.schemas.enums import ArtifactType
from boombuble.schemas.planning import (
    PromptDesignTurn,
    WorkflowPlan,
    default_general_workflow_plan,
    default_workflow_plan,
    normalize_workflow_plan,
)


class WorkflowPlannerAgent(BaseAgent):
    name = "workflow_planner"

    async def run(self, ctx: AgentContext) -> AgentResult:
        settings = get_settings()
        brief = ctx.product_brief or {}
        tts_enabled = bool(ctx.input_data.get("tts_enabled"))
        variant_count = int(ctx.input_data.get("variant_count") or 1)
        agent_message = str(ctx.input_data.get("agent_message") or "")
        conversation = ctx.input_data.get("agent_messages") or []
        job_meta = ctx.input_data.get("job_meta") or {}
        prompt_design = _is_prompt_design_request(conversation, job_meta)
        user = PLANNER_USER.format(
            platform=brief.get("platform") or "（未指定）",
            duration_sec=brief.get("duration_sec") or settings.default_duration_sec,
            variant_count=variant_count,
            tts_enabled="是" if tts_enabled else "否",
            agent_message=agent_message or "（未提供）",
            conversation=json.dumps(conversation, ensure_ascii=False, indent=2),
            product_json=json.dumps(brief, ensure_ascii=False, indent=2),
        )

        planner_source = "llm"
        planner_meta: dict[str, Any] = {}
        try:
            if prompt_design:
                prompt_user = PROMPT_DESIGN_USER.format(
                    conversation=json.dumps(
                        conversation, ensure_ascii=False, indent=2
                    ),
                    project_json=json.dumps(brief, ensure_ascii=False, indent=2),
                )
                turn, planner_meta = await chat_structured(
                    system=PROMPT_DESIGN_SYSTEM,
                    user=prompt_user,
                    schema=PromptDesignTurn,
                    max_retries=1,
                )
                plan = _prompt_design_plan(turn)
                planner_source = "llm:prompt_design"
            else:
                proposed, planner_meta = await chat_structured(
                    system=PLANNER_SYSTEM,
                    user=user,
                    schema=WorkflowPlan,
                    max_retries=1,
                )
                plan = normalize_workflow_plan(
                    proposed,
                    tts_enabled=tts_enabled,
                    variant_count=variant_count,
                )
        except Exception as exc:  # noqa: BLE001
            # A planner outage should preserve the user's intent and never
            # silently turn a generic request into a product-video job.
            planner_source = "fallback"
            if prompt_design:
                plan = _prompt_design_plan(PromptDesignTurn())
            elif _looks_like_product_video_request(agent_message, brief):
                plan = default_workflow_plan(
                    tts_enabled=tts_enabled,
                    variant_count=variant_count,
                )
            else:
                plan = default_general_workflow_plan(agent_message[:160])
            planner_meta = {"error": str(exc), "transient": is_transient_llm_error(exc)}

        plan_dict = plan.model_dump(mode="json")
        plan_dict["planner"] = planner_source
        if planner_meta.get("model"):
            plan_dict["model"] = planner_meta["model"]
        uri = await _put_json(ctx, "workflow_plan.json", plan_dict)
        node_names = [node.task_name for node in plan.nodes]
        if plan.needs_input:
            message = (
                f"我已理解你的目标：{plan.goal_summary or '正在确认任务方向'}。"
                f"还需要你确认 {len(plan.clarifying_questions)} 项关键信息。"
            )
        elif plan.interaction_mode == "respond":
            message = plan.response_text.strip() or (
                f"我已完成分析：{plan.goal_summary or '当前请求不需要创建执行节点'}。"
            )
        elif plan.interaction_mode == "direct":
            message = f"目标已确认，Agent 将直接处理：{plan.goal_summary or '当前任务'}。"
        elif plan.intent_type in {
            "product_video",
            "video_marketing",
            "marketing_video",
            "short_video",
        }:
            message = f"这是一个多阶段视频任务，Agent 已安排 {len(node_names)} 项能力。"
        else:
            message = f"任务需要分步完成，Agent 已安排 {len(node_names)} 项能力。"

        return AgentResult(
            success=True,
            output={
                "stage": "plan_workflow",
                "message": message,
                "plan": plan.model_dump(mode="json"),
                "planner": planner_source,
                "llm": planner_meta,
            },
            artifacts=[
                _artifact(
                    ArtifactType.WORKFLOW_PLAN.value,
                    uri,
                    summary=f"Agent 决策 · {plan.interaction_mode} · {len(node_names)} 项能力",
                    preview={
                        "nodes": node_names,
                        "planner": planner_source,
                        "needs_input": plan.needs_input,
                        "interaction_mode": plan.interaction_mode,
                    },
                )
            ],
        )


def _looks_like_product_video_request(message: str, brief: dict[str, Any]) -> bool:
    """Only select the marketing pipeline when product intent is explicit."""

    text = f"{message} {json.dumps(brief, ensure_ascii=False)}".lower()
    has_product_brief = any(
        bool(brief.get(field))
        for field in ("product_name", "selling_points", "pain_points", "promo")
    )
    has_video_intent = any(marker in text for marker in ("视频", "短片", "分镜"))
    has_marketing_intent = any(
        marker in text
        for marker in ("商品", "产品营销", "营销视频", "带货", "电商", "卖点", "促销")
    )
    return has_marketing_intent or (has_product_brief and has_video_intent)


def _prompt_design_plan(turn: PromptDesignTurn) -> WorkflowPlan:
    question = turn.question.strip()
    final_prompt = turn.final_prompt.strip()
    if turn.needs_input and question:
        return normalize_workflow_plan(
            WorkflowPlan(
                interaction_mode="clarify",
                intent_type="prompt_design",
                goal_summary=turn.goal_summary.strip(),
                needs_input=True,
                clarifying_questions=[question],
                clarifying_options=turn.options,
                rationale="逐问收集提示词的关键约束。",
                nodes=[],
            )
        )
    if final_prompt:
        return normalize_workflow_plan(
            WorkflowPlan(
                interaction_mode="respond",
                intent_type="prompt_design",
                goal_summary=turn.goal_summary.strip(),
                response_text=final_prompt,
                rationale="直接交付综合整理后的提示词文本。",
                nodes=[],
            )
        )
    return normalize_workflow_plan(
        WorkflowPlan(
            interaction_mode="clarify",
            intent_type="prompt_design",
            goal_summary=turn.goal_summary.strip(),
            needs_input=True,
            clarifying_questions=["这个提示词主要用于生成图片还是视频？"],
            clarifying_options=["生成图片", "生成视频"],
            rationale="先确认提示词使用的媒体类型。",
            nodes=[],
        )
    )


def _is_prompt_design_request(
    conversation: list[Any], job_meta: dict[str, Any]
) -> bool:
    user_messages = [
        str(item.get("content") or "").strip()
        for item in conversation
        if isinstance(item, dict)
        and item.get("role") == "user"
        and item.get("content")
    ]
    if not user_messages:
        return False
    first = user_messages[0].lower()
    prompt_goal = ("提示词" in first or "prompt" in first) and any(
        marker in first for marker in ("设计", "写", "优化", "改写", "输出", "生成", "帮我")
    )
    if not prompt_goal:
        return False

    # Once a prompt has been delivered, an explicit new execution command may
    # start a media action instead of reopening the interview.
    current = user_messages[-1]
    completed = (
        job_meta.get("agent_intent") == "prompt_design"
        and job_meta.get("agent_interaction") == "respond"
    )
    explicit_execution = any(
        marker in current
        for marker in ("现在生成", "开始生成", "直接生成", "用这个提示词生成", "执行生图")
    )
    return not (completed and explicit_execution)
