"""ScriptPackage — Script Agent output contract."""

from pydantic import BaseModel, Field


class ScriptSegment(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    # 单句口播硬上限（字数由 voice_budget 再裁）
    text: str = Field(min_length=1, max_length=48)


class ScriptPackage(BaseModel):
    job_id: str
    hooks: list[str] = Field(min_length=1, max_length=5)
    main_script: list[ScriptSegment] = Field(min_length=1)
    cta: str = ""
    cover_titles: list[str] = Field(default_factory=list)
    variant_index: int = 0
