"""Strict API contracts for private, declarative Creative Skills."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from boombuble.agents.capabilities import CAPABILITY_BY_ID
from boombuble.orchestrator.canvas_ports import EXECUTABLE_NODE_KINDS

MAX_MANIFEST_BYTES = 64 * 1024
MAX_RUNTIME_SUMMARY_CHARS = 3000
# The registry preview stays compact, while the Agent receives a larger,
# separately bounded guidance payload so an 8k instruction body is not
# silently reduced to the tail of the 3k preview.
MAX_RUNTIME_GUIDANCE_CHARS = 12000

CapabilityId = Literal[
    "canvas.graph.initialize",
    "canvas.graph.patch",
    "canvas.node.create",
    "canvas.node.update",
    "canvas.edge.connect",
    "canvas.node.delete",
    "canvas.edge.disconnect",
    "canvas.revision.restore",
    "canvas.node.execute",
    "canvas.graph.inspect",
    "canvas.media.inspect",
]
NodeKind = Literal[
    "gen_image",
    "gen_video",
    "tts",
    "text",
    "subtitle",
    "bgm",
    "timeline",
    "remove_background",
    "outpaint",
    "upscale",
    "inpaint",
    "media_qa",
    "variant_experiment",
    "publish_video",
]

ShortRule = Annotated[str, Field(min_length=1, max_length=500)]
ShortExample = Annotated[str, Field(min_length=1, max_length=1000)]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _unique_strings(values: list[str]) -> list[str]:
    unique: list[str] = []
    for value in values:
        item = str(value).strip()
        if item and item not in unique:
            unique.append(item)
    return unique


class CreativeSkillModelDefault(_StrictModel):
    provider: Literal["volcengine", "tencent", "minimax", "newapi", "apimart"]
    model: str = Field(min_length=1, max_length=240)


class CreativeSkillDefaults(_StrictModel):
    image: CreativeSkillModelDefault | None = None
    video: CreativeSkillModelDefault | None = None
    aspect_ratio: (
        Literal["auto", "1:1", "3:2", "2:3", "4:3", "3:4", "5:4", "4:5", "16:9", "9:16", "21:9"]
        | None
    ) = None
    video_resolution: Literal["720p", "1080p"] | None = None
    duration_sec: int | None = Field(default=None, ge=4, le=15)


class CreativeSkillStyle(_StrictModel):
    mode: Literal["none", "suggested", "locked"] = "none"
    style_bible: str = Field(default="", max_length=2000)
    prompt_rules: list[ShortRule] = Field(default_factory=list, max_length=20)
    negative_rules: list[ShortRule] = Field(default_factory=list, max_length=20)

    @field_validator("prompt_rules", "negative_rules")
    @classmethod
    def unique_rules(cls, value: list[str]) -> list[str]:
        return _unique_strings(value)

    @model_validator(mode="after")
    def locked_style_requires_content(self) -> CreativeSkillStyle:
        if self.mode == "locked" and not self.style_bible:
            raise ValueError("locked style requires style_bible")
        return self


class CreativeSkillCostPolicy(_StrictModel):
    # Defaults are valid under every legal server configuration. A zero-yuan
    # threshold means every known paid action requires explicit confirmation.
    max_media_tasks: int = Field(default=1, ge=1, le=20)
    confirmation_cny: float = Field(default=0.0, ge=0, le=1000)


class CreativeSkillManifestV1(_StrictModel):
    schema_version: Literal[1] = 1
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    triggers: list[ShortRule] = Field(default_factory=list, max_length=20)
    example_requests: list[ShortExample] = Field(default_factory=list, max_length=10)
    instructions: str = Field(min_length=1, max_length=8000)
    allowed_capabilities: list[CapabilityId] = Field(default_factory=list, max_length=20)
    allowed_node_kinds: list[NodeKind] = Field(default_factory=list, max_length=20)
    defaults: CreativeSkillDefaults = Field(default_factory=CreativeSkillDefaults)
    style: CreativeSkillStyle = Field(default_factory=CreativeSkillStyle)
    shot_rules: list[ShortRule] = Field(default_factory=list, max_length=30)
    reference_asset_ids: list[uuid.UUID] = Field(default_factory=list, max_length=12)
    cost_policy: CreativeSkillCostPolicy = Field(default_factory=CreativeSkillCostPolicy)

    @field_validator(
        "triggers",
        "example_requests",
        "allowed_capabilities",
        "allowed_node_kinds",
        "shot_rules",
    )
    @classmethod
    def unique_lists(cls, value: list):  # type: ignore[type-arg]
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def validate_registry_and_size(self) -> CreativeSkillManifestV1:
        if any(item not in CAPABILITY_BY_ID for item in self.allowed_capabilities):
            raise ValueError("allowed_capabilities contains an unregistered capability")
        if any(item not in EXECUTABLE_NODE_KINDS for item in self.allowed_node_kinds):
            raise ValueError("allowed_node_kinds contains an unregistered node kind")
        if self.allowed_node_kinds and "canvas.node.execute" not in self.allowed_capabilities:
            raise ValueError("allowed_node_kinds requires the canvas.node.execute capability")
        encoded = json.dumps(
            self.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        if len(encoded) > MAX_MANIFEST_BYTES:
            raise ValueError(f"manifest exceeds {MAX_MANIFEST_BYTES} bytes")
        return self


class CreativeSkillCreate(_StrictModel):
    manifest: CreativeSkillManifestV1
    cover_asset_id: uuid.UUID | None = None


class CreativeSkillDraftPatch(_StrictModel):
    expected_draft_revision: int = Field(ge=1)
    manifest: CreativeSkillManifestV1
    cover_asset_id: uuid.UUID | None = None


class CreativeSkillPublishRequest(_StrictModel):
    expected_draft_revision: int = Field(ge=1)


class CreativeSkillDuplicateRequest(_StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)


class CreativeSkillVersionOut(_StrictModel):
    version: int
    content_hash: str
    manifest: CreativeSkillManifestV1
    created_at: datetime


class CreativeSkillSummary(_StrictModel):
    id: uuid.UUID
    name: str
    description: str
    status: Literal["draft", "active", "disabled"]
    visibility: Literal["private"] = "private"
    current_version: int
    draft_revision: int
    cover_asset_id: uuid.UUID | None = None
    reference_asset_count: int = 0
    created_at: datetime
    updated_at: datetime


class CreativeSkillDetail(CreativeSkillSummary):
    draft_manifest: CreativeSkillManifestV1
    versions: list[CreativeSkillVersionOut] = Field(default_factory=list)


class CreativeSkillListResponse(_StrictModel):
    skills: list[CreativeSkillSummary]
    total: int


class CreativeSkillValidationIssue(_StrictModel):
    level: Literal["error", "warning"]
    code: str
    path: str
    message: str


class CreativeSkillValidationResponse(_StrictModel):
    valid: bool
    issues: list[CreativeSkillValidationIssue]
    context_summary: str = Field(max_length=MAX_RUNTIME_SUMMARY_CHARS)
    context_character_count: int
    estimated_context_tokens: int
    allowed_capabilities: list[CapabilityId]
    allowed_node_kinds: list[NodeKind]
    reference_asset_count: int
    will_execute: Literal[False] = False
    media_tasks_created: Literal[0] = 0


class CreativeSkillBindRequest(_StrictModel):
    """Select the Skill's current published version for one Agent session."""

    skill_id: uuid.UUID


class CreativeSkillBindingSummary(_StrictModel):
    skill_id: uuid.UUID | None = None
    version: int | None = None
    name: str | None = None
    content_hash: str | None = None
    availability: Literal[
        "active",
        "disabled",
        "deleted",
        "invalid_assets",
        "invalid_configuration",
        "private",
    ]
    bound_at: datetime
    updated_at: datetime


class CreativeSkillBindingResponse(_StrictModel):
    binding: CreativeSkillBindingSummary | None = None


class CreativeSkillRunSnapshotSummary(_StrictModel):
    skill_id: uuid.UUID | None = None
    version: int | None = None
    name: str | None = None
    content_hash: str | None = None
    private: bool = False
