"""UGC template resolve.

Primary (Path B): master_prompt_en as free-canvas gen_video prompt presets.
Secondary: storyboard recipes (script_beats / shots) for multi-shot pipelines.

Video/image agents only execute the prompt + specs on the free node they receive.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_CONFIG_PATH = Path(__file__).with_name("ugc_v1.json")

# Alias legacy style values → template_id
_STYLE_ALIASES: dict[str, str] = {
    "ugc": "faceless_ugc",
    "avatar": "faceless_ugc",
    "short-drama": "problem_solution",
    "product": "gadget_demo",
}


@lru_cache(maxsize=1)
def load_ugc_config() -> dict[str, Any]:
    raw = _CONFIG_PATH.read_text(encoding="utf-8")
    return json.loads(raw)


def list_templates() -> list[dict[str, Any]]:
    cfg = load_ugc_config()
    out: list[dict[str, Any]] = []
    for t in cfg.get("templates") or []:
        out.append(
            {
                "id": t["id"],
                "label": t.get("label") or t["id"],
                "best_use": t.get("best_use") or "",
                "mvp_mode": t.get("mvp_mode") or "product_ugc",
                "shot_count": len(t.get("shots") or []),
                "script_beats": list(t.get("script_beats") or []),
                "compliance_flags": list(t.get("compliance_flags") or []),
                # Path B: free-canvas gen_video prompt preset (unfilled placeholders)
                "master_prompt_en": str(t.get("master_prompt_en") or ""),
            }
        )
    return out


def list_hooks() -> list[dict[str, str]]:
    cfg = load_ugc_config()
    rows: list[dict[str, str]] = []
    for hid, body in (cfg.get("hooks") or {}).items():
        if isinstance(body, dict):
            rows.append(
                {
                    "id": hid,
                    "zh": str(body.get("zh") or ""),
                    "en": str(body.get("en") or ""),
                }
            )
        else:
            rows.append({"id": hid, "zh": str(body), "en": ""})
    return rows


def camera_preset(camera_id: str | None) -> dict[str, str]:
    cfg = load_ugc_config()
    presets = cfg.get("camera_presets") or {}
    key = (camera_id or "static_push").strip()
    if key in presets and isinstance(presets[key], dict):
        p = presets[key]
        return {
            "id": key,
            "motion": str(p.get("motion") or "slow_zoom_in"),
            "i2v": str(p.get("i2v") or ""),
        }
    return {
        "id": key,
        "motion": "slow_zoom_in",
        "i2v": "缓慢推进，商品外形锁定，无字幕水印",
    }


def _slots_from_brief(brief: dict[str, Any]) -> dict[str, str]:
    name = str(brief.get("product_name") or "商品")
    pains = brief.get("pain_points") or []
    sells = brief.get("selling_points") or []
    pain = str(pains[0]) if pains else "这个小烦恼"
    benefit = str(sells[0]) if sells else "更好用"
    task = benefit
    extra = brief.get("extra") if isinstance(brief.get("extra"), dict) else {}
    slots = {
        "product_name": name,
        "pain_point": pain,
        "problem": pain,
        "main_benefit": benefit,
        "product_benefit": benefit,
        "task": str(extra.get("task") or task),
        "fitness_goal": str(extra.get("fitness_goal") or benefit),
        "time_period": str(extra.get("time_period") or "一段时间"),
        "setting": str(extra.get("setting") or "家里"),
        "creator_type": str(extra.get("creator_type") or "普通用户"),
        "use_case": str(extra.get("use_case") or task),
    }
    # Allow explicit slot overrides from brief.extra.slots
    user_slots = extra.get("slots") if isinstance(extra.get("slots"), dict) else {}
    for k, v in user_slots.items():
        if v is not None and str(v).strip():
            slots[str(k)] = str(v).strip()
    return slots


def fill_template(text: str, slots: dict[str, str]) -> str:
    """Support both {key} and [key] placeholders."""
    out = text
    for k, v in slots.items():
        out = out.replace("{" + k + "}", v)
        out = out.replace("[" + k + "]", v)
    # Common English placeholder aliases from UGCMaker prompts
    aliases = {
        "product name": slots.get("product_name", "商品"),
        "pain point": slots.get("pain_point", ""),
        "problem": slots.get("pain_point", ""),
        "main benefit": slots.get("main_benefit", ""),
        "product benefit": slots.get("main_benefit", ""),
        "task": slots.get("task", ""),
        "fitness goal": slots.get("fitness_goal", ""),
        "time period": slots.get("time_period", ""),
        "setting": slots.get("setting", ""),
        "creator type": slots.get("creator_type", ""),
        "use case": slots.get("use_case", ""),
        "app name": slots.get("product_name", "商品"),
        "gadget name": slots.get("product_name", "商品"),
        "benefit": slots.get("main_benefit", ""),
    }
    for k, v in aliases.items():
        out = out.replace("[" + k + "]", v)
    return out


def instantiate_master_prompt(
    brief: dict[str, Any] | None = None,
    *,
    template_id: str | None = None,
) -> dict[str, Any]:
    """Path B: fill master_prompt_en for free-canvas gen_video presets.

    Does not create storyboard nodes — returns a single ready-to-edit prompt.
    """
    brief = dict(brief or {})
    if template_id:
        brief["template_id"] = template_id
    spec = resolve_template(brief)
    raw = get_template_raw(str(spec.get("template_id") or ""))
    master = str(raw.get("master_prompt_en") or "").strip()
    slots = dict(spec.get("slots") or {})
    filled = fill_template(master, slots) if master else ""
    return {
        "template_id": spec.get("template_id"),
        "label": spec.get("label") or spec.get("template_id"),
        "best_use": spec.get("best_use") or "",
        "aspect_ratio": spec.get("aspect_ratio") or "9:16",
        "master_prompt_en": master,
        "prompt": filled,
        "slots": slots,
        "compliance_flags": list(spec.get("compliance_flags") or []),
    }


def resolve_template_id(brief: dict[str, Any] | None) -> str:
    brief = brief or {}
    extra = brief.get("extra") if isinstance(brief.get("extra"), dict) else {}
    tid = (
        brief.get("template_id")
        or extra.get("template_id")
        or brief.get("style")
        or ""
    )
    tid = str(tid).strip()
    if tid in _STYLE_ALIASES:
        tid = _STYLE_ALIASES[tid]
    cfg = load_ugc_config()
    ids = {t["id"] for t in (cfg.get("templates") or []) if t.get("id")}
    if tid in ids:
        return tid
    # category default
    cat = str(brief.get("category") or "").strip().lower()
    defaults = (cfg.get("meta") or {}).get("category_defaults") or {}
    if cat and cat in defaults and defaults[cat] in ids:
        return str(defaults[cat])
    # fuzzy category contains
    for key, val in defaults.items():
        if key and key in cat and val in ids:
            return str(val)
    default_id = str((cfg.get("meta") or {}).get("default_template_id") or "faceless_ugc")
    return default_id if default_id in ids else next(iter(ids), "faceless_ugc")


def resolve_hook_type(brief: dict[str, Any] | None) -> str:
    brief = brief or {}
    extra = brief.get("extra") if isinstance(brief.get("extra"), dict) else {}
    ht = str(brief.get("hook_type") or extra.get("hook_type") or "curiosity").strip()
    cfg = load_ugc_config()
    if ht in (cfg.get("hooks") or {}):
        return ht
    return "curiosity"


def get_template_raw(template_id: str) -> dict[str, Any]:
    cfg = load_ugc_config()
    for t in cfg.get("templates") or []:
        if t.get("id") == template_id:
            return t
    # fallback first
    templates = cfg.get("templates") or []
    return templates[0] if templates else {"id": "faceless_ugc", "shots": []}


def resolve_template(brief: dict[str, Any] | None) -> dict[str, Any]:
    """Full resolved TemplateSpec for agents."""
    brief = brief or {}
    tid = resolve_template_id(brief)
    hook_type = resolve_hook_type(brief)
    raw = get_template_raw(tid)
    slots = _slots_from_brief(brief)
    cfg = load_ugc_config()
    hook_body = (cfg.get("hooks") or {}).get(hook_type) or {}
    if isinstance(hook_body, dict):
        hook_line = fill_template(str(hook_body.get("zh") or ""), slots)
    else:
        hook_line = fill_template(str(hook_body), slots)

    shots_spec: list[dict[str, Any]] = []
    for s in raw.get("shots") or []:
        cam = camera_preset(s.get("camera"))
        shots_spec.append(
            {
                "role": s.get("role") or "shot",
                "visual_type": s.get("visual_type") or "product_closeup",
                "fidelity": s.get("fidelity") or "hybrid",
                "camera": cam["id"],
                "motion": cam["motion"],
                "i2v_hint": cam["i2v"],
                "weight": float(s.get("weight") or 1),
            }
        )

    master = str(raw.get("master_prompt_en") or "").strip()
    return {
        "template_id": tid,
        "label": raw.get("label") or tid,
        "best_use": raw.get("best_use") or "",
        "mvp_mode": raw.get("mvp_mode") or "product_ugc",
        "hook_type": hook_type,
        "hook_line": hook_line,
        "slots": slots,
        "script_beats": list(raw.get("script_beats") or []),
        "compliance_flags": list(raw.get("compliance_flags") or []),
        "shots": shots_spec,
        "aspect_ratio": str((cfg.get("meta") or {}).get("aspect_ratio") or "9:16"),
        "master_prompt_en": master,
        "master_prompt": fill_template(master, slots) if master else "",
    }


def allocate_shot_times(
    shots_spec: list[dict[str, Any]],
    duration_sec: float,
) -> list[tuple[float, float]]:
    """Return (start, end) per shot covering [0, duration_sec]."""
    if not shots_spec:
        return [(0.0, float(duration_sec))]
    weights = [max(0.1, float(s.get("weight") or 1)) for s in shots_spec]
    total_w = sum(weights)
    times: list[tuple[float, float]] = []
    t = 0.0
    for i, w in enumerate(weights):
        if i == len(weights) - 1:
            end = float(duration_sec)
        else:
            end = t + duration_sec * (w / total_w)
            end = round(end, 2)
        start = round(t, 2)
        if end <= start:
            end = start + 0.5
        times.append((start, min(end, float(duration_sec))))
        t = end
    # fix last end
    if times:
        s0, _ = times[-1]
        times[-1] = (s0, float(duration_sec))
    return times


def _script_lines(script: dict[str, Any] | None) -> list[str]:
    if not script:
        return []
    lines: list[str] = []
    for item in script.get("main_script") or []:
        if isinstance(item, dict):
            text = str(item.get("text") or "").strip()
        else:
            text = str(item).strip()
        if text:
            lines.append(text)
    if not lines:
        for h in script.get("hooks") or []:
            if str(h).strip():
                lines.append(str(h).strip())
    cta = str(script.get("cta") or "").strip()
    if cta and (not lines or lines[-1] != cta):
        lines.append(cta)
    return lines


def instantiate_storyboard_shots(
    spec: dict[str, Any],
    *,
    duration_sec: float,
    script: dict[str, Any] | None = None,
    image_labels: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Deterministic storyboard skeleton from template + script subtitles."""
    recipes = list(spec.get("shots") or [])
    if not recipes:
        recipes = [
            {
                "role": "hook",
                "visual_type": "product_closeup",
                "fidelity": "lock_original",
                "camera": "static_push",
                "motion": "slow_zoom_in",
                "i2v_hint": "",
                "weight": 1,
            }
        ]
    times = allocate_shot_times(recipes, duration_sec)
    labels = image_labels or ["p1"]
    lines = _script_lines(script)
    hook_line = str(spec.get("hook_line") or "")
    cta = ""
    if script and script.get("cta"):
        cta = str(script["cta"])

    shots: list[dict[str, Any]] = []
    for i, (recipe, (start, end)) in enumerate(zip(recipes, times, strict=False)):
        role = str(recipe.get("role") or f"s{i + 1}")
        # subtitle: first shot prefers hook; last prefers cta; else map script lines
        if i == 0 and hook_line:
            subtitle = hook_line
        elif i == len(recipes) - 1 and cta:
            subtitle = cta
        elif lines:
            subtitle = lines[min(i, len(lines) - 1)]
        else:
            subtitle = str(spec.get("slots", {}).get("product_name") or "商品")

        if lines and i == 0 and lines[0]:
            # Prefer script first line when present (already fitted to voice budget)
            subtitle = lines[0]

        asset_ref = labels[i % len(labels)]
        cam = camera_preset(recipe.get("camera"))
        shots.append(
            {
                "shot_id": f"s{i + 1}",
                "start": start,
                "end": end,
                "visual_type": recipe.get("visual_type") or "product_closeup",
                "asset_ref": asset_ref,
                "subtitle": subtitle,
                "motion": cam["motion"],
                "role": role,
                "fidelity": recipe.get("fidelity") or "hybrid",
                "camera": cam["id"],
                "i2v_hint": cam["i2v"] or recipe.get("i2v_hint") or "",
                "shot_template_id": f"{spec.get('template_id')}:{role}",
                "template_id": spec.get("template_id"),
            }
        )
    return shots


def script_prompt_block(spec: dict[str, Any]) -> str:
    """Chinese instruction block injected into Script Agent."""
    beats = " → ".join(spec.get("script_beats") or [])
    flags = spec.get("compliance_flags") or []
    flag_zh = {
        "no_before_after": "禁止夸张前后对比承诺",
        "no_medical_claim": "禁止医疗功效/治疗表述",
        "no_body_claim": "禁止不切实际的身材/体型承诺",
    }
    flag_lines = [flag_zh.get(f, f) for f in flags]
    return (
        f"视频模板：{spec.get('label')}（id={spec.get('template_id')}）\n"
        f"适用：{spec.get('best_use')}\n"
        f"脚本节拍：{beats or 'hook → demo → cta'}\n"
        f"指定钩子类型：{spec.get('hook_type')}\n"
        f"推荐开场钩子（可润色但须同义）：{spec.get('hook_line')}\n"
        f"main_script 第一句必须是钩子；最后一句呼应 CTA。\n"
        f"语气：中文 UGC 口语，短句，像真实用户。\n"
        f"画面策略：{spec.get('mvp_mode')}（不要写数字人/假人脸口播）。\n"
        + (
            "额外合规：\n- " + "\n- ".join(flag_lines) + "\n"
            if flag_lines
            else ""
        )
    )


def storyboard_recipe_block(spec: dict[str, Any], duration_sec: float) -> str:
    """Hard skeleton for Storyboard Agent (fill subtitles/asset_ref only)."""
    skeleton = instantiate_storyboard_shots(spec, duration_sec=duration_sec)
    lines = [
        f"必须严格使用以下分镜骨架（template={spec.get('template_id')}），"
        "不得增删镜头、不得改 visual_type/fidelity/camera/时间轴：",
        json.dumps(skeleton, ensure_ascii=False, indent=2),
        "你只需确认或微调 subtitle（来自脚本）与 asset_ref（轮换 p1/p2/…）。",
        "禁止输出与骨架数量不一致的 shots。",
    ]
    return "\n".join(lines)
