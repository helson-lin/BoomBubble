from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from boombuble.agents.base import AgentContext
from boombuble.agents.demo import ExperimentAgent, QAAgent
from boombuble.agents.quality_agents import DeterministicQAAgent, VariantManifestAgent
from boombuble.agents.registry import build_agent_registry
from boombuble.schemas.enums import ArtifactType, TaskName


def _context(
    prior_outputs: dict[str, Any], *, variant_count: int = 3, duration_sec: int = 20
) -> AgentContext:
    return AgentContext(
        job_id=uuid4(),
        task_name=TaskName.QA_CHECK.value,
        version=2,
        product_brief={"product_name": "测试商品", "duration_sec": duration_sec},
        input_data={"prior_outputs": prior_outputs, "variant_count": variant_count},
    )


@pytest.fixture
def capture_json(monkeypatch):
    captured: list[tuple[str, dict[str, Any]]] = []

    async def fake_put_json(_ctx, path: str, payload: dict[str, Any]) -> str:
        captured.append((path, payload))
        return f"file:///storage/{path}"

    monkeypatch.setattr("boombuble.agents.quality_agents._put_json", fake_put_json)
    return captured


def _healthy_prior() -> dict[str, Any]:
    return {
        TaskName.COMPOSE_VIDEO.value: {
            "_source_version": 1,
            "final_uri": "file:///storage/final.mp4",
            "clips": [
                {"shot_id": "s1", "duration_sec": 10.0},
                {"shot_id": "s2", "duration_sec": 10.0},
            ],
            "errors": [],
            "tts_enabled": True,
            "generate_audio": False,
            "compose": {"duration_sec": 20.0, "has_voice": True},
            "timeline": {"ratio": "9:16"},
        },
        TaskName.COMPLIANCE_REVIEW.value: {
            "approved": True,
            "risk_level": "low",
            "approved_script": {"hooks": ["Hook A", "Hook B", "Hook C"]},
        },
        TaskName.GENERATE_SCRIPT.value: {
            "script_package": {"hooks": ["Hook A", "Hook B", "Hook C"]}
        },
        TaskName.GENERATE_STORYBOARD.value: {
            "storyboard": {"shots": [{"shot_id": "s1"}, {"shot_id": "s2"}]}
        },
    }


def test_registry_replaces_demo_quality_agents():
    registry = build_agent_registry()

    assert isinstance(registry[TaskName.QA_CHECK], DeterministicQAAgent)
    assert isinstance(registry[TaskName.GENERATE_VARIANTS], VariantManifestAgent)
    assert not isinstance(registry[TaskName.QA_CHECK], QAAgent)
    assert not isinstance(registry[TaskName.GENERATE_VARIANTS], ExperimentAgent)


async def test_qa_uses_upstream_measurements_and_emits_actionable_report(capture_json):
    result = await DeterministicQAAgent().run(_context(_healthy_prior()))

    assert result.success is True
    assert result.output["passed"] is True
    assert result.output["score_total"] == 100.0
    assert result.output["evidence_policy"] == "pipeline_measurements_only"
    assert all(check["evidence_source"] for check in result.output["checks"])
    assert result.artifacts[0]["artifact_type"] == ArtifactType.QA.value
    assert result.artifacts[0]["metadata"]["source"] == "quality_agent"
    assert capture_json[0][0] == "qa/report.json"
    assert capture_json[0][1]["source"]["uri"].endswith("final.mp4")


async def test_qa_reports_failures_without_fabricating_media_evidence(capture_json):
    prior = _healthy_prior()
    prior[TaskName.COMPOSE_VIDEO.value] = {
        "primary_video_uri": "file:///storage/final.placeholder.json",
        "clips": [],
        "errors": ["s1: generation failed"],
        "tts_enabled": True,
        "compose": {"error": "ffmpeg failed", "duration_sec": 31.0, "has_voice": False},
        "timeline": {"ratio": "16:9"},
    }
    result = await DeterministicQAAgent().run(_context(prior))

    assert result.success is True
    assert result.output["passed"] is False
    failed_ids = {item["id"] for item in result.output["failures"]}
    assert {"video_source", "compose_result", "duration", "visual_coverage", "audio"} <= failed_ids
    assert all(item["action"] for item in result.output["failures"])
    assert "resolution" not in {item["id"] for item in result.output["checks"]}
    assert "subtitles" not in {item["id"] for item in result.output["checks"]}


async def test_qa_accepts_persisted_low_risk_compliance_without_approved_flag(capture_json):
    prior = _healthy_prior()
    prior[TaskName.COMPLIANCE_REVIEW.value].pop("approved")

    result = await DeterministicQAAgent().run(_context(prior))

    compliance_check = next(
        item for item in result.output["checks"] if item["id"] == "compliance"
    )
    assert compliance_check["status"] == "pass"


async def test_qa_warns_when_compliance_used_degraded_fallback(capture_json):
    prior = _healthy_prior()
    prior[TaskName.COMPLIANCE_REVIEW.value]["degraded"] = True

    result = await DeterministicQAAgent().run(_context(prior))

    compliance_check = next(
        item for item in result.output["checks"] if item["id"] == "compliance"
    )
    assert compliance_check["status"] == "warn"
    assert compliance_check["observed"]["degraded"] is True
    assert compliance_check["action"]


async def test_variant_manifest_is_traceable_and_never_claims_new_media(capture_json):
    result = await VariantManifestAgent().run(_context(_healthy_prior(), variant_count=3))

    assert result.success is True
    assert result.output["created_count"] == 3
    assert result.output["media_generated"] is False
    assert {item["hook"] for item in result.output["variants"]} == {
        "Hook A",
        "Hook B",
        "Hook C",
    }
    assert all(item["source_uri"].endswith("final.mp4") for item in result.output["variants"])
    assert all(item["source_version"] == 1 for item in result.output["variants"])
    assert all(item["media_generated"] is False for item in result.output["variants"])
    assert all(item["status"] == "reference_only" for item in result.output["variants"])
    assert [item["artifact_type"] for item in result.artifacts] == [
        ArtifactType.VARIANT_MANIFEST.value
    ]
    assert result.artifacts[0]["metadata"]["source"] == "variant_agent"
    assert capture_json[0] == ("variants/manifest.json", result.artifacts[0]["metadata"]["preview"])


async def test_variant_manifest_fails_truthfully_without_completed_video(capture_json):
    prior = _healthy_prior()
    prior[TaskName.COMPOSE_VIDEO.value] = {
        "primary_video_uri": "file:///storage/final.placeholder.json"
    }

    result = await VariantManifestAgent().run(_context(prior))

    assert result.success is False
    assert result.retryable is False
    assert "completed video artifact" in (result.error or "")
    assert result.artifacts == []
    assert capture_json == []


async def test_variant_manifest_does_not_invent_missing_hooks(capture_json):
    prior = _healthy_prior()
    prior[TaskName.COMPLIANCE_REVIEW.value]["approved_script"]["hooks"] = ["Only hook"]
    prior[TaskName.GENERATE_SCRIPT.value]["script_package"]["hooks"] = ["Only hook"]

    result = await VariantManifestAgent().run(_context(prior, variant_count=3))

    assert result.success is True
    assert result.output["requested_count"] == 3
    assert result.output["created_count"] == 1
    assert result.output["variants"][0]["hook"] == "Only hook"
    assert "未虚构" in result.output["warnings"][0]
