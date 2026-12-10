import inspect
import uuid
from decimal import Decimal
from types import SimpleNamespace

from boombuble.agents import run_lifecycle, run_resume
from boombuble.agents.llm_budget import requires_cost_confirmation
from boombuble.agents.react_agent import ReactAgentRuntime
from boombuble.agents.usage_persistence import (
    cumulative_usage_audit_values,
    cumulative_usage_values,
)
from boombuble.api import routes_jobs


class _SessionContext:
    def __init__(self, run):
        self.run = run

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def scalar(self, _statement):
        return self.run


class _Factory:
    def __init__(self, run):
        self.run = run

    def __call__(self):
        return _SessionContext(self.run)


async def test_resume_worker_skips_superseded_generation(monkeypatch):
    run = SimpleNamespace(
        status="superseded",
        resume_generation=3,
    )
    monkeypatch.setattr(run_resume, "get_session_factory", lambda: _Factory(run))

    result = await run_resume.resume_agent_run_from_checkpoint(uuid.uuid4(), 3)

    assert result == {"ok": True, "skipped": True}


def test_resume_uses_agent_run_snapshot_without_following_current_binding():
    source = inspect.getsource(run_resume.resume_agent_run_from_checkpoint)

    assert "claimed_skill_snapshot" in source
    assert "run.skill_snapshot" in source
    assert "ConversationSkillBinding" not in source
    assert "CreativeSkillVersion" not in source
    assert "turn_assets=" in source
    assert 'get("turn_assets")' in source


def test_resume_requires_matching_llm_provider_snapshot():
    run = SimpleNamespace(
        provider="newapi",
        model="queued-model",
        config_version=4,
        checkpoint_json={
            "llm_provider_snapshot": {
                "name": "newapi",
                "capability": "llm",
                "model": "queued-model",
                "config_version": 4,
                "source": "database",
                "config_id": "provider-row",
            }
        },
    )

    snapshot = run_resume._validated_llm_provider_snapshot(run)
    assert snapshot["config_id"] == "provider-row"

    run.checkpoint_json["llm_provider_snapshot"]["model"] = "changed-model"
    try:
        run_resume._validated_llm_provider_snapshot(run)
    except RuntimeError as exc:
        assert "模型不匹配" in str(exc)
    else:
        raise AssertionError("mismatched LLM snapshot must fail closed")

    run.checkpoint_json["llm_provider_snapshot"]["model"] = "queued-model"
    run.checkpoint_json["llm_provider_snapshot"].pop("config_id")
    try:
        run_resume._validated_llm_provider_snapshot(run)
    except RuntimeError as exc:
        assert "缺少配置身份" in str(exc)
    else:
        raise AssertionError("database LLM snapshot without identity must fail closed")


def test_resume_persists_runtime_cumulative_usage_without_readding_history():
    first_resume = cumulative_usage_values(
        input_tokens=130,
        output_tokens=25,
        llm_usage_missing=False,
        llm_known_cost=0.15,
        llm_cost_unknown=False,
        known_media_cost=1.4,
        media_unknown=False,
        media_task_count=2,
        media_output_count=3,
    )
    unchanged_resume = cumulative_usage_values(
        input_tokens=130,
        output_tokens=25,
        llm_usage_missing=False,
        llm_known_cost=0.15,
        llm_cost_unknown=False,
        known_media_cost=1.4,
        media_unknown=False,
        media_task_count=2,
        media_output_count=3,
    )
    later_resume = cumulative_usage_values(
        input_tokens=140,
        output_tokens=27,
        llm_usage_missing=False,
        llm_known_cost=0.16,
        llm_cost_unknown=False,
        known_media_cost=2.0,
        media_unknown=False,
        media_task_count=3,
        media_output_count=5,
    )

    assert first_resume == unchanged_resume
    assert first_resume == {
        "input_tokens": 130,
        "output_tokens": 25,
        "media_cost_cny": 1.4,
        "media_estimated_cost_cny": Decimal("1.4"),
        "media_settled_cost_cny": None,
        "media_cost_unknown": False,
        "media_task_count": 2,
        "media_output_count": 3,
        "llm_estimated_cost_cny": Decimal("0.15"),
        "llm_cost_unknown": False,
    }
    assert later_resume["input_tokens"] == 140
    assert later_resume["output_tokens"] == 27
    assert later_resume["media_cost_cny"] == 2.0
    assert later_resume["media_task_count"] == 3
    assert later_resume["media_output_count"] == 5

    source = inspect.getsource(run_resume.resume_agent_run_from_checkpoint)
    assert "AgentUsageAccumulator.from_run(run)" in source
    assert "usage_accumulator.seed_runtime(runtime)" in source
    assert "usage_accumulator.absorb_event(event)" in source


def test_resume_preserves_real_zero_usage_and_missing_usage_semantics():
    present = cumulative_usage_values(
        input_tokens=0,
        output_tokens=0,
        llm_usage_missing=False,
        llm_known_cost=0.0,
        llm_cost_unknown=False,
        known_media_cost=0.0,
        media_unknown=False,
        media_task_count=0,
        media_output_count=0,
    )
    missing = cumulative_usage_values(
        input_tokens=0,
        output_tokens=0,
        llm_usage_missing=True,
        llm_known_cost=0.0,
        llm_cost_unknown=False,
        known_media_cost=0.0,
        media_unknown=False,
        media_task_count=0,
        media_output_count=0,
    )

    assert present["input_tokens"] == 0
    assert present["output_tokens"] == 0
    assert present["media_cost_cny"] is None
    assert present["llm_cost_unknown"] is False
    assert missing["input_tokens"] is None
    assert missing["output_tokens"] is None
    assert missing["llm_cost_unknown"] is True


def test_media_activity_preserves_explicit_zero_cost_settlement():
    values = cumulative_usage_values(
        input_tokens=0,
        output_tokens=0,
        llm_usage_missing=False,
        llm_known_cost=0.0,
        llm_cost_unknown=False,
        known_media_cost=0.0,
        media_unknown=False,
        media_task_count=1,
        media_output_count=1,
        media_estimated_cost=1.0,
        media_settled_cost=0.0,
    )

    assert values["media_cost_cny"] == 0.0
    assert values["media_estimated_cost_cny"] == Decimal("1.0")
    assert values["media_settled_cost_cny"] == Decimal("0.0")


def test_every_agent_finalizer_persists_the_complete_usage_snapshot():
    resume_source = inspect.getsource(run_resume.resume_agent_run_from_checkpoint)
    stream_source = inspect.getsource(routes_jobs.stream_agent_message)
    finalizer_source = inspect.getsource(run_lifecycle.finalize_agent_run_turn)

    assert "except asyncio.CancelledError" in resume_source
    assert "AgentRunEventState(" in resume_source
    assert "AgentRunEventState(" in stream_source
    assert resume_source.count("await finalize_agent_run_turn(") >= 2
    assert stream_source.count("await finalize_agent_run_turn(") >= 3
    assert resume_source.count("await locked_usage_values(session)") >= 1
    assert resume_source.count("usage_accumulator.absorb_event(") == 1
    assert stream_source.count("run_usage.absorb_event(") == 1
    assert "lock_agent_run_for_finalization" in finalizer_source
    assert "reconcile_agent_run_media_usage" in finalizer_source
    assert "usage.persistence_values" in finalizer_source


def test_usage_audit_merges_three_resume_generations_without_duplicate_sources_or_rates():
    first = cumulative_usage_audit_values(
        media_unknown=True,
        llm_usage_missing=False,
        llm_cost_unknown=True,
        llm_provider="newapi",
        llm_model="gpt",
        llm_config_version=7,
        llm_rate_snapshot={"provider": "newapi", "model": "gpt", "version": 7},
        media_rate_snapshot=[{"provider": "image-a", "version": 1}],
    )
    second = cumulative_usage_audit_values(
        prior_unknown_sources=first["unknown_cost_sources"],
        prior_rate_snapshot=first["rate_snapshot"],
        media_unknown=True,
        llm_usage_missing=False,
        llm_cost_unknown=True,
        llm_provider="newapi",
        llm_model="gpt",
        llm_config_version=7,
    )
    third = cumulative_usage_audit_values(
        prior_unknown_sources=second["unknown_cost_sources"],
        prior_rate_snapshot=second["rate_snapshot"],
        media_unknown=True,
        llm_usage_missing=True,
        llm_cost_unknown=True,
        llm_provider="newapi",
        llm_model="gpt",
        llm_config_version=7,
        media_rate_snapshot=[{"provider": "video-b", "version": 2}],
    )

    assert third["unknown_cost_sources"] == [
        "media:provider_rate_or_settlement",
        "llm:newapi/gpt",
        "llm:usage_missing",
    ]
    assert third["rate_snapshot"]["media"] == [
        {"provider": "image-a", "version": 1},
        {"provider": "video-b", "version": 2},
    ]
    assert third["rate_snapshot"]["llm"]["version"] == 7


def test_seeded_resume_usage_drives_joint_approval_exactly_once():
    runtime = ReactAgentRuntime(
        job_id=uuid.uuid4(),
        version=1,
        trace_id="resume-budget",
        product_brief={},
        conversation=[{"role": "user", "content": "继续"}],
        job_meta={"work_mode": "agent", "free_graph": {"nodes": [], "edges": []}},
        cost_confirmation_cny=2.0,
    )
    runtime.llm_ledger.known_cost_cny = 0.4
    runtime.known_media_cost_cny = 1.5

    below = runtime._joint_budget_payload(next_media_known=0.05)
    above = runtime._joint_budget_payload(next_media_known=0.2)

    assert below["incurred_llm_cny"] == 0.4
    assert below["incurred_media_cny"] == 1.5
    assert requires_cost_confirmation(below, confirmation_cny=2.0) is False
    assert requires_cost_confirmation(above, confirmation_cny=2.0) is True
