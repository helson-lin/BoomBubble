"""Placeholder agents that succeed with empty outputs (skeleton only)."""

from __future__ import annotations

from boombuble.agents.base import AgentContext, AgentResult, BaseAgent
from boombuble.schemas.enums import TaskName


class StubAgent(BaseAgent):
    def __init__(self, name: str, task_name: TaskName) -> None:
        self.name = name
        self.task_name = task_name

    async def run(self, ctx: AgentContext) -> AgentResult:
        return AgentResult(
            success=True,
            output={
                "stub": True,
                "agent": self.name,
                "task": self.task_name.value,
                "message": "not implemented yet",
            },
        )


def build_stub_registry() -> dict[TaskName, BaseAgent]:
    mapping = {
        TaskName.VALIDATE_PRODUCT: ("product_validator", TaskName.VALIDATE_PRODUCT),
        TaskName.GENERATE_SCRIPT: ("script_agent", TaskName.GENERATE_SCRIPT),
        TaskName.COMPLIANCE_REVIEW: ("compliance_agent", TaskName.COMPLIANCE_REVIEW),
        TaskName.GENERATE_STORYBOARD: ("storyboard_agent", TaskName.GENERATE_STORYBOARD),
        TaskName.PROCESS_ASSETS: ("asset_agent", TaskName.PROCESS_ASSETS),
        TaskName.SYNTHESIZE_VOICE: ("voice_agent", TaskName.SYNTHESIZE_VOICE),
        TaskName.COMPOSE_VIDEO: ("render_agent", TaskName.COMPOSE_VIDEO),
        TaskName.QA_CHECK: ("qa_agent", TaskName.QA_CHECK),
        TaskName.GENERATE_VARIANTS: ("experiment_agent", TaskName.GENERATE_VARIANTS),
    }
    return {task: StubAgent(name, task) for task, (name, task) in mapping.items()}
