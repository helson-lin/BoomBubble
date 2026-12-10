from typing import get_args

from boombuble.agents import react_agent
from boombuble.agents.capabilities import (
    CAPABILITIES,
    CAPABILITY_BY_ID,
    CAPABILITY_BY_TOOL,
    execution_mode_contract,
    tool_allowed_in_mode,
)
from boombuble.orchestrator.canvas_ports import EXECUTABLE_NODE_KINDS


def test_capability_registry_has_stable_unique_business_and_tool_ids():
    assert len(CAPABILITY_BY_ID) == len(CAPABILITIES)
    assert len(CAPABILITY_BY_TOOL) == len(CAPABILITIES)
    assert set(CAPABILITY_BY_TOOL) == set(react_agent._TOOL_INPUT_MODELS)
    assert set(CAPABILITY_BY_TOOL) == set(react_agent.TOOL_LABELS)


def test_execution_policy_uses_capability_effect_not_language_keywords():
    assert tool_allowed_in_mode("canvas_query", "analyze") is True
    assert tool_allowed_in_mode("canvas_inspect_media", "draft") is True
    assert tool_allowed_in_mode("canvas_add_node", "analyze") is False
    assert tool_allowed_in_mode("canvas_run_node", "draft") is False
    assert tool_allowed_in_mode("canvas_run_node", "execute") is True


def test_execution_modes_have_distinct_stable_output_contracts():
    analyze = execution_mode_contract("analyze")
    draft = execution_mode_contract("draft")
    execute = execution_mode_contract("execute")

    assert analyze["deliverable"] == "analysis_or_recommendation"
    assert draft["deliverable"] == "complete_text_draft"
    assert execute["deliverable"] == "requested_result"
    assert analyze["canvas_side_effect"] == draft["canvas_side_effect"] == "none"
    assert execute["canvas_side_effect"] == "requested_scope_only"
    assert analyze["allowed_effects"] == draft["allowed_effects"] == ["read"]
    assert execute["allowed_effects"] == ["read", "mutate", "execute"]


def test_unknown_execution_mode_fails_closed_to_analyze_contract():
    assert execution_mode_contract("unexpected") == execution_mode_contract("analyze")


def test_agent_node_kind_contract_matches_canonical_canvas_registry():
    assert set(get_args(react_agent.CanvasNodeKind)) == set(EXECUTABLE_NODE_KINDS)
