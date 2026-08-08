"""ProductBrief and related input models."""

from typing import Any

from pydantic import BaseModel, Field, field_validator


class PromoInfo(BaseModel):
    discount_text: str | None = None
    cta: str = "点击下方链接立即购买"


class BrandInfo(BaseModel):
    tone: str = "clean, trustful, energetic"
    colors: list[str] = Field(default_factory=lambda: ["#101010", "#ffffff"])
    name: str | None = None


class ProductAttachment(BaseModel):
    uri: str = Field(min_length=1, max_length=2048)
    name: str = Field(min_length=1, max_length=240)
    mime_type: str = Field(min_length=1, max_length=120)


class ProductAssets(BaseModel):
    images: list[str] = Field(default_factory=list, min_length=0)
    videos: list[str] = Field(default_factory=list)
    files: list[ProductAttachment] = Field(default_factory=list, max_length=10)
    logo: str | None = None


class ProductBrief(BaseModel):
    """Unified product card consumed by all agents."""

    product_id: str
    product_name: str
    category: str | None = None
    price: float | None = None
    currency: str = "CNY"
    target_audience: list[str] = Field(default_factory=list)
    pain_points: list[str] = Field(default_factory=list)
    selling_points: list[str] = Field(default_factory=list)
    evidence_points: list[str] = Field(default_factory=list)
    promo: PromoInfo = Field(default_factory=PromoInfo)
    assets: ProductAssets = Field(default_factory=ProductAssets)
    brand: BrandInfo = Field(default_factory=BrandInfo)
    platform: str = "douyin"
    duration_sec: int = Field(default=20, ge=15, le=30)
    # Legacy free-form style; prefer template_id for UGC recipes
    style: str = "ugc"
    # UGC template (faceless_ugc / gadget_demo / …) — storyboard-first
    template_id: str | None = None
    # Hook type: problem | curiosity | result | demo | contrarian
    hook_type: str | None = None
    # Media models (Volc Ark endpoint ids) — process_assets / compose_video
    image_model: str | None = None
    video_model: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("selling_points")
    @classmethod
    def _non_empty_selling_when_required(cls, v: list[str]) -> list[str]:
        return v
