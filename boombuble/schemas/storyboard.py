"""StoryboardTimeline — Storyboard Agent output contract."""

from pydantic import BaseModel, Field


class StoryboardShot(BaseModel):
    shot_id: str
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    visual_type: str  # product_closeup | usage_demo | evidence | cta_card | ...
    asset_ref: str | None = None
    subtitle: str = ""
    motion: str = "slow_zoom_in"
    # Template execution fields (storyboard-first)
    role: str | None = None
    fidelity: str | None = None  # lock_original | hybrid | creative
    camera: str | None = None
    i2v_hint: str | None = None
    shot_template_id: str | None = None
    template_id: str | None = None


class StoryboardTimeline(BaseModel):
    job_id: str
    shots: list[StoryboardShot] = Field(min_length=1)
    variant_index: int = 0
    template_id: str | None = None
    hook_type: str | None = None
