"""Parse model JSON output robustly."""

from __future__ import annotations

import json
import re
from typing import Any

# Common wrappers / noise from chat models and gateways.
_THINK_RE = re.compile(
    r"<think>[\s\S]*?</think>|"
    r"<thinking>[\s\S]*?</thinking>|"
    r"<reasoning>[\s\S]*?</reasoning>|"
    r"<redacted_reasoning>[\s\S]*?</redacted_reasoning>|"
    r"<minimax:thinking>[\s\S]*?</minimax:thinking>|"
    r"◁think▷[\s\S]*?◁/think▷|"
    r"<\|.*?\|>",
    re.IGNORECASE,
)
_UNCLOSED_THINK_RE = re.compile(
    r"(?:<think>|<thinking>|<reasoning>|<minimax:thinking>|◁think▷)[\s\S]*$",
    re.IGNORECASE,
)
_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*([\s\S]*?)\s*```", re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


def strip_think_content(text: str) -> str:
    """Drop model reasoning wrappers; keep only the user-visible answer."""

    raw = (text or "").replace("\ufeff", "").strip()
    if not raw:
        return ""
    raw = _THINK_RE.sub("", raw).strip()
    raw = _UNCLOSED_THINK_RE.sub("", raw).strip()
    return raw


def _strip_noise(text: str) -> str:
    raw = strip_think_content(text)
    if not raw:
        return ""
    fence = _FENCE_RE.search(raw)
    if fence:
        inner = fence.group(1).strip()
        if inner:
            raw = inner
    return raw.strip()


def _loads_lenient(raw: str) -> Any:
    """json.loads with one light trailing-comma repair pass."""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        repaired = _TRAILING_COMMA_RE.sub(r"\1", raw)
        if repaired != raw:
            return json.loads(repaired)
        raise


def _balanced_slice(raw: str, start: int) -> str | None:
    """Return the balanced {...} or [...] slice starting at ``start``."""
    if start < 0 or start >= len(raw):
        return None
    open_ch = raw[start]
    if open_ch == "{":
        close_ch = "}"
    elif open_ch == "[":
        close_ch = "]"
    else:
        return None

    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(raw)):
        ch = raw[index]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return raw[start : index + 1]
    return None


def extract_json_object(text: str) -> Any:
    """Parse JSON from model text; tolerate markdown fences and leading prose."""
    raw = _strip_noise(text)
    if not raw:
        raise ValueError("empty model content")

    try:
        return _loads_lenient(raw)
    except json.JSONDecodeError:
        pass

    # Prefer the first balanced object; fall back to array.
    start_obj = raw.find("{")
    start_arr = raw.find("[")
    candidates: list[int] = []
    if start_obj != -1:
        candidates.append(start_obj)
    if start_arr != -1:
        candidates.append(start_arr)
    if not candidates:
        preview = text[:200].replace("\n", "\\n")
        raise ValueError(f"no JSON found in: {preview}")

    candidates.sort()
    last_error: Exception | None = None
    for start in candidates:
        slice_text = _balanced_slice(raw, start)
        if not slice_text:
            continue
        try:
            return _loads_lenient(slice_text)
        except json.JSONDecodeError as exc:
            last_error = exc
            continue

    preview = text[:240].replace("\n", "\\n")
    if last_error is not None:
        raise ValueError(
            f"invalid JSON ({last_error}); content_preview={preview}"
        ) from last_error
    raise ValueError(f"unbalanced/incomplete JSON; content_preview={preview}")
