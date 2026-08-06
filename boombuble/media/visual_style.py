"""Shared visual-style and reference-role locks for canvas media nodes."""

from __future__ import annotations

from typing import Any

_STYLE_HINTS: tuple[tuple[str, str], ...] = (
    ("赛博朋克", "赛博朋克"),
    ("cyberpunk", "赛博朋克"),
    ("日系动漫", "日系动漫"),
    ("日式动漫", "日系动漫"),
    ("二次元", "二次元"),
    ("anime", "动漫"),
    ("漫画", "漫画"),
    ("comic", "漫画"),
    ("半写实", "半写实"),
    ("写实", "写实"),
    ("cinematic", "电影感"),
    ("电影感", "电影感"),
    ("3d", "3D"),
    ("三维", "3D"),
    ("水彩", "水彩"),
    ("油画", "油画"),
    ("黏土", "黏土"),
    ("像素", "像素"),
    ("国风", "国风"),
    ("水墨", "水墨"),
    ("素描", "素描"),
    ("赛璐璐", "赛璐璐"),
    ("扁平插画", "扁平插画"),
    ("复古", "复古"),
    ("蒸汽波", "蒸汽波"),
    ("韩漫", "韩漫"),
)

DEFAULT_STYLE_LOCK = (
    "保持本项目统一的视觉语言、色彩系统、光影方向、材质质感、镜头语言和角色造型；"
    "除非明确要求，不切换画风或媒介。"
)


def infer_style_lock(*texts: Any) -> str | None:
    """Infer a compact style lock from explicit style words in project context."""

    haystack = " ".join(str(text or "") for text in texts).lower()
    found: list[str] = []
    for token, label in _STYLE_HINTS:
        if token in haystack and label not in found:
            found.append(label)
    if not found:
        return None
    return (
        f"{'、'.join(found)}统一风格；"
        "统一线条/材质、色彩分级、光影方向、镜头质感和角色造型，不切换到其他媒介。"
    )


def has_explicit_style_lock(value: Any) -> bool:
    """Whether a stored lock represents a real user/project decision.

    Older canvas records used ``DEFAULT_STYLE_LOCK`` as an automatic fallback.
    Treat that legacy value as unlocked so the next Agent media execution can
    ask the user instead of silently accepting the old generic lock.
    """

    lock = str(value or "").strip()
    return bool(lock) and lock != DEFAULT_STYLE_LOCK


def apply_style_lock(prompt: str, style_lock: str | None) -> str:
    """Add a stable style constraint while preserving the node's own subject."""

    text = (prompt or "").strip()
    lock = (style_lock or "").strip()
    if not lock:
        return text
    return f"【项目统一画风锁定】{lock}\n【本节点内容】{text}"


def looks_like_character_reference(*texts: Any) -> bool:
    """Return whether a node is explicitly a character reference sheet."""

    haystack = " ".join(str(text or "") for text in texts).lower()
    markers = (
        "角色",
        "人物",
        "character",
        "人设",
        "肖像",
        "portrait",
        "男主",
        "女主",
        "小米",
        "阿杰",
    )
    return any(marker in haystack for marker in markers)
