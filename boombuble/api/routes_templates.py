"""UGC template + media model catalog for dashboard / clients."""

from __future__ import annotations

from fastapi import APIRouter

from boombuble.media.model_catalog import catalog_payload
from boombuble.templates import list_hooks, list_templates, load_ugc_config

router = APIRouter(prefix="/api/v1", tags=["catalog"])


@router.get("/templates")
async def get_templates() -> dict:
    cfg = load_ugc_config()
    meta = cfg.get("meta") or {}
    return {
        "version": meta.get("version") or "ugc_v1",
        "aspect_ratio": meta.get("aspect_ratio") or "9:16",
        "default_template_id": meta.get("default_template_id") or "faceless_ugc",
        "hooks": list_hooks(),
        "templates": list_templates(),
    }


@router.get("/media-models")
async def get_media_models() -> dict:
    """Image (Seedream) + video (Seedance) models selectable per job."""
    return catalog_payload()
