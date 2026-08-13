"""Strict, versioned contracts for professional-video canvas documents."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        allow_inf_nan=False,
        strict=True,
    )


class ScriptBreakdownConfigV1(_StrictModel):
    target_duration_sec: float = Field(default=30, gt=0, le=3600)
    max_scenes: int = Field(default=8, ge=1, le=32)
    characters: list[str] = Field(default_factory=list, max_length=64)
    breakdown: dict[str, Any] | None = None


class StoryboardConfigV1(_StrictModel):
    default_shot_size: str = Field(default="medium", min_length=1, max_length=80)
    default_camera_motion: str = Field(default="slow_push", max_length=120)
    storyboard: dict[str, Any] | None = None


class MediaQAConfigV1(_StrictModel):
    expected_aspect_ratio: Literal["9:16", "16:9", "1:1"] = "9:16"
    require_audio: bool = False
    min_duration_sec: float = Field(default=4, gt=0, le=3600)
    max_duration_sec: float = Field(default=60, gt=0, le=3600)

    @model_validator(mode="after")
    def duration_range_is_ordered(self) -> MediaQAConfigV1:
        if self.max_duration_sec < self.min_duration_sec:
            raise ValueError("max_duration_sec must be greater than or equal to min_duration_sec")
        return self


class VariantExperimentConfigV1(_StrictModel):
    objective_metric: str = Field(default="conversion_rate", min_length=1, max_length=120)
    direction: Literal["maximize", "minimize"] = "maximize"
    variables: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)


class PublishVideoConfigV1(_StrictModel):
    target: Literal["project_download"] = "project_download"


class ScriptSceneV1(_StrictModel):
    scene_id: str = Field(min_length=1, max_length=120)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    beat: str = Field(min_length=1, max_length=240)
    narration: str = Field(min_length=1, max_length=2000)
    characters: list[str] = Field(default_factory=list, max_length=24)
    location: str = Field(default="", max_length=240)

    @model_validator(mode="after")
    def end_after_start(self) -> ScriptSceneV1:
        if self.end <= self.start:
            raise ValueError("scene end must be greater than start")
        return self


class ScriptBreakdownV1(_StrictModel):
    schema_version: Literal["script-breakdown/v1"] = "script-breakdown/v1"
    job_id: str = Field(min_length=1, max_length=120)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    target_duration_sec: float = Field(gt=0, le=3600)
    characters: list[str] = Field(default_factory=list, max_length=64)
    scenes: list[ScriptSceneV1] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def continuous_timeline(self) -> ScriptBreakdownV1:
        ids = [scene.scene_id for scene in self.scenes]
        if len(ids) != len(set(ids)):
            raise ValueError("scene_id values must be unique")
        previous = 0.0
        for scene in self.scenes:
            if abs(scene.start - previous) > 0.02:
                raise ValueError("scenes must form a continuous timeline starting at zero")
            previous = scene.end
        if abs(previous - self.target_duration_sec) > 0.02:
            raise ValueError("scenes must cover target_duration_sec")
        return self


class StoryboardShotV1(_StrictModel):
    shot_id: str = Field(min_length=1, max_length=120)
    source_scene_id: str = Field(min_length=1, max_length=120)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    shot_size: str = Field(min_length=1, max_length=80)
    action: str = Field(min_length=1, max_length=1000)
    visual_prompt: str = Field(min_length=1, max_length=4000)
    camera_motion: str = Field(default="static", max_length=120)
    subtitle: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def end_after_start(self) -> StoryboardShotV1:
        if self.end <= self.start:
            raise ValueError("shot end must be greater than start")
        return self


class StoryboardV1(_StrictModel):
    schema_version: Literal["storyboard/v1"] = "storyboard/v1"
    job_id: str = Field(min_length=1, max_length=120)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    target_duration_sec: float = Field(gt=0, le=3600)
    shots: list[StoryboardShotV1] = Field(min_length=1, max_length=96)

    @model_validator(mode="after")
    def continuous_timeline(self) -> StoryboardV1:
        ids = [shot.shot_id for shot in self.shots]
        if len(ids) != len(set(ids)):
            raise ValueError("shot_id values must be unique")
        previous = 0.0
        for shot in self.shots:
            if abs(shot.start - previous) > 0.02:
                raise ValueError("shots must form a continuous timeline starting at zero")
            previous = shot.end
        if abs(previous - self.target_duration_sec) > 0.02:
            raise ValueError("shots must cover target_duration_sec")
        return self


class MediaProbeV1(_StrictModel):
    uri: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(gt=0)
    decodable: bool
    duration_sec: float | None = Field(default=None, gt=0)
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    aspect_ratio: float | None = Field(default=None, gt=0)
    video_codec: str | None = None
    audio_codec: str | None = None
    audio_stream_count: int = Field(default=0, ge=0)


class MediaQACheckV1(_StrictModel):
    check_id: str = Field(min_length=1, max_length=120)
    status: Literal["pass", "fail", "warn"]
    expected: Any = None
    observed: Any = None
    evidence_source: str = Field(min_length=1, max_length=240)
    action: str = Field(default="", max_length=1000)


class MediaQAReportV1(_StrictModel):
    schema_version: Literal["media-qa/v1"] = "media-qa/v1"
    passed: bool
    score: float = Field(ge=0, le=100)
    source: MediaProbeV1
    checks: list[MediaQACheckV1] = Field(min_length=1, max_length=16)
    failures: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    evidence_policy: Literal["decoded_media_measurements"] = "decoded_media_measurements"

    @model_validator(mode="after")
    def result_matches_evidence(self) -> MediaQAReportV1:
        failed = [check.check_id for check in self.checks if check.status == "fail"]
        warned = [check.check_id for check in self.checks if check.status == "warn"]
        if self.failures != failed:
            raise ValueError("failures must exactly match failed checks")
        if self.warnings != warned:
            raise ValueError("warnings must exactly match warning checks")
        expected_passed = self.source.decodable and not failed
        if self.passed is not expected_passed:
            raise ValueError("passed must match decoded media evidence and check results")
        return self


class VariantCandidateV1(_StrictModel):
    candidate_id: str = Field(min_length=1, max_length=120)
    uri: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_node_id: str = Field(default="", max_length=120)
    source_variant_id: str = Field(default="", max_length=120)
    source_artifact_id: str = Field(default="", max_length=120)
    variable: Any = None
    metric_value: float | None = None


class VariantExperimentV1(_StrictModel):
    schema_version: Literal["variant-experiment/v1"] = "variant-experiment/v1"
    objective_metric: str = Field(min_length=1, max_length=120)
    direction: Literal["maximize", "minimize"] = "maximize"
    status: Literal["awaiting_metrics", "completed"]
    media_generated: Literal[False] = False
    candidates: list[VariantCandidateV1] = Field(min_length=2, max_length=32)
    winner_candidate_id: str | None = None

    @model_validator(mode="after")
    def candidates_and_winner_are_consistent(self) -> VariantExperimentV1:
        ids = [candidate.candidate_id for candidate in self.candidates]
        hashes = [candidate.source_sha256 for candidate in self.candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("candidate_id values must be unique")
        if len(hashes) != len(set(hashes)):
            raise ValueError("variant candidates must reference distinct media")
        if self.status == "completed":
            if any(candidate.metric_value is None for candidate in self.candidates):
                raise ValueError("completed experiments require a metric for every candidate")
            if self.winner_candidate_id not in ids:
                raise ValueError("completed experiments require a real winner candidate")
        elif self.winner_candidate_id is not None:
            raise ValueError("awaiting_metrics experiments cannot declare a winner")
        return self


class PublishManifestV1(_StrictModel):
    schema_version: Literal["publish-manifest/v1"] = "publish-manifest/v1"
    status: Literal["ready"] = "ready"
    target: Literal["project_download"] = "project_download"
    external_delivery: Literal[False] = False
    source_uri: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    delivery_uri: str = Field(min_length=1)
    size_bytes: int = Field(gt=0)
    qa_uri: str = Field(min_length=1)
    qa_passed: Literal[True] = True
    experiment_uri: str | None = None
