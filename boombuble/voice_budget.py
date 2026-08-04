"""口播字数 / 时长对齐规范。

电商中文口播语速约 3.5–4.2 字/秒（含短停顿）。按目标视频时长给出
总字数上限、单句上限与段数，并在服务端裁剪脚本，避免 TTS 远超成片时长。
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

# 默认语速：略偏清晰，20s ≈ 76 字；30s ≈ 114 字
DEFAULT_CHARS_PER_SEC = 3.8
# 软目标略低于硬上限，给 TTS 节奏留余量
TARGET_CHARS_PER_SEC = 3.5
MIN_CHARS_PER_SEC = 2.6
MAX_LINE_CHARS = 24
# 句末标点可占时长，裁剪时优先保留语义
_PUNCT = set("，。！？、；：…,.!?;:\"'“”‘’（）()[]【】—-· ")


@dataclass(frozen=True)
class VoiceBudget:
    duration_sec: int
    chars_per_sec: float
    max_chars: int
    target_chars: int
    min_chars: int
    max_line_chars: int
    max_segments: int
    min_segments: int

    def as_prompt_block(self) -> str:
        return (
            f"口播时长对齐（硬性）：\n"
            f"- 目标视频时长 = {self.duration_sec} 秒\n"
            f"- 口播总字数（不含标点空格）必须在 {self.min_chars}–{self.max_chars} 字，"
            f"推荐约 {self.target_chars} 字\n"
            f"- 按约 {self.chars_per_sec:.1f} 字/秒 估算（正常语速）\n"
            f"- 每句 ≤ {self.max_line_chars} 字，共 {self.min_segments}–{self.max_segments} 句\n"
            f"- main_script 时间轴从 0 连续覆盖到 {self.duration_sec}，禁止超出\n"
            f"- 禁止写成长文案；宁可少一句，也不要超时\n"
            f"- CTA 计入总字数，放在最后一句"
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def clamp_duration(duration_sec: int | float | None, default: int = 20) -> int:
    try:
        d = int(duration_sec if duration_sec is not None else default)
    except (TypeError, ValueError):
        d = default
    return max(15, min(30, d))


def compute_voice_budget(
    duration_sec: int | float | None,
    *,
    chars_per_sec: float = DEFAULT_CHARS_PER_SEC,
    default_duration: int = 20,
) -> VoiceBudget:
    d = clamp_duration(duration_sec, default_duration)
    cps = max(2.5, min(5.0, float(chars_per_sec)))
    max_chars = max(36, int(round(d * cps)))
    target_chars = max(30, int(round(d * min(cps, TARGET_CHARS_PER_SEC))))
    min_chars = max(24, int(round(d * MIN_CHARS_PER_SEC)))
    if min_chars > target_chars:
        min_chars = max(20, target_chars - 12)
    # ~3–4s per spoken line
    max_segments = min(8, max(4, (d + 2) // 3))
    min_segments = min(max_segments, max(3, d // 7))
    return VoiceBudget(
        duration_sec=d,
        chars_per_sec=cps,
        max_chars=max_chars,
        target_chars=target_chars,
        min_chars=min_chars,
        max_line_chars=MAX_LINE_CHARS,
        max_segments=max_segments,
        min_segments=min_segments,
    )


def speakable_char_count(text: str) -> int:
    """Count characters that cost speaking time (ignore pure whitespace/punct-only)."""
    if not text:
        return 0
    # Keep CJK, letters, digits; drop pure punctuation/spaces for budget
    n = 0
    for ch in text:
        if ch.isspace() or ch in _PUNCT:
            continue
        n += 1
    return n


def _is_break_punct(ch: str, prev: str, nxt: str) -> bool:
    """Sentence breaks only — ignore decimal points like 2.5G / TR3600."""
    if ch in "，。！？、；!?":
        return True
    if ch in ".;":
        # "2.5" or "v1.0" — not a sentence break
        if prev.isdigit() and nxt.isdigit():
            return False
        if prev.isalnum() and nxt.isalnum() and ch == ".":
            return False
        return True
    return False


def _trim_line(text: str, max_chars: int) -> str:
    text = re.sub(r"\s+", "", (text or "").strip())
    if speakable_char_count(text) <= max_chars:
        return text
    # Prefer cut at real sentence punctuation within budget
    best = ""
    out: list[str] = []
    count = 0
    for i, ch in enumerate(text):
        cost = 0 if (ch.isspace() or ch in _PUNCT) else 1
        if count + cost > max_chars:
            break
        out.append(ch)
        count += cost
        prev = text[i - 1] if i > 0 else ""
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if _is_break_punct(ch, prev, nxt):
            best = "".join(out)
    s = (best or "".join(out)).rstrip("，,、；;：: ")
    return s or text[: max(1, max_chars)]


def _extract_segment_texts(pkg: dict[str, Any]) -> list[str]:
    texts: list[str] = []
    for item in pkg.get("main_script") or []:
        if isinstance(item, dict) and item.get("text"):
            t = str(item["text"]).strip()
            if t:
                texts.append(t)
        elif isinstance(item, str) and item.strip():
            texts.append(item.strip())
    cta = str(pkg.get("cta") or "").strip()
    # CTA 若未出现在末句，追加
    if cta and (not texts or cta not in texts[-1]):
        texts.append(cta)
    return texts


def fit_texts_to_budget(
    texts: list[str],
    budget: VoiceBudget,
) -> list[str]:
    """Trim / drop lines so total speakable chars ≤ max_chars; keep hook + CTA.

    Strategy (preserve meaning):
    1. Per-line cap
    2. Drop whole middle lines until under budget / max_segments
    3. Shorten longest remaining lines at punctuation
    4. Hard cut only as last resort
    """
    if not texts:
        return texts

    lines = [_trim_line(t, budget.max_line_chars) for t in texts if t and t.strip()]
    lines = [t for t in lines if t]
    if not lines:
        return lines

    def total(ls: list[str]) -> int:
        return sum(speakable_char_count(x) for x in ls)

    # Cap segment count: keep first (hook), last (cta), keep earlier middle first
    while len(lines) > budget.max_segments:
        if len(lines) <= 2:
            break
        # drop last middle (usually filler before CTA)
        lines.pop(-2)

    # Drop whole middle lines while over budget (keep ≥ min_segments when possible)
    guard = 0
    while total(lines) > budget.max_chars and len(lines) > budget.min_segments and guard < 20:
        guard += 1
        if len(lines) <= 2:
            break
        lines.pop(-2)

    # Still over: drop down to 2 (hook + cta)
    while total(lines) > budget.max_chars and len(lines) > 2:
        lines.pop(-2)

    # Shorten longest lines (prefer middle, then CTA, never empty hook)
    guard = 0
    while total(lines) > budget.max_chars and guard < 30:
        guard += 1
        if not lines:
            break
        if len(lines) == 1:
            lines[0] = _trim_line(lines[0], budget.max_chars)
            break
        # candidates: all except we keep at least 8 chars on hook
        idx = max(range(len(lines)), key=lambda i: speakable_char_count(lines[i]))
        cur = speakable_char_count(lines[idx])
        if cur <= 8:
            # cannot shrink further meaningfully
            remain = budget.max_chars
            out: list[str] = []
            for i, line in enumerate(lines):
                if remain <= 0:
                    break
                piece = _trim_line(line, remain if i == len(lines) - 1 else min(cur, remain))
                if piece:
                    out.append(piece)
                    remain -= speakable_char_count(piece)
            lines = out or [_trim_line(lines[0], budget.max_chars)]
            break
        lines[idx] = _trim_line(lines[idx], max(8, cur - 6))

    # Absolute hard cap
    if total(lines) > budget.max_chars:
        remain = budget.max_chars
        out = []
        for line in lines:
            if remain <= 0:
                break
            piece = _trim_line(line, remain)
            if piece:
                out.append(piece)
                remain -= speakable_char_count(piece)
        lines = out or [_trim_line(lines[0], budget.max_chars)]

    return [t for t in lines if t]


def redistribute_timeline(
    texts: list[str],
    duration_sec: int,
) -> list[dict[str, Any]]:
    """Build main_script segments with continuous timeline covering [0, duration]."""
    d = float(clamp_duration(duration_sec))
    if not texts:
        return [{"start": 0.0, "end": d, "text": "了解更多"}]
    weights = [max(1, speakable_char_count(t)) for t in texts]
    total_w = sum(weights) or 1
    segs: list[dict[str, Any]] = []
    t0 = 0.0
    for i, (text, w) in enumerate(zip(texts, weights, strict=True)):
        if i == len(texts) - 1:
            t1 = d
        else:
            t1 = min(d, t0 + d * (w / total_w))
            if t1 <= t0:
                t1 = min(d, t0 + 0.5)
        segs.append({"start": round(t0, 2), "end": round(t1, 2), "text": text})
        t0 = t1
    if segs:
        segs[-1]["end"] = d
    return segs


def fit_script_package(
    pkg: dict[str, Any],
    duration_sec: int | float | None,
    *,
    chars_per_sec: float = DEFAULT_CHARS_PER_SEC,
) -> tuple[dict[str, Any], VoiceBudget, dict[str, Any]]:
    """Return (fitted_package, budget, stats). Mutates a shallow copy."""
    budget = compute_voice_budget(duration_sec, chars_per_sec=chars_per_sec)
    original = _extract_segment_texts(pkg)
    fitted = fit_texts_to_budget(original, budget)
    segs = redistribute_timeline(fitted, budget.duration_sec)

    out = dict(pkg)
    out["main_script"] = segs
    # CTA = last line (for downstream)
    if segs:
        out["cta"] = str(pkg.get("cta") or segs[-1].get("text") or "").strip() or segs[-1]["text"]
    # Clamp hooks short
    hooks = []
    for h in (pkg.get("hooks") or [])[:5]:
        hooks.append(_trim_line(str(h), budget.max_line_chars))
    if not hooks and segs:
        hooks = [segs[0]["text"]]
    out["hooks"] = hooks or ["看这里"]

    stats = {
        "duration_sec": budget.duration_sec,
        "original_chars": sum(speakable_char_count(t) for t in original),
        "fitted_chars": sum(speakable_char_count(t) for t in fitted),
        "original_segments": len(original),
        "fitted_segments": len(fitted),
        "max_chars": budget.max_chars,
        "target_chars": budget.target_chars,
        "trimmed": sum(speakable_char_count(t) for t in original)
        > sum(speakable_char_count(t) for t in fitted),
    }
    return out, budget, stats


def estimate_speech_sec(text: str, chars_per_sec: float = DEFAULT_CHARS_PER_SEC) -> float:
    n = speakable_char_count(text)
    if n <= 0:
        return 0.0
    return n / max(2.5, chars_per_sec)
