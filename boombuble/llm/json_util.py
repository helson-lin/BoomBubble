"""Parse model JSON output robustly."""

from __future__ import annotations

import json
import re
from typing import Any


def extract_json_object(text: str) -> Any:
    """Parse JSON from model text; tolerate markdown fences and leading prose."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("empty model content")

    # ```json ... ``` or ``` ... ```
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", raw, re.IGNORECASE)
    if fence:
        raw = fence.group(1).strip()

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Find first {...} or [...]
    start_obj = raw.find("{")
    start_arr = raw.find("[")
    if start_obj == -1 and start_arr == -1:
        raise ValueError(f"no JSON found in: {text[:200]}")

    if start_obj == -1:
        start = start_arr
        end_char = "]"
    elif start_arr == -1:
        start = start_obj
        end_char = "}"
    else:
        if start_obj < start_arr:
            start = start_obj
            end_char = "}"
        else:
            start = start_arr
            end_char = "]"

    end = raw.rfind(end_char)
    if end <= start:
        raise ValueError(f"unbalanced JSON in: {text[:200]}")
    return json.loads(raw[start : end + 1])
