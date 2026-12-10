"""Stable business capability IDs mapped to replaceable Agent tool names."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Effect = Literal["read", "mutate", "execute"]
ExecutionMode = Literal["analyze", "draft", "execute"]


@dataclass(frozen=True)
class AgentCapability:
    id: str
    tool_name: str
    label: str
    effect: Effect


CAPABILITIES: tuple[AgentCapability, ...] = (
    AgentCapability("canvas.graph.initialize", "canvas_init", "初始化画布", "mutate"),
    AgentCapability("canvas.graph.patch", "canvas_patch", "批量编辑画布", "mutate"),
    AgentCapability("canvas.node.create", "canvas_add_node", "添加节点", "mutate"),
    AgentCapability("canvas.node.update", "canvas_update_node", "更新节点", "mutate"),
    AgentCapability("canvas.edge.connect", "canvas_connect", "连线", "mutate"),
    AgentCapability("canvas.node.delete", "canvas_delete_node", "删除节点", "mutate"),
    AgentCapability("canvas.edge.disconnect", "canvas_disconnect", "删除连线", "mutate"),
    AgentCapability(
        "canvas.revision.restore", "canvas_restore_version", "恢复画布版本", "mutate"
    ),
    AgentCapability("canvas.node.execute", "canvas_run_node", "执行节点", "execute"),
    AgentCapability("canvas.graph.inspect", "canvas_query", "查询画布/状态", "read"),
    AgentCapability("canvas.media.inspect", "canvas_inspect_media", "检查媒体结果", "read"),
)

CAPABILITY_BY_TOOL = {capability.tool_name: capability for capability in CAPABILITIES}
CAPABILITY_BY_ID = {capability.id: capability for capability in CAPABILITIES}


def tool_effect(tool_name: str) -> Effect | None:
    capability = CAPABILITY_BY_TOOL.get(tool_name)
    return capability.effect if capability else None


def tool_allowed_in_mode(tool_name: str, mode: str) -> bool:
    effect = tool_effect(tool_name)
    return effect == "read" or (effect in {"mutate", "execute"} and mode == "execute")


def execution_mode_contract(mode: str) -> dict[str, object]:
    """Return the stable, user-visible maximum effect for one Agent turn."""

    if mode == "draft":
        return {
            "mode": "draft",
            "allowed_effects": ["read"],
            "deliverable": "complete_text_draft",
            "canvas_side_effect": "none",
            "instruction": (
                "可以在回复中交付完整的文本草稿、脚本、提示词或结构化方案；"
                "不得创建、修改、连接或运行画布节点，也不得声称已生成媒体。"
            ),
        }
    if mode == "execute":
        return {
            "mode": "execute",
            "allowed_effects": ["read", "mutate", "execute"],
            "deliverable": "requested_result",
            "canvas_side_effect": "requested_scope_only",
            "instruction": (
                "可以在用户目标与审批范围内修改画布并运行节点；"
                "必须以真实工具结果为准，不得扩大目标或假装任务已完成。"
            ),
        }
    return {
        "mode": "analyze",
        "allowed_effects": ["read"],
        "deliverable": "analysis_or_recommendation",
        "canvas_side_effect": "none",
        "instruction": (
            "只解释、评估、诊断或提出建议；可以给简短示例，但不得把请求包装成"
            "完整成稿，不得创建、修改、连接或运行画布节点，也不得声称已生成媒体。"
        ),
    }
