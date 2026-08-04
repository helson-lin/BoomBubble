"""General-purpose Planner Agent: understand intent, clarify, then plan."""

from __future__ import annotations

import json
from typing import Any

from boombuble.agents.base import AgentContext, AgentResult, BaseAgent
from boombuble.agents.demo import _artifact, _put_json
from boombuble.config import get_settings
from boombuble.llm.service import chat_structured, is_transient_llm_error
from boombuble.prompts.templates import PLANNER_SYSTEM, PLANNER_USER
from boombuble.schemas.enums import ArtifactType
from boombuble.schemas.planning import (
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
            if _looks_like_video_request(agent_message, brief):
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
                f"还需要补充 {len(plan.clarifying_questions)} 项信息。"
            )
        elif plan.intent_type in {"product_video", "video_marketing", "marketing_video", "short_video"}:
            message = f"已识别为商品视频任务，Agent 规划了 {len(node_names)} 个节点。"
        else:
            message = f"已识别为 {plan.intent_type or '通用'} 任务，Agent 设计了 {len(node_names)} 个步骤。"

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
                    summary=f"Agent 规划 · {plan.intent_type} · {len(node_names)} 步",
                    preview={
                        "nodes": node_names,
                        "planner": planner_source,
                        "needs_input": plan.needs_input,
                    },
                )
            ],
        )


def _looks_like_video_request(message: str, brief: dict[str, Any]) -> bool:
    text = f"{message} {json.dumps(brief, ensure_ascii=False)}".lower()
    return any(
        marker in text
        for marker in (
            "视频",
            "短片",
            "分镜",
            "抖音",
            "seedance",
            "seedream",
            "商品营销",
        )
    )
