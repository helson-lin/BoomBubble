"""P2-D LLM usage semantics, rates and joint cost projection."""

from __future__ import annotations

import uuid

from boombuble.agents.llm_budget import (
    LlmCostLedger,
    LlmRate,
    estimate_llm_cost_cny,
    estimate_next_llm_step,
    parse_usage_delta,
    project_joint_cost,
    requires_cost_confirmation,
    resolve_llm_rate,
)


def test_usage_missing_vs_real_zero():
    missing = parse_usage_delta({"usage": {}, "usage_present": False})
    assert missing.status == "missing"

    empty_usage = parse_usage_delta({"usage": {}})
    assert empty_usage.status == "missing"

    zero = parse_usage_delta(
        {
            "usage_present": True,
            "usage": {"prompt_tokens": 0, "completion_tokens": 0},
        }
    )
    assert zero.status == "present"
    assert zero.input_tokens == 0
    assert zero.output_tokens == 0

    present = parse_usage_delta(
        {
            "usage_present": True,
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        }
    )
    assert present.status == "present"
    assert present.input_tokens == 100
    assert present.output_tokens == 20

    partial = parse_usage_delta({"usage": {"prompt_tokens": 10}})
    assert partial.status == "partial"


def test_ledger_does_not_treat_missing_usage_as_zero_cost():
    rate = LlmRate(
        provider="deepseek",
        model="reasoner",
        config_version=2,
        input_per_1k_tokens=0.001,
        output_per_1k_tokens=0.002,
    )
    ledger = LlmCostLedger(rate=rate)
    ledger.record(parse_usage_delta({"usage_present": False, "usage": {}}), rate)
    assert ledger.input_tokens == 0
    assert ledger.output_tokens == 0
    assert ledger.usage_missing is True
    assert ledger.cost_unknown is True
    assert "llm:usage_missing" in ledger.unknown_sources

    ledger.record(
        parse_usage_delta(
            {
                "usage_present": True,
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
            }
        ),
        rate,
    )
    assert ledger.input_tokens == 1000
    assert ledger.output_tokens == 500
    assert ledger.known_cost_cny == estimate_llm_cost_cny(
        input_tokens=1000, output_tokens=500, rate=rate
    )


def test_resolve_llm_rate_from_provider_config():
    rate = resolve_llm_rate(
        provider="deepseek",
        model="deepseek-reasoner",
        config_version=7,
        provider_configs={
            ("deepseek", "llm"): {
                "pricing": {
                    "deepseek-reasoner": {
                        "input_per_1k_tokens": 0.001,
                        "output_per_1k_tokens": 0.002,
                    }
                }
            }
        },
    )
    assert rate.known is True
    assert rate.input_per_1k_tokens == 0.001
    assert rate.to_snapshot()["pricing"] == "known"
    assert rate.to_snapshot()["config_version"] == 7

    unknown = resolve_llm_rate(
        provider="deepseek",
        model="deepseek-reasoner",
        provider_configs={},
    )
    assert unknown.known is False
    assert unknown.to_snapshot()["pricing"] == "unknown"


def test_next_step_estimate_and_joint_projection():
    rate = LlmRate(
        provider="deepseek",
        model="reasoner",
        input_per_1k_tokens=1.0,
        output_per_1k_tokens=2.0,
    )
    next_llm = estimate_next_llm_step(
        context_chars=4000,
        rate=rate,
        max_output_tokens=1000,
    )
    assert next_llm["estimated_input_tokens"] == 1000
    assert next_llm["cost_unknown"] is False
    assert next_llm["known_cost_cny"] == 1.0 + 2.0

    projection = project_joint_cost(
        incurred_llm_cny=0.5,
        next_llm_estimate_cny=next_llm["known_cost_cny"],
        next_llm_unknown=False,
        incurred_media_cny=1.0,
        next_media_estimate_cny=2.0,
        next_media_unknown=False,
    )
    assert projection["total_known_cost_cny"] == 0.5 + 3.0 + 1.0 + 2.0
    assert projection["has_unknown_cost"] is False
    assert requires_cost_confirmation(projection, confirmation_cny=5.0) is True
    assert requires_cost_confirmation(projection, confirmation_cny=10.0) is False

    unknown_media = project_joint_cost(
        incurred_llm_cny=0.1,
        next_llm_estimate_cny=None,
        next_llm_unknown=True,
        incurred_media_cny=0.0,
        next_media_estimate_cny=None,
        next_media_unknown=True,
    )
    assert unknown_media["has_unknown_cost"] is True
    assert requires_cost_confirmation(
        unknown_media, confirmation_cny=100.0, treat_unknown_as_confirmation=True
    )
    assert not requires_cost_confirmation(
        unknown_media, confirmation_cny=100.0, treat_unknown_as_confirmation=False
    )


def test_unlimited_cost_mode_is_explicitly_not_a_zero_cost_projection():
    """The runtime uses null cost fields to mean that pricing was skipped."""
    from boombuble.agents.react_agent import ReactAgentRuntime

    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="unlimited-cost",
        product_brief={},
        conversation=[],
        job_meta={},
        session=None,
        cost_mode="unlimited",
    )

    projection = runtime._joint_budget_payload()
    assert projection["cost_mode"] == "unlimited"
    assert projection["total_known_cost_cny"] is None
    assert projection["max_media_runs"] is None
