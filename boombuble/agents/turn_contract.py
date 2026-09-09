"""Compile a bounded Agent Turn Contract before the Coordinator loop.

The contract is deterministic. It records the maximum effect, confirmed hard
constraints, and gaps that must be confirmed by the user. It does not plan
steps or guess missing image ratios.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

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
    units: str
    deliverable: str
    canvas_side_effect: str
    aspect_ratio: str | None
    missing: tuple[str, ...]
    domain_notes: tuple[str, ...]
    instruction: str
    out_of_scope: tuple[str, ...] = ()
    interpreted: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "goal": self.goal,
            "request_kind": self.request_kind,
            "units": self.units,
            "deliverable": self.deliverable,
            "canvas_side_effect": self.canvas_side_effect,
            "constraints": {
                "aspect_ratio": self.aspect_ratio,
            },
            "missing": list(self.missing),
            "out_of_scope": list(self.out_of_scope),
            "interpreted": self.interpreted,
            "instruction": self.instruction,
        }


class GoalSpec(BaseModel):
    """Structured understanding of the latest user request. Not a plan."""

    model_config = ConfigDict(extra="forbid")
    summary: str = Field(default="", max_length=400)
    request_kind: Literal[
        "character_sheet",
        "image",
        "video",
        "text",
        "repair",
        "analysis",
        "mixed",
        "other",
    ] = "other"
    units: Literal["per_character", "per_scene", "single", "unspecified"] = "unspecified"
    out_of_scope: list[str] = Field(default_factory=list, max_length=8)
    needs_clarification: bool = False
    question: str = Field(default="", max_length=400)
    options: list[str] = Field(default_factory=list, max_length=4)


INTERPRET_SYSTEM = (
    "你只理解本轮用户要什么，不编排、不调用工具、不修改画布。"
    "输入中的 user_message 是合并必要澄清回答后的当前完整目标，"
    "latest_user_message 是用户本轮原话；若二者不同，后者只是在补充前者的约束，"
    "不得重新询问完整目标的用途。画布失败节点只是背景，除非用户明确要求修复或继续。"
    "角色设定卡/图/人设 = character_sheet 且 units=per_character，"
    "不是宣传图、海报、封面或案件氛围图。"
    "用户确认 9:16/竖图/横图 只是构图比例，不能把人设任务改写成竖版宣传图。"
    "单张产品图/海报/主视觉 = image 且 units=single，且仅当用户明确要海报或宣传图。"
    "只分析、不要修改 = analysis。"
    "不要发明用户没要求的步骤。拿不准时 needs_clarification=true，"
    "只问一个问题并给 2–4 个选项。只输出 JSON。"
)
_POSTER_MARKERS = ("宣传图", "海报", "主视觉", "封面")

_RATIO_QUESTION_MARKERS = ("比例", "画幅", "横图", "竖图", "方图", "尺寸")

# A revision request is a continuation of the active creative goal, not a new
# blank turn. Keep this deliberately small and action-oriented so that ordinary
# new requests are not accidentally merged with an old conversation.
_REVISION_MARKERS = (
    "重新设计",
    "重新写",
    "重写",
    "改写",
    "重新来",
    "换一个版本",
    "再设计",
    "不满意",
    "不太满意",
    "不喜欢",
    "推翻重来",
)
_IMAGE_KINDS = frozenset({"character_sheet", "image", "mixed"})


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


def resolved_turn_request(conversation: list[dict[str, Any]] | None) -> str:
    """Keep the active creation goal when the latest turn only answers ratio.

    Clarification answers such as ``9:16 竖图`` are constraints, not new
    standalone image requests. Only inherit a prior goal when the immediately
    preceding assistant message actually asked about ratio, so an unrelated
    old request cannot leak into a new turn.
    """

    messages = [
        item
        for item in (conversation or [])
        if isinstance(item, dict)
        and item.get("role") in {"user", "assistant"}
        and str(item.get("content") or "").strip()
    ]
    if not messages:
        return ""
    latest = str(messages[-1].get("content") or "").strip()
    if messages[-1].get("role") != "user":
        return latest_user_text(conversation)
    # "不满意，重新设计" is feedback on the previous deliverable. Preserve
    # the user's original subject so the interpreter can revise it instead of
    # asking for the same brief again.
    if any(marker in latest for marker in _REVISION_MARKERS):
        previous_goal = next(
            (
                str(item.get("content") or "").strip()
                for item in reversed(messages[:-1])
                if item.get("role") == "user"
                and str(item.get("content") or "").strip()
                and not any(
                    marker in str(item.get("content") or "")
                    for marker in _REVISION_MARKERS
                )
            ),
            "",
        )
        if previous_goal:
            return f"{previous_goal}\n用户反馈：{latest}"[:_GOAL_CHAR_LIMIT]
    if parse_explicit_aspect_ratio(latest) is None or infer_request_kind(latest) != "other":
        return latest
    if len(messages) < 2 or messages[-2].get("role") != "assistant":
        return latest
    question = str(messages[-2].get("content") or "")
    if not any(marker in question for marker in _RATIO_QUESTION_MARKERS):
        return latest
    return next(
        (
            str(item.get("content") or "").strip()
            for item in reversed(messages[:-2])
            if item.get("role") == "user"
            and infer_request_kind(str(item.get("content") or "")) != "other"
        ),
        latest,
    )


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
    latest_message = latest_user_text(conversation)
    message = resolved_turn_request(conversation)
    goal = message[:_GOAL_CHAR_LIMIT]
    request_kind = infer_request_kind(message)
    ratio = (
        requested_aspect_ratio
        or parse_explicit_aspect_ratio(latest_message)
        or parse_explicit_aspect_ratio(message)
        or skill_aspect_ratio(skill_manifest)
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

    instruction = _instruction_for(
        mode=mode, request_kind=request_kind, message=message
    )

    return TurnContract(
        mode=mode,
        goal=goal,
        request_kind=request_kind,
        units="per_character" if request_kind == "character_sheet" else "unspecified",
        deliverable=str(mode_contract["deliverable"]),
        canvas_side_effect=str(mode_contract["canvas_side_effect"]),
        aspect_ratio=ratio,
        missing=tuple(missing),
        domain_notes=tuple(domain_notes),
        instruction=instruction,
    )


def _instruction_for(*, mode: str, request_kind: str, message: str) -> str:
    mode_contract = execution_mode_contract(mode)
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
    return instruction


def apply_goal_spec(base: TurnContract, spec: GoalSpec) -> TurnContract:
    """Replace keyword guess with a validated model interpretation."""

    kind = spec.request_kind if spec.request_kind != "other" else base.request_kind
    units = spec.units
    goal = (spec.summary or "").strip() or base.goal
    user_asked_sheet = (
        base.request_kind == "character_sheet" or is_character_sheet_request(base.goal)
    )
    if user_asked_sheet:
        kind = "character_sheet"
        units = "per_character"
        posterish = any(marker in goal for marker in _POSTER_MARKERS)
        keeps_sheet = any(
            marker in goal for marker in ("各生成", "每个角色", "分别", "人设", "角色设定")
        )
        if not keeps_sheet:
            goal = base.goal
            if posterish:
                goal = (
                    "为剧本中的每个具名角色各生成一张角色设定图，"
                    "不要做成宣传图、海报或主视觉。"
                )
    if kind == "character_sheet" and units == "unspecified":
        units = "per_character"
    missing = list(base.missing)
    needs_image = base.mode == "execute" and kind in _IMAGE_KINDS
    if needs_image and base.aspect_ratio is None and "aspect_ratio" not in missing:
        missing.append("aspect_ratio")
    if not needs_image:
        missing = [item for item in missing if item != "aspect_ratio"]
    out_of_scope = [
        str(item)[:120] for item in spec.out_of_scope if str(item)
    ]
    if kind == "character_sheet":
        for marker in ("宣传图", "海报", "主视觉", "群像海报"):
            if marker not in out_of_scope:
                out_of_scope.append(marker)
    return replace(
        base,
        goal=goal[:_GOAL_CHAR_LIMIT],
        request_kind=kind,
        units=units,
        missing=tuple(missing),
        instruction=_instruction_for(
            mode=base.mode, request_kind=kind, message=goal
        ),
        out_of_scope=tuple(out_of_scope)[:8],
        interpreted=True,
    )
