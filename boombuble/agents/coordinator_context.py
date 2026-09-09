"""Bounded, provider-safe context contracts for the Agent coordinator."""

from __future__ import annotations

import json
from typing import Any

_OBSERVATION_FIELDS = (
    "error",
    "error_code",
    "message",
    "instruction",
    "requested_node_id",
    "node_id",
    "task_id",
    "status",
    "retryable",
    "skipped",
    "pending_node_ids",
    "available_nodes",
    "created_node_ids",
    "updated_node_ids",
)


def bounded_conversation(
    messages: list[dict[str, Any]], *, char_budget: int = 6000
) -> list[dict[str, str]]:
    """Keep recent user-visible dialogue within a deterministic budget."""

    selected: list[dict[str, str]] = []
    remaining = max(1000, int(char_budget))
    for item in reversed(messages[-20:]):
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "")
        content = str(item.get("content") or "").strip()
        if role not in {"user", "assistant"} or not content:
            continue
        content = content[: min(4000, remaining)]
        if not content:
            break
        selected.append({"role": role, "content": content})
        remaining -= len(content)
        if remaining <= 0:
            break
    selected.reverse()
    return selected


def bounded_interpretation_conversation(
    messages: list[dict[str, Any]], *, per_message_chars: int = 600
) -> list[dict[str, str]]:
    """Keep the 20-turn dialogue skeleton without one long delivery crowding it out."""

    selected: list[dict[str, str]] = []
    limit = max(200, int(per_message_chars))
    for item in messages[-20:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "")
        content = str(item.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            selected.append({"role": role, "content": content[:limit]})
    return selected


def compact_tool_schema(raw: dict[str, Any]) -> dict[str, Any]:
    """Express a tool schema as compact field type signatures."""

    def signature(value: Any, *, depth: int = 0) -> str:
        if depth > 8 or not isinstance(value, dict):
            return "any"
        reference = value.get("$ref")
        if isinstance(reference, str) and reference.startswith("#/$defs/"):
            return reference.rsplit("/", 1)[-1]
        enum = value.get("enum")
        if isinstance(enum, list) and enum:
            return "enum<" + "|".join(str(item) for item in enum) + ">"
        if "const" in value:
            return f"const<{value['const']}>"
        for union_key in ("anyOf", "oneOf"):
            variants = value.get(union_key)
            if isinstance(variants, list):
                compacted = [signature(item, depth=depth + 1) for item in variants]
                non_null = [item for item in compacted if item != "null"]
                if len(non_null) == 1 and len(non_null) != len(compacted):
                    return f"{non_null[0]}?"
                return " | ".join(compacted)
        value_type = str(value.get("type") or "any")
        if value_type == "array":
            return f"{signature(value.get('items'), depth=depth + 1)}[]"
        return value_type

    properties = raw.get("properties") if isinstance(raw.get("properties"), dict) else {}
    return {
        "required": list(raw.get("required") or []),
        "properties": {
            str(name): signature(schema)
            for name, schema in properties.items()
            if isinstance(schema, dict)
        },
    }


def compact_tool_result(output: dict[str, Any]) -> dict[str, Any]:
    """Keep actionable tool evidence while excluding graph/media payloads."""

    result: dict[str, Any] = {
        "ok": output.get("ok", True) is not False,
    }
    for field in _OBSERVATION_FIELDS:
        value = output.get(field)
        if value in (None, "", [], {}):
            continue
        if field in {"message", "instruction"}:
            result[field] = str(value)[:600]
        elif field == "available_nodes" and isinstance(value, list):
            result[field] = [
                {
                    key: item.get(key)
                    for key in ("node_id", "kind", "title", "status")
                    if item.get(key) not in (None, "")
                }
                for item in value[:20]
                if isinstance(item, dict)
            ]
        elif isinstance(value, list):
            result[field] = value[:40]
        else:
            result[field] = value
    return result


def recent_tool_observations(
    observations: list[dict[str, Any]], *, limit: int = 6, char_budget: int = 5000
) -> list[dict[str, Any]]:
    """Return recent failures; successful effects already live in world/diff."""

    selected: list[dict[str, Any]] = []
    used = 0
    failures = [item for item in observations if isinstance(item, dict) and item.get("ok") is False]
    for observation in failures[-max(1, int(limit)) :]:
        if not isinstance(observation, dict):
            continue
        compacted = {
            key: observation[key]
            for key in ("tool", "ok", "error", "result")
            if observation.get(key) not in (None, "", [], {})
        }
        encoded = len(json.dumps(compacted, ensure_ascii=False, default=str))
        if used + encoded > max(1000, int(char_budget)):
            continue
        selected.append(compacted)
        used += encoded
    return selected
