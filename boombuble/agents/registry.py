"""Agent registry: wired production capabilities + demo fallbacks."""

from __future__ import annotations

from boombuble.agents.asset_agent import VolcAssetAgent
from boombuble.agents.base import BaseAgent
from boombuble.agents.demo import build_demo_registry
from boombuble.agents.llm_agents import (
    LLMBreakdownAgent,
    LLMComplianceAgent,
    LLMScriptAgent,
    LLMStoryboardAgent,
)
from boombuble.agents.planner_agent import WorkflowPlannerAgent
from boombuble.agents.quality_agents import DeterministicQAAgent, VariantManifestAgent
from boombuble.agents.render_agent import VolcRenderAgent
from boombuble.agents.voice_agent import TencentVoiceAgent
from boombuble.schemas.enums import TaskName


def build_agent_registry() -> dict[TaskName, BaseAgent]:
    """MVP registry.

    - Script / Compliance / Storyboard → real LLM
    - Voice → 腾讯云 TTS（精品音色）
    - Asset → 火山 Seedream 生图
    - Render → 火山 Seedance 图生视频
    - QA → deterministic evidence checks
    - Variants → traceable existing-media manifests (no implicit generation)
    """
    agents = build_demo_registry()
    # Historical queued PLAN_WORKFLOW tasks can still finish after an upgrade,
    # but no public API creates or starts this task anymore.
    agents[TaskName.PLAN_WORKFLOW] = WorkflowPlannerAgent()
    agents[TaskName.GENERATE_SCRIPT] = LLMScriptAgent()
    agents[TaskName.COMPLIANCE_REVIEW] = LLMComplianceAgent()
    agents[TaskName.BREAKDOWN_SCRIPT] = LLMBreakdownAgent()
    agents[TaskName.GENERATE_STORYBOARD] = LLMStoryboardAgent()
    agents[TaskName.SYNTHESIZE_VOICE] = TencentVoiceAgent()
    agents[TaskName.PROCESS_ASSETS] = VolcAssetAgent()
    agents[TaskName.COMPOSE_VIDEO] = VolcRenderAgent()
    agents[TaskName.QA_CHECK] = DeterministicQAAgent()
    agents[TaskName.GENERATE_VARIANTS] = VariantManifestAgent()
    return agents
