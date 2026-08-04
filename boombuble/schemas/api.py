"""REST API request / response models."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from boombuble.schemas.enums import ArtifactType, JobStatus, TaskStatus
from boombuble.schemas.product import ProductBrief


class CreateVideoJobRequest(BaseModel):
    # Optional for the general Agent entrypoint; the Planner can ask for
    # context before a domain-specific brief exists.
    product: ProductBrief | None = None
    platform: str | None = None
    duration_sec: int | None = Field(default=None, ge=15, le=30)
    style: str | None = None
    # UGC template + hook (also accepted on product.*)
    template_id: str | None = None
    hook_type: str | None = None
    # Media models for process_assets / compose_video
    image_model: str | None = None
    video_model: str | None = None
    variant_count: int = Field(default=3, ge=1, le=5)
    priority: int = Field(default=0, ge=0)
    # None = use server TTS_ENABLED; false = skip TTS (Seedance native audio)
    tts_enabled: bool | None = None
    # Natural-language intake submitted to the Planner Agent
    agent_message: str | None = None
    # agent = planner-directed canvas; pipeline/free are legacy compatibility modes
    work_mode: str = Field(default="agent", pattern="^(agent|pipeline|free)$")


class AgentMessageRequest(BaseModel):
    """A follow-up turn after the Planner asks for clarification."""

    message: str = Field(min_length=1, max_length=8000)


class CreateVideoJobResponse(BaseModel):
    job_id: str
    status: JobStatus


class FreeNodeRunRequest(BaseModel):
    """Run one free-canvas node; parent_uris are upstream artifact content/file URIs."""

    node_id: str
    kind: str = Field(pattern="^(gen_image|gen_video)$")
    prompt: str = ""
    parent_uris: list[str] = Field(default_factory=list)
    parent_artifact_ids: list[str] = Field(default_factory=list)
    image_model: str | None = None
    video_model: str | None = None
    duration_sec: int | None = Field(default=None, ge=4, le=15)
    # e.g. "9:16" | "16:9" | "1:1" — maps to image size / video ratio
    aspect_ratio: str | None = None
    # Override pixel size e.g. "1440x2560" (takes precedence over aspect_ratio for images)
    image_size: str | None = None


class FreeNodeRunResponse(BaseModel):
    job_id: str
    node_id: str
    kind: str
    ok: bool
    message: str = ""
    output: dict[str, Any] = Field(default_factory=dict)
    artifact_ids: list[str] = Field(default_factory=list)


class ProjectSummary(BaseModel):
    """Dashboard project card (= one video job)."""

    job_id: str
    name: str
    product_id: str
    status: JobStatus
    duration_sec: int
    platform: str
    cover_uri: str | None = None
    # Browser-ready path when local storage / known proxy
    cover_url: str | None = None
    image_count: int = 0
    created_at: datetime
    updated_at: datetime


class ProjectListResponse(BaseModel):
    projects: list[ProjectSummary]
    total: int


class AssetItem(BaseModel):
    id: str = ""  # stable client key
    uri: str
    url: str
    name: str
    kind: str = "image"  # image | video | other
    size_bytes: int = 0
    created_at: datetime | None = None
    # Origin
    source: str = "upload"  # upload | generated
    # Link to project (video job) when known
    job_id: str | None = None
    project_name: str | None = None
    label: str | None = None  # final / clip / cover / upload
    artifact_id: str | None = None


class AssetListResponse(BaseModel):
    assets: list[AssetItem]
    total: int
    video_count: int = 0
    image_count: int = 0


class TaskSummary(BaseModel):
    task_name: str
    agent_name: str
    status: TaskStatus
    retry_count: int = 0
    version: int = 1
    error: str | None = None
    # Process visibility for dashboard
    message: str | None = None
    output: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime | None = None
    ended_at: datetime | None = None


class JobStatusResponse(BaseModel):
    job_id: str
    status: JobStatus
    product_id: str
    platform: str
    style: str
    duration_sec: int
    variant_count: int
    current_version: int
    error_message: str | None = None
    tasks: list[TaskSummary] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class ArtifactOut(BaseModel):
    id: str
    artifact_type: ArtifactType
    uri: str
    version: int
    variant_index: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class JobArtifactsResponse(BaseModel):
    job_id: str
    artifacts: list[ArtifactOut]


class RerunJobRequest(BaseModel):
    """Human-edited script re-run from scripting or rendering stage."""

    script: dict[str, Any] | None = None
    from_status: JobStatus | None = None
    note: str | None = None
    # Optional prompt overrides for regenerate-from-assets / video
    # image_prompts: { "s1": "...", "s2": "..." } ; image_prompt applies to all i2i shots
    image_prompt: str | None = None
    image_prompts: dict[str, str] | None = None
    # video_prompt: single override applied to each i2v clip (or first if clip-specific later)
    video_prompt: str | None = None
    video_prompts: dict[str, str] | None = None
