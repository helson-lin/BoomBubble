"""Compile a bounded Agent Turn Contract before the Coordinator loop.

The contract is deterministic. It records the maximum effect, confirmed hard
constraints, and gaps that must be confirmed by the user. It does not plan
steps or guess missing image ratios.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from boombuble.agents.capabilities import execution_mode_contract

ASPECT_RATIO_PATTERN = re.compile(r"(?<!\d)(\d{1,2})\s*[:：]\s*(\d{1,2})(?!\d)")

SCRIPT_BREAKDOWN_GUIDANCE = (
    "专业制作中的剧本拆解、场景/道具整理和分镜规划由 Agent 直接完成；"
    "如果用户明确要求角色卡、道具卡、场景卡或类似可编辑卡片，execute 模式必须"
    "创建多个独立的 text 节点作为卡片载体。角色、道具和场景不可合并到一个汇总节点："
    "角色和道具至少分别建立独立节点，每个场景建立一个独立节点，并用 title 标明卡片类型"
    "和名称、用 content 写入对应的结构化拆解正文。场景卡片必须显式传入 duration_sec=15，"
    "把 15 秒保存为卡片配置而不只是写在正文里。"
)

_CREATE_IMAGE_MARKERS = (
    "生成一张",
    "生成三张",
    "生成几张",
    "生成图片",
    "生成首帧",
    "生图",
    "出图",
    "画一张",
    "画几张",
    "角色设定图",
    "角色设定卡",
    "角色设定",
    "人物设定",
    "人设图",
    "人设卡",
    "设定图",
    "分镜图",
    "产品图",
    "海报",
)
_ORIENTATION_RATIOS = (
    ("1:1", ("方图", "正方形", "square")),
    ("9:16", ("竖图", "竖屏", "竖版", "portrait")),
    ("16:9", ("横图", "横屏", "横版", "landscape")),
)
_SCRIPT_NOTE_MARKERS = ("剧本", "角色卡", "道具卡", "场景卡", "分镜")
_VIDEO_CREATE_MARKERS = ("生成视频", "生视频", "做视频", "出视频", "图生视频")
_GOAL_CHAR_LIMIT = 400
_IMAGE_REQUEST_INSTRUCTION = (
    "本轮唯一任务是用户要求的生图/角色设定图。"
    "画布上失败或未完成的视频节点只是背景，除非用户明确要求修复、重跑或继续视频，"
    "不得把修视频、补参考帧或重跑 gen_video 当成当前任务。"
)
_CHARACTER_SHEET_INSTRUCTION = (
    "角色设定卡/角色设定图是按角色拆开的人设图，不是剧本海报、宣传图或一张主视觉。"
    "从 source_texts / 剧本文本提取全部具名角色，execute 时用 canvas_patch 一次创建多个 gen_image："
    "每个角色一个独立节点，title 为「角色设定图 · 角色名」，reference_role=character，"
    "prompt 只写该角色外形、服饰、年龄与气质，不要写剧情群像、片名或海报文案。"
    "禁止把多名角色画进同一张图，禁止只出一张剧本宣传图。"
    "除非用户明确要求，不要连接或重跑视频节点。"
)
_ANALYZE_IMAGE_INSTRUCTION = (
    "当前不是 execute 模式，不能创建或运行生图节点。"
    "回复必须针对本轮生图请求，并说明需要切换到执行；不要改写成分析或修复视频。"
)
_CHARACTER_SHEET_MARKERS = (
    "角色设定图",
    "角色设定卡",
    "角色设定",
    "人物设定",
    "人设图",
    "人设卡",
)


@dataclass(frozen=True)
class TurnContract:
    mode: str
    goal: str
    request_kind: str
    deliverable: str
    canvas_side_effect: str
    aspect_ratio: str | None
    missing: tuple[str, ...]
    domain_notes: tuple[str, ...]
    instruction: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "goal": self.goal,
            "request_kind": self.request_kind,
            "deliverable": self.deliverable,
            "canvas_side_effect": self.canvas_side_effect,
            "constraints": {
                "aspect_ratio": self.aspect_ratio,
            },
            "missing": list(self.missing),
            "instruction": self.instruction,
        }


def normalized_aspect_ratio(value: Any) -> str | None:
    text = str(value or "").strip().replace("：", ":")
    match = ASPECT_RATIO_PATTERN.fullmatch(text)
    if not match:
        return None
    width, height = (int(item) for item in match.groups())
    if width <= 0 or height <= 0:
        return None
    divisor = math.gcd(width, height)
    return f"{width // divisor}:{height // divisor}"


def parse_explicit_aspect_ratio(message: str) -> str | None:
    """Return one unambiguous ratio stated in the latest user text."""

    ratios = {
        normalized_aspect_ratio(f"{width}:{height}")
        for width, height in ASPECT_RATIO_PATTERN.findall(message)
        if int(width) > 0 and int(height) > 0
    }
    ratios.discard(None)
    if len(ratios) == 1:
        return next(iter(ratios))
    if ratios:
        return None
    lowered = message.lower()
    orientation_ratios = {
        ratio
        for ratio, markers in _ORIENTATION_RATIOS
        if any(marker in lowered for marker in markers)
    }
    return next(iter(orientation_ratios)) if len(orientation_ratios) == 1 else None


def skill_aspect_ratio(skill_manifest: Any | None) -> str | None:
    if skill_manifest is None:
        return None
    defaults = getattr(skill_manifest, "defaults", None)
    raw = getattr(defaults, "aspect_ratio", None) if defaults is not None else None
    return normalized_aspect_ratio(raw)


def latest_user_text(conversation: list[dict[str, Any]] | None) -> str:
    return next(
        (
            str(item.get("content") or "").strip()
            for item in reversed(conversation or [])
            if isinstance(item, dict) and item.get("role") == "user"
        ),
        "",
    )


def wants_image_generation(message: str) -> bool:
    if any(marker in message for marker in ("不要修改", "不要放到画布", "不要生成")):
        return False
    generate_verbs = ("生成", "生图", "出图", "画一张", "画几张")
    has_object = any(marker in message for marker in _CREATE_IMAGE_MARKERS) or (
        "图" in message and any(verb in message for verb in generate_verbs)
    )
    has_generate = any(
        verb in message for verb in ("生成", "生图", "出图", "画一张", "画几张")
    )
    return has_object and has_generate


def wants_video_generation(message: str) -> bool:
    if any(marker in message for marker in ("不要生成", "不要做视频")):
        return False
    if any(marker in message for marker in _VIDEO_CREATE_MARKERS):
        return True
    return "视频" in message and any(
        verb in message for verb in ("生成", "做", "出", "制作")
    )


def is_character_sheet_request(message: str) -> bool:
    return any(marker in message for marker in _CHARACTER_SHEET_MARKERS)


def infer_request_kind(message: str) -> str:
    sheet = is_character_sheet_request(message)
    image = wants_image_generation(message) or sheet
    video = wants_video_generation(message)
    if sheet and video:
        return "mixed"
    if sheet:
        return "character_sheet"
    if image and video:
        return "mixed"
    if image:
        return "image"
    if video:
        return "video"
    return "other"


def wants_new_image(*, mode: str, message: str) -> bool:
    return mode == "execute" and (
        wants_image_generation(message) or is_character_sheet_request(message)
    )


def compile_turn_contract(
    *,
    execution_mode: str,
    conversation: list[dict[str, Any]] | None,
    skill_manifest: Any | None = None,
    requested_aspect_ratio: str | None = None,
) -> TurnContract:
    mode_contract = execution_mode_contract(execution_mode)
    mode = str(mode_contract["mode"])
    message = latest_user_text(conversation)
    goal = message[:_GOAL_CHAR_LIMIT]
    request_kind = infer_request_kind(message)
    ratio = requested_aspect_ratio or parse_explicit_aspect_ratio(message) or skill_aspect_ratio(
        skill_manifest
    )
    missing: list[str] = []
    if wants_new_image(mode=mode, message=message) and ratio is None:
        missing.append("aspect_ratio")

    domain_notes: list[str] = []
    # Visual character sheets are not script-breakdown text cards.
    if request_kind not in {"image", "character_sheet"} and any(
        marker in message for marker in _SCRIPT_NOTE_MARKERS
    ):
        domain_notes.append(SCRIPT_BREAKDOWN_GUIDANCE)

    instruction = str(mode_contract["instruction"])
    if request_kind == "character_sheet":
        instruction = f"{instruction} {_IMAGE_REQUEST_INSTRUCTION} {_CHARACTER_SHEET_INSTRUCTION}"
        if mode != "execute":
            instruction = f"{instruction} {_ANALYZE_IMAGE_INSTRUCTION}"
    elif request_kind in {"image", "mixed"}:
        instruction = f"{instruction} {_IMAGE_REQUEST_INSTRUCTION}"
        if request_kind == "mixed" and is_character_sheet_request(message):
            instruction = f"{instruction} {_CHARACTER_SHEET_INSTRUCTION}"
        if mode != "execute":
            instruction = f"{instruction} {_ANALYZE_IMAGE_INSTRUCTION}"

    return TurnContract(
        mode=mode,
        goal=goal,
        request_kind=request_kind,
        deliverable=str(mode_contract["deliverable"]),
        canvas_side_effect=str(mode_contract["canvas_side_effect"]),
        aspect_ratio=ratio,
        missing=tuple(missing),
        domain_notes=tuple(domain_notes),
        instruction=instruction,
    )
