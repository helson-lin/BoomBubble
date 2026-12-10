"""REST API request / response models."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from boombuble.schemas.creative_skills import (
    CreativeSkillBindingSummary,
    CreativeSkillRunSnapshotSummary,
)
from boombuble.schemas.enums import ArtifactType, JobStatus, TaskStatus
from boombuble.schemas.product import ProductAttachment, ProductBrief


class CreateVideoJobRequest(BaseModel):
    # Optional when adding another execution to an existing workspace.
    project_id: str | None = None
    project_name: str | None = Field(default=None, min_length=1, max_length=120)
    # Optional for the general Agent entrypoint; the Agent can ask for context
    # before a domain-specific brief exists.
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
    # Optional per-project LLM channel/model override for Agent turns.
    llm_provider: str | None = Field(
        default=None,
        pattern="^(volcengine|tencent|newapi|apimart|minimax|deepseek|openai_compatible)$",
    )
    llm_model: str | None = None
    variant_count: int = Field(default=3, ge=1, le=5)
    priority: int = Field(default=0, ge=0)
    # None = use server TTS_ENABLED; false = skip TTS (Seedance native audio)
    tts_enabled: bool | None = None
    # Natural-language intake submitted to the creative Agent
    agent_message: str | None = None
    # A simple Agent request can invoke one real capability directly.
    agent_action: str | None = Field(default=None, pattern="^(gen_image)$")
    # The public Agent entrypoint has one runtime: ReAct with SSE trace events.
    # Keeping the discriminator accepts existing clients while rejecting the
    # removed Planner runtime explicitly.
    agent_runtime: str = Field(default="react", pattern="^react$")
    # agent = Agent-assisted canvas; pipeline/free are compatibility modes
    work_mode: str = Field(default="agent", pattern="^(agent|pipeline|free)$")


class AgentApprovalResponse(BaseModel):
    """One explicit response to a server-issued, scoped approval request."""

    approval_id: str = Field(min_length=1, max_length=120)
    decision: Literal["approve", "reject"]


class AgentMessageRequest(BaseModel):
    """A follow-up turn in one Agent session inside the project."""

    message: str = Field(min_length=1, max_length=8000)
    session_id: str | None = None
    llm_provider: str | None = Field(
        default=None,
        pattern="^(volcengine|tencent|newapi|apimart|minimax|deepseek|openai_compatible)$",
    )
    llm_model: str | None = Field(default=None, min_length=1, max_length=240)
    # Omitted legacy requests are deliberately read-only. New clients should
    # always send the user's selected scope so natural-language heuristics are
    # never treated as execution authorization.
    execution_mode: Literal["analyze", "draft", "execute"] = "analyze"
    approval: AgentApprovalResponse | None = None
    client_request_id: str | None = Field(default=None, min_length=8, max_length=120)
    reference_images: list[str] = Field(default_factory=list, max_length=9)
    attachments: list[ProductAttachment] = Field(default_factory=list, max_length=10)


class AgentPendingApproval(BaseModel):
    id: str
    operation: str
    target: str
    revision: int
    expires_at: int
    max_cost_cny: float | None = None


class AgentSessionMessage(BaseModel):
    id: str
    role: str
    content: str
    sequence: int
    status: str
    created_at: datetime
    completed_at: datetime | None = None
    question_kind: Literal["clarification", "approval", "continuation"] | None = None
    question_options: list[str] = Field(default_factory=list)
    pending_approval: AgentPendingApproval | None = None


class AgentSessionSummary(BaseModel):
    id: str
    title: str
    preview: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class AgentSessionListResponse(BaseModel):
    sessions: list[AgentSessionSummary]
    latest_session_id: str | None = None


class AgentEventSummary(BaseModel):
    sequence: int
    event_type: str
    tool_name: str | None = None
    input: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AgentRunHistory(BaseModel):
    id: str
    trigger_message_id: str | None = None
    assistant_message_id: str | None = None
    execution_mode: str
    status: str
    wait_reason: str | None = None
    started_at: datetime
    finished_at: datetime | None = None
    failure_stage: str | None = None
    error_message: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    media_task_count: int = 0
    media_output_count: int = 0
    media_estimated_cost_cny: float | None = None
    media_settled_cost_cny: float | None = None
    media_cost_unknown: bool = False
    llm_estimated_cost_cny: float | None = None
    llm_cost_unknown: bool = False
    unknown_cost_sources: list[str] = Field(default_factory=list)
    skill: CreativeSkillRunSnapshotSummary | None = None
    events: list[AgentEventSummary] = Field(default_factory=list)


class AgentSessionDetailResponse(BaseModel):
    session: AgentSessionSummary
    active_skill: CreativeSkillBindingSummary | None = None
    messages: list[AgentSessionMessage]
    runs: list[AgentRunHistory] = Field(default_factory=list)
    events_truncated: bool = False


class AgentRunUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    media_cost_cny: float = 0.0
    media_cost_unknown: bool = False
    media_task_count: int = 0
    media_output_count: int = 0
    media_estimated_cost_cny: float | None = None
    media_settled_cost_cny: float | None = None
    llm_estimated_cost_cny: float | None = None
    llm_cost_unknown: bool = False
    unknown_cost_sources: list[str] = Field(default_factory=list)


class AgentRunStatusResponse(BaseModel):
    """Current or last Agent turn occupancy for a project job."""

    active: bool
    run_id: str | None = None
    conversation_id: str | None = None
    status: str | None = None
    wait_reason: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    provider: str | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    media_cost_cny: float | None = None
    media_cost_unknown: bool = False
    media_task_count: int = 0
    media_output_count: int = 0
    media_estimated_cost_cny: float | None = None
    media_settled_cost_cny: float | None = None
    llm_estimated_cost_cny: float | None = None
    llm_cost_unknown: bool = False
    unknown_cost_sources: list[str] = Field(default_factory=list)
    failure_stage: str | None = None
    error_message: str | None = None


class AgentRunReleaseResponse(BaseModel):
    released: int
    run_ids: list[str] = Field(default_factory=list)
    preserved_task_count: int = 0
    message: str


class CreateVideoJobResponse(BaseModel):
    project_id: str
    job_id: str
    status: JobStatus


class FreeNodeRunRequest(BaseModel):
    """Run one free-canvas node; parent_uris are upstream artifact content/file URIs."""

    node_id: str
    kind: str = Field(
        pattern="^(gen_image|gen_video|tts|text|subtitle|bgm|timeline|remove_background|outpaint|upscale|inpaint|media_qa|variant_experiment|publish_video)$"
    )
    prompt: str = ""
    # Text nodes use content for the actual readable body. prompt remains a
    # backward-compatible input/instruction field for older nodes.
    content: str | None = None
    # Manual rerun / explicit user request may bypass server idempotency.
    force: bool = False
    # Deterministic hash of editable inputs + selected upstream outputs.
    input_fingerprint: str | None = Field(default=None, min_length=16, max_length=128)
    # Number of candidates to create in this run. One is the default; the
    # client may request a small batch from the node inspector.
    variant_count: int = Field(default=1, ge=1, le=8)
    # Present when this node execution is the Agent's direct response to a turn.
    agent_message: str | None = Field(default=None, max_length=8000)
    parent_uris: list[str] = Field(default_factory=list)
    parent_artifact_ids: list[str] = Field(default_factory=list)
    # Extra image references uploaded from the node inspector.
    reference_uris: list[str] = Field(default_factory=list, max_length=16)
    image_model: str | None = None
    video_model: str | None = None
    # Model channel for generated media. `provider` is used by TTS and
    # material-processing nodes.
    model_provider: str | None = Field(
        default=None,
        pattern="^(volcengine|tencent|minimax|newapi|apimart)$",
    )
    duration_sec: int | None = Field(default=None, ge=4, le=15)
    # e.g. "9:16" | "16:9" | "1:1" — maps to image size / video ratio
    aspect_ratio: str | None = None
    # Override pixel size e.g. "1440x2560" (takes precedence over aspect_ratio for images)
    image_size: str | None = None
    style_lock: str | None = Field(default=None, max_length=1000)
    # Video resolution e.g. "720p" | "1080p" (per model support from model catalog)
    video_resolution: str | None = None
    # i2v mode e.g. "first_frame" | "last_frame" (per model support from model catalog)
    video_mode: str | None = None
    camera_control: dict[str, Any] | None = None
    # TTS or material-processing provider override.
    provider: str | None = None
    voice: str | None = None
    input_media: list[dict[str, Any]] = Field(default_factory=list)
    operation_config: dict[str, Any] = Field(default_factory=dict)


class FreeNodeRunResponse(BaseModel):
    job_id: str
    node_id: str
    kind: str
    ok: bool
    message: str = ""
    output: dict[str, Any] = Field(default_factory=dict)
    artifact_ids: list[str] = Field(default_factory=list)


class TextNodeLlmChatRequest(BaseModel):
    """One-shot LLM completion for a text node. Not an Agent turn."""

    message: str = Field(min_length=1, max_length=8000)
    current_text: str = Field(default="", max_length=20000)
    llm_provider: str | None = Field(
        default=None,
        pattern="^(volcengine|tencent|newapi|apimart|minimax|deepseek|openai_compatible)$",
    )
    llm_model: str | None = Field(default=None, min_length=1, max_length=240)
    reference_images: list[str] = Field(default_factory=list, max_length=9)
    attachments: list[ProductAttachment] = Field(default_factory=list, max_length=10)


class TextNodeLlmChatResponse(BaseModel):
    node_id: str
    text: str
    provider: str
    model: str


class CanvasTaskCreateRequest(BaseModel):
    node_ids: list[str] = Field(min_length=1)
    root_node_ids: list[str] | None = None
    scope: str = Field(default="selected", pattern="^(selected|all|downstream)$")
    force: bool = False
    client_request_id: str = Field(min_length=1, max_length=120)


class CanvasTaskRetryRequest(BaseModel):
    client_request_id: str = Field(min_length=1, max_length=120)


class CanvasTaskOut(BaseModel):
    id: str
    source: str
    node_id: str
    kind: str
    batch_id: str | None = None
    batch_sequence: int
    run_scope: str
    status: str
    progress: int
    stage: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    cancel_requested_at: datetime | None = None
    cancellation_mode: str | None = None
    cancellable: bool
    retryable: bool
    retry_of_task_id: str | None = None
    error: str | None = None
    input_fingerprint: str | None = None
    provider: str | None = None
    model: str | None = None
    config_version: int = 0
    input_snapshot: dict[str, Any] = Field(default_factory=dict)
    duration_ms: int | None = None
    cost_cny: float | None = None
    error_code: str | None = None
    error_category: str | None = None
    user_message: str | None = None
    provider_request_id: str | None = None
    output: dict[str, Any] = Field(default_factory=dict)
    attempts: list[dict[str, Any]] = Field(default_factory=list)


class FreeGraphNodeIn(BaseModel):
    """Create or update one real canvas capability node.

    Creative Skills are declarative Agent context and are never canvas nodes.
    """

    id: str | None = None
    # Optional on update (merge patch); defaults to text on create.
    kind: str | None = Field(
        default=None,
        pattern="^(gen_image|gen_video|tts|text|subtitle|bgm|timeline|remove_background|outpaint|upscale|inpaint|media_qa|variant_experiment|publish_video)$",
    )
    title: str | None = None
    prompt: str = ""
    # Actual text-node body; do not put a generation instruction here.
    content: str | None = None
    x: float = 0
    y: float = 0
    model: str | None = None
    model_provider: str | None = Field(
        default=None,
        pattern="^(volcengine|tencent|minimax|newapi|apimart)$",
    )
    aspect_ratio: str | None = None
    image_size: str | None = None
    video_resolution: str | None = None
    video_mode: str | None = None
    camera_control: dict[str, Any] | None = None
    variant_count: int | None = Field(default=None, ge=1, le=8)
    selected_variant_id: str | None = None
    variants: list[dict[str, Any]] | None = None
    duration_sec: int | None = Field(default=None, ge=4, le=15)
    provider: str | None = None
    voice: str | None = None
    reference_uris: list[str] = Field(default_factory=list, max_length=16)
    style_lock: str | None = Field(default=None, max_length=1000)
    reference_role: str | None = Field(default=None, max_length=40)
    operation_config: dict[str, Any] | None = None
    status: str | None = None
    message: str | None = None


class FreeGraphEdgeIn(BaseModel):
    """Connect two canvas nodes: from (upstream) → to (downstream)."""

    from_: str = Field(alias="from")
    to: str
    id: str | None = None
    from_port: str | None = Field(default=None, alias="fromPort")
    to_port: str | None = Field(default=None, alias="toPort")

    model_config = {"populate_by_name": True}


class FreeGraphResponse(BaseModel):
    job_id: str
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)
    style_lock: str | None = Field(default=None, alias="styleLock")
    revision: int = 1
    reason: str = "edit"
    access_role: str
    can_write: bool

    model_config = {"populate_by_name": True}


class FreeGraphMutationResponse(BaseModel):
    ok: bool = True
    job_id: str
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)
    style_lock: str | None = Field(default=None, alias="styleLock")
    message: str | None = None
    revision: int = 1

    model_config = {"populate_by_name": True}


class ProjectSummary(BaseModel):
    """Dashboard project card backed by a Project and its latest job."""

    project_id: str
    # Legacy execution id used by existing canvas routes and client navigation.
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
    project_id: str
    job_id: str
    project_name: str = "未命名项目"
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


class RenameJobRequest(BaseModel):
    """Rename a project (stored on product_brief.product_name)."""

    name: str = Field(min_length=1, max_length=100)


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
