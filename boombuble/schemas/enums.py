"""Job / task / artifact enums for the MVP state machine."""

from enum import StrEnum


class JobStatus(StrEnum):
    CREATED = "CREATED"
    PLANNING = "PLANNING"
    PLANNED = "PLANNED"
    VALIDATING = "VALIDATING"
    SCRIPTING = "SCRIPTING"
    STORYBOARDING = "STORYBOARDING"
    ASSET_PROCESSING = "ASSET_PROCESSING"
    VOICE_SYNTHESIS = "VOICE_SYNTHESIS"
    VIDEO_RENDERING = "VIDEO_RENDERING"
    QA_CHECKING = "QA_CHECKING"
    EXPERIMENTING = "EXPERIMENTING"
    READY = "READY"
    PUBLISHED = "PUBLISHED"
    FAILED_RETRYABLE = "FAILED_RETRYABLE"
    FAILED_MANUAL_REVIEW = "FAILED_MANUAL_REVIEW"


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"
    CACHED = "cached"


class TaskName(StrEnum):
    PLAN_WORKFLOW = "plan_workflow"
    VALIDATE_PRODUCT = "validate_product"
    GENERATE_SCRIPT = "generate_script"
    COMPLIANCE_REVIEW = "compliance_review"
    BREAKDOWN_SCRIPT = "breakdown_script"
    SCENE_BREAKDOWN = "scene_breakdown"
    PROP_BREAKDOWN = "prop_breakdown"
    GENERATE_STORYBOARD = "generate_storyboard"
    PROCESS_ASSETS = "process_assets"
    SYNTHESIZE_VOICE = "synthesize_voice"
    COMPOSE_VIDEO = "compose_video"
    QA_CHECK = "qa_check"
    GENERATE_VARIANTS = "generate_variants"


class ArtifactType(StrEnum):
    WORKFLOW_PLAN = "workflow_plan"
    SCRIPT = "script"
    BREAKDOWN = "breakdown"
    STORYBOARD = "storyboard"
    SUBTITLE = "subtitle"
    AUDIO = "audio"
    VIDEO = "video"
    COVER = "cover"
    TIMELINE = "timeline"
    PRODUCT_BRIEF = "product_brief"
    COMPLIANCE = "compliance"
    QA = "qa"
    VARIANT_MANIFEST = "variant_manifest"
    PUBLISH_MANIFEST = "publish_manifest"
