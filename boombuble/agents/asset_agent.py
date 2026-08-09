"""Asset Agent — product-identity-first frames + optional Seedream i2i.

Why generated refs often "drift" from uploads:
1. Seedream i2i re-draws the product (shape/logo/ports change) when prompts ask for
   new scenes (usage_demo / UGC).
2. Storyboard asset_ref (p1/p2/p3) was ignored — multi-angle photos were not locked.
3. Only 1 ref was sometimes passed, so model invented missing views.

Strategy (IMAGE_FIDELITY_MODE):
- strict / hybrid: product_closeup / evidence / cta → use original multi-angle photos
  letterboxed to 9:16 (zero AI redraw of the device).
- hybrid / creative: usage_demo / ugc → Seedream i2i with multi-angle refs + strong lock.
"""

from __future__ import annotations

import base64
from typing import Any

from boombuble.agents.base import AgentContext, AgentResult, BaseAgent
from boombuble.agents.demo import _artifact, _put_json
from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.media.download import download_bytes
from boombuble.media.factory import get_image_client
from boombuble.media.product_images import (
    fit_product_to_portrait,
    parse_size,
    pick_primary_ref,
    pick_refs_for_shot,
    resolve_reference_images,
)
from boombuble.media.volc_image import ImageGenResult, VolcArkImageClient
from boombuble.provider_config import effective_config, get_default_provider
from boombuble.schemas.enums import ArtifactType
from boombuble.storage import get_storage

log = get_logger(__name__)

# Shots that must keep the real product photo (no AI redesign)
_IDENTITY_SHOT_TYPES = frozenset(
    {"product_closeup", "evidence", "cta_card", "product", "closeup"}
)


def _storyboard(ctx: AgentContext) -> dict[str, Any] | None:
    data = ctx.input_data or {}
    if isinstance(data.get("storyboard"), dict):
        return data["storyboard"]
    prior = data.get("prior_outputs") or {}
    sb = (prior.get("generate_storyboard") or {}).get("storyboard")
    return sb if isinstance(sb, dict) else None


def _product_identity(brief: dict[str, Any]) -> str:
    name = str(brief.get("product_name") or "商品")
    cat = str(brief.get("category") or "").strip()
    sells = brief.get("selling_points") or []
    sell = "、".join(str(x) for x in sells[:4]) if sells else ""
    brand = (brief.get("brand") or {}).get("name") if isinstance(brief.get("brand"), dict) else None
    parts = [f"产品名称：{name}"]
    if brand:
        parts.append(f"品牌：{brand}")
    if cat:
        parts.append(f"类目：{cat}")
    if sell:
        parts.append(f"关键卖点：{sell}")
    return "；".join(parts)


def _shot_scene(shot: dict[str, Any]) -> str:
    vtype = str(shot.get("visual_type") or "product_closeup")
    subtitle = str(shot.get("subtitle") or "").strip()
    motion = str(shot.get("motion") or "slow_zoom_in")
    scene_map = {
        "product_closeup": "商品特写，主体占画面主要区域，细节清晰",
        "usage_demo": "使用场景展示，产品在真实使用环境中，主体仍清晰可辨",
        "evidence": "参数/卖点证据画面，产品本体必须完整可见",
        "cta_card": "结尾种草画面，产品居中展示，干净简洁",
        "ugc_talking": "UGC 种草风格，产品出镜，自然生活化背景",
    }
    scene = scene_map.get(vtype, "电商竖屏商品展示")
    if subtitle:
        scene += f"；镜头语义：{subtitle}"
    scene += f"；镜头运动感：{motion}"
    return scene


def _build_prompt(
    brief: dict[str, Any],
    shot: dict[str, Any],
    *,
    has_ref: bool,
    primary_label: str | None = None,
    angle_count: int = 0,
) -> str:
    identity = _product_identity(brief)
    scene = _shot_scene(shot)
    if has_ref:
        angle_hint = (
            f"已提供 {angle_count} 张真实商品多角度参考图"
            + (f"（主参考 {primary_label}）" if primary_label else "")
            + "。这些是同一台设备的不同机位，必须锁定为同一产品身份。"
        )
        return (
            "【产品一致性最高优先级】你是电商短视频制图助手。\n"
            f"{angle_hint}\n"
            "硬性约束：\n"
            "1. 必须是参考图中的同一台设备，禁止换成其他品牌/型号/外观的路由器或数码产品\n"
            "2. 外形轮廓、开孔布局、接口位置、天线/指示灯、logo 字体与位置、"
            "颜色材质必须与参考图一致\n"
            "3. 禁止美化成「通用路由器」；禁止添加参考图中没有的部件\n"
            "4. 仅允许：轻微调整背景、布光、景深、构图裁切；不允许重设计产品\n"
            "5. 若无法确定细节，宁可更接近参考图，也不要自由发挥\n"
            f"{identity}\n"
            f"分镜：{scene}\n"
            "输出：9:16 竖屏，产品主体清晰完整，无水印无字幕条无多余文字。"
        )
    return (
        "电商短视频竖屏商品图，9:16。"
        f"{identity}。"
        f"{scene}。"
        "高质量商业摄影，产品主体真实可信，干净背景，无水印无字幕。"
        "注意：当前没有参考图，请尽量按品名与卖点生成接近真实商品的外观。"
    )


def _use_original_photo(
    fidelity: str,
    visual_type: str,
    has_ref: bool,
    *,
    shot_fidelity: str | None = None,
) -> bool:
    """Whether this shot should use the uploaded photo as-is (no Seedream redraw).

    Per-shot fidelity from template wins over global IMAGE_FIDELITY_MODE:
    - lock_original / strict → always original when ref exists
    - creative → always AI (i2i)
    - hybrid → identity visual_types keep original
    """
    if not has_ref:
        return False
    shot_mode = (shot_fidelity or "").strip().lower()
    if shot_mode in {"lock_original", "original", "strict"}:
        return True
    if shot_mode in {"creative", "i2i"}:
        return False
    mode = (fidelity or "hybrid").lower()
    vtype = (visual_type or "product_closeup").lower()
    if mode == "strict":
        return True
    if mode == "creative":
        return False
    # hybrid (default): identity shots keep real product photo
    return vtype in _IDENTITY_SHOT_TYPES


async def _materialize_image_bytes(
    client: VolcArkImageClient,
    *,
    prompt: str,
    size: str,
    result: ImageGenResult,
    image_ref: str | list[str] | None = None,
) -> tuple[bytes, str | None]:
    remote_url = result.urls[0] if result.urls else None

    if remote_url:
        try:
            data = await download_bytes(remote_url, timeout=180.0, retries=3)
            return data, remote_url
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "image_download_failed",
                url=remote_url[:160],
                error=f"{type(exc).__name__}: {exc!r}",
            )

    if result.b64_list:
        return base64.b64decode(result.b64_list[0]), remote_url

    log.info("image_regen_b64", reason="url_download_failed_or_empty")
    retry = await client.generate(
        prompt,
        size=size,
        n=1,
        watermark=False,
        response_format="b64_json",
        image=image_ref,
    )
    if retry.b64_list:
        return base64.b64decode(retry.b64_list[0]), (retry.urls[0] if retry.urls else remote_url)
    if retry.urls:
        data = await download_bytes(retry.urls[0], timeout=180.0, retries=3)
        return data, retry.urls[0]
    raise RuntimeError("image materialize failed: no url/b64 after retry")


class VolcAssetAgent(BaseAgent):
    name = "asset_agent"

    async def run(self, ctx: AgentContext) -> AgentResult:
        settings = get_settings()
        image_provider = get_default_provider("image", settings.image_provider)
        if image_provider not in {"volcengine", "minimax", "newapi", "apimart"}:
            return AgentResult(
                success=False,
                error=f"image_provider={image_provider} not supported in asset pipeline",
                retryable=False,
            )

        brief = ctx.product_brief or {}
        fidelity: str = getattr(settings, "image_fidelity_mode", "hybrid") or "hybrid"
        from boombuble.pipeline_options import resolve_image_model

        image_model = resolve_image_model(
            input_data=ctx.input_data,
            product_brief=brief,
        )
        image_model = str(
            effective_config(image_provider, "image").get("default_model") or image_model
        )
        refs = await resolve_reference_images(
            brief, max_refs=max(4, settings.volc_max_images + 2)
        )
        has_ref = bool(refs)

        sb = _storyboard(ctx)
        shots = list((sb or {}).get("shots") or [])
        if not shots:
            # Default: one closeup per uploaded angle (capped)
            if refs:
                shots = [
                    {
                        "shot_id": f"s{i + 1}",
                        "visual_type": "product_closeup",
                        "asset_ref": r["label"],
                        "subtitle": f"{brief.get('product_name') or '商品'} · {r['label']}",
                        "motion": "slow_zoom_in",
                    }
                    for i, r in enumerate(refs[: settings.volc_max_images])
                ]
            else:
                shots = [
                    {
                        "shot_id": "s1",
                        "visual_type": "product_closeup",
                        "subtitle": str(brief.get("product_name") or "商品展示"),
                        "motion": "slow_zoom_in",
                    }
                ]

        max_n = settings.volc_max_images
        selected = shots[:max_n]
        client = get_image_client()
        storage = get_storage()
        generated: list[dict[str, Any]] = []
        artifacts: list[dict[str, Any]] = []
        errors: list[str] = []
        size_w, size_h = parse_size(settings.volc_image_size)

        if not has_ref:
            log.warning(
                "no_product_refs",
                job_id=str(ctx.job_id),
                hint="assets.images empty or unreadable; falling back to text-only generation",
            )
        else:
            log.info(
                "asset_refs_ready",
                job_id=str(ctx.job_id),
                labels=[r["label"] for r in refs],
                fidelity=fidelity,
            )

        # Persist original multi-angle refs for dashboard comparison
        for r in refs:
            try:
                o_rel = (
                    f"jobs/{ctx.job_id}/v{ctx.version}/refs/{r['label']}.jpg"
                )
                # store original bytes (may not be jpg — re-encode via fit is optional)
                raw = r.get("bytes")
                if not raw:
                    continue
                o_uri = await storage.put_bytes(
                    o_rel, raw, content_type=r.get("mime") or "image/jpeg"
                )
                artifacts.append(
                    _artifact(
                        ArtifactType.COVER.value,
                        o_uri,
                        summary=f"用户原图 {r['label']}（多角度参考）",
                        preview={
                            "kind": "user_ref",
                            "label": r["label"],
                            "source": r.get("source"),
                        },
                        variant_index=100 + int(r["index"]),
                    )
                )
            except Exception as exc:  # noqa: BLE001
                log.warning("store_user_ref_failed", label=r.get("label"), error=repr(exc))

        for i, shot in enumerate(selected):
            shot_id = shot.get("shot_id") or f"s{i + 1}"
            asset_ref = shot.get("asset_ref")
            vtype = str(shot.get("visual_type") or "product_closeup")
            shot_fid = shot.get("fidelity")
            primary = pick_primary_ref(refs, i, asset_ref=asset_ref) if has_ref else None
            primary_label = primary["label"] if primary else None
            use_original = _use_original_photo(
                fidelity, vtype, has_ref, shot_fidelity=str(shot_fid) if shot_fid else None
            )

            try:
                if use_original and primary and primary.get("bytes"):
                    # Zero AI drift: real product photo → 9:16 letterbox
                    image_bytes = fit_product_to_portrait(
                        primary["bytes"], width=size_w, height=size_h
                    )
                    remote_url = None
                    mode = "original_letterbox"
                    prompt = (
                        f"[identity-lock] 使用用户原图 {primary_label} 适配 9:16，"
                        f"未调用 Seedream 重绘。visual_type={vtype}"
                    )
                    ref_list: list[str] = [primary["data_uri"]]
                    model_name = "original_product_photo"
                else:
                    ref_list = (
                        pick_refs_for_shot(
                            refs,
                            i,
                            asset_ref=asset_ref,
                            max_images=min(4, len(refs)),
                        )
                        if has_ref
                        else []
                    )
                    if not ref_list:
                        image_arg: str | list[str] | None = None
                    elif len(ref_list) == 1:
                        image_arg = ref_list[0]
                    else:
                        image_arg = ref_list

                    prompt = _build_prompt(
                        brief,
                        shot,
                        has_ref=bool(ref_list),
                        primary_label=primary_label,
                        angle_count=len(ref_list),
                    )
                    # Optional human override from dashboard regenerate
                    data_in = ctx.input_data or {}
                    per = data_in.get("image_prompts") or {}
                    if isinstance(per, dict) and per.get(shot_id):
                        prompt = str(per[shot_id]).strip() or prompt
                    elif data_in.get("image_prompt"):
                        prompt = str(data_in["image_prompt"]).strip() or prompt
                    result = await client.generate(
                        prompt,
                        size=settings.volc_image_size,
                        n=1,
                        watermark=False,
                        response_format="url",
                        image=image_arg,
                        model=image_model,
                    )
                    image_bytes, remote_url = await _materialize_image_bytes(
                        client,
                        prompt=prompt,
                        size=settings.volc_image_size,
                        result=result,
                        image_ref=image_arg,
                    )
                    mode = "i2i_multi_ref" if ref_list else "t2i"
                    model_name = result.model
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc!r}"
                log.exception(
                    "image_gen_failed",
                    shot=shot_id,
                    error=err,
                    has_ref=has_ref,
                    asset_ref=asset_ref,
                )
                errors.append(f"{shot_id}: {err}")
                continue

            rel = f"jobs/{ctx.job_id}/v{ctx.version}/images/{shot_id}.jpg"
            ctype = "image/jpeg"
            if image_bytes[:8] == b"\x89PNG\r\n\x1a\n":
                ctype = "image/png"
                rel = f"jobs/{ctx.job_id}/v{ctx.version}/images/{shot_id}.png"
            uri = await storage.put_bytes(rel, image_bytes, content_type=ctype)
            effective_fid = str(shot_fid or fidelity)
            item = {
                "shot_id": shot_id,
                "prompt": prompt,
                "local_uri": uri,
                "remote_url": remote_url,
                "model": model_name,
                "visual_type": vtype,
                "subtitle": shot.get("subtitle"),
                "motion": shot.get("motion"),
                "camera": shot.get("camera"),
                "i2v_hint": shot.get("i2v_hint"),
                "role": shot.get("role"),
                "template_id": shot.get("template_id"),
                "shot_template_id": shot.get("shot_template_id"),
                "start": shot.get("start"),
                "end": shot.get("end"),
                "asset_ref": asset_ref or primary_label,
                "primary_ref": primary_label,
                "used_product_ref": bool(ref_list) if not use_original else True,
                "ref_count": len(ref_list) if ref_list else (1 if use_original else 0),
                "mode": mode,
                "fidelity": effective_fid,
                "shot_fidelity": shot_fid,
            }
            generated.append(item)
            mode_zh = {
                "original_letterbox": "原图锁定",
                "i2i_multi_ref": "多角度参考生图",
                "t2i": "文生图(无参考)",
            }.get(mode, mode)
            artifacts.append(
                _artifact(
                    ArtifactType.COVER.value
                    if len(generated) == 1
                    else ArtifactType.TIMELINE.value,
                    uri,
                    summary=(
                        f"分镜图 {item['shot_id']} · {mode_zh}"
                        + (f" · {primary_label}" if primary_label else "")
                    ),
                    preview={
                        "shot_id": item["shot_id"],
                        "mode": mode,
                        "asset_ref": item.get("asset_ref"),
                        "primary_ref": primary_label,
                        "prompt": prompt,
                        "remote_url": remote_url,
                        "model": model_name,
                        "used_product_ref": item["used_product_ref"],
                    },
                )
            )

        if not generated:
            return AgentResult(
                success=False,
                error="Seedream 生图全部失败: " + "; ".join(errors[:3]),
                retryable=True,
            )

        n_orig = sum(1 for g in generated if g.get("mode") == "original_letterbox")
        n_i2i = sum(1 for g in generated if str(g.get("mode", "")).startswith("i2i"))
        msg = (
            f"素材完成 · {image_model} · 原图锁定 {n_orig} · 多角度参考生图 {n_i2i} · "
            f"用户参考角 {len(refs)} · fidelity={fidelity}"
        )
        if errors:
            msg += f"（{len(errors)} 张失败已跳过）"
        if not has_ref:
            msg += " · 警告：请上传真实多角度商品图以保持产品一致"

        manifest = {
            "provider": image_provider,
            "model": image_model,
            "fidelity_mode": fidelity,
            "product_ref_count": len(refs),
            "product_ref_labels": [r["label"] for r in refs],
            "images": generated,
            "errors": errors,
            "message": msg,
        }
        man_uri = await _put_json(ctx, "assets_manifest.json", manifest)
        artifacts.insert(
            0,
            _artifact(
                ArtifactType.TIMELINE.value,
                man_uri,
                summary=msg,
                preview={
                    "count": len(generated),
                    "model": image_model,
                    "fidelity": fidelity,
                    "product_ref_count": len(refs),
                    "product_ref_labels": [r["label"] for r in refs],
                    "errors": errors,
                },
            ),
        )

        return AgentResult(
            success=True,
            output={
                "stage": "process_assets",
                "image_model": image_model,
                "message": msg,
                "provider": image_provider,
                "model": image_model,
                "fidelity_mode": fidelity,
                "product_ref_count": len(refs),
                "product_ref_labels": [r["label"] for r in refs],
                "image_count": len(generated),
                "images": generated,
                "errors": errors,
                "assets_manifest": manifest,
            },
            artifacts=artifacts,
        )
