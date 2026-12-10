"""UGC template + media model catalog for dashboard / clients."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.api.deps import session_dep
from boombuble.media.model_catalog import catalog_payload
from boombuble.provider_config import refresh_provider_overrides
from boombuble.templates import (
    instantiate_master_prompt,
    list_hooks,
    list_templates,
    load_ugc_config,
)

router = APIRouter(prefix="/api/v1", tags=["catalog"])


@router.get(
    "/templates",
    summary="列出创作模板",
    description="返回自由画布和 Agent 可使用的 UGC 模板、钩子和模板元数据。",
    response_description="模板目录",
)
async def get_templates() -> dict:
    cfg = load_ugc_config()
    meta = cfg.get("meta") or {}
    return {
        "version": meta.get("version") or "ugc_v1",
        "aspect_ratio": meta.get("aspect_ratio") or "9:16",
        "default_template_id": meta.get("default_template_id") or "faceless_ugc",
        "free_canvas_mode": meta.get("free_canvas_mode") or "prompt_preset",
        "hooks": list_hooks(),
        "templates": list_templates(),
    }


class ApplyTemplateBody(BaseModel):
    """Fill a UGC master prompt for free-canvas gen_video (Path B)."""

    template_id: str = Field(description="模板 ID，例如 faceless_ugc")
    product_name: str | None = Field(default=None, description="商品或创作主体名称")
    pain_points: list[str] = Field(default_factory=list, description="用户痛点列表")
    selling_points: list[str] = Field(default_factory=list, description="卖点列表")
    category: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


@router.post(
    "/templates/apply",
    summary="应用创作模板",
    description="将商品上下文填充到指定模板，返回可直接用于生视频节点的提示词和槽位。",
    response_description="填充后的模板提示词",
    responses={404: {"description": "模板不存在"}},
)
async def apply_template_prompt(body: ApplyTemplateBody) -> dict:
    brief: dict[str, Any] = {
        "template_id": body.template_id,
        "product_name": body.product_name or "商品",
        "pain_points": body.pain_points,
        "selling_points": body.selling_points,
        "category": body.category or "",
        "extra": body.extra or {},
    }
    return instantiate_master_prompt(brief, template_id=body.template_id)


@router.get(
    "/media-models",
    summary="列出可用媒体模型",
    description="返回 LLM 多模态渠道、图片和视频模型目录、默认模型与能力信息。",
    response_description="媒体模型目录",
)
async def get_media_models(
    session: Annotated[AsyncSession, Depends(session_dep)],
) -> dict:
    """Return LLM channels plus image/video models selectable per job."""
    await refresh_provider_overrides(session)
    return catalog_payload()
