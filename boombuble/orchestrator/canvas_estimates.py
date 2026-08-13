"""Provider-configured, explicitly approximate canvas execution estimates."""

from __future__ import annotations

from typing import Any

LOCAL_ZERO_COST_KINDS = frozenset(
    {
        "text",
        "script_breakdown",
        "storyboard",
        "media_qa",
        "variant_experiment",
        "publish_video",
    }
)
LOCAL_ZERO_TIME_KINDS = frozenset({"text", "script_breakdown", "storyboard"})


def _rate_for(node: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    pricing = config.get("pricing") if isinstance(config.get("pricing"), dict) else {}
    model = str(node.get("model") or "")
    model_rate = pricing.get(model) if isinstance(pricing.get(model), dict) else pricing
    return model_rate if isinstance(model_rate, dict) else {}


def estimate_nodes(
    nodes: list[dict[str, Any]],
    configs: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any]:
    """Estimate a serial queue; absent admin rates remain unknown."""

    items: list[dict[str, Any]] = []
    total_cost = 0.0
    total_seconds = 0.0
    unknown_cost = 0
    unknown_time = 0
    for node in nodes:
        kind = str(node.get("kind") or "")
        capability = {
            "gen_image": "image",
            "gen_video": "video",
            "tts": "tts",
            "text": "local",
        }.get(kind, kind)
        provider = str(node.get("modelProvider") or node.get("provider") or "")
        rate = _rate_for(node, configs.get((provider, capability), {}))
        variants = max(1, int(node.get("variantCount") or 1))
        cost: float | None = None
        if kind == "gen_image" and rate.get("per_output") is not None:
            cost = float(rate["per_output"]) * variants
        elif kind == "gen_video" and rate.get("per_second") is not None:
            cost = (
                float(rate["per_second"])
                * max(1, int(node.get("durationSec") or 5))
                * variants
            )
        elif kind == "tts" and rate.get("per_1k_chars") is not None:
            text_length = len(str(node.get("prompt") or node.get("content") or ""))
            cost = float(rate["per_1k_chars"]) * max(text_length, 1) / 1000
        elif kind in LOCAL_ZERO_COST_KINDS:
            cost = 0.0
        if kind in LOCAL_ZERO_TIME_KINDS:
            seconds = 0.0
        elif rate.get("p50_seconds") is not None:
            seconds = float(rate["p50_seconds"]) * variants
        else:
            seconds = None
        if cost is None:
            unknown_cost += 1
        else:
            total_cost += cost
        if seconds is None:
            unknown_time += 1
        else:
            total_seconds += seconds
        items.append(
            {
                "node_id": str(node.get("id") or ""),
                "cost_cny": round(cost, 4) if cost is not None else None,
                "seconds": round(seconds, 1) if seconds is not None else None,
            }
        )
    return {
        "node_count": len(nodes),
        "cost_cny": round(total_cost, 4) if unknown_cost == 0 else None,
        "known_cost_cny": round(total_cost, 4),
        "seconds": round(total_seconds, 1) if unknown_time == 0 else None,
        "known_seconds": round(total_seconds, 1),
        "unknown_cost_nodes": unknown_cost,
        "unknown_time_nodes": unknown_time,
        "items": items,
        "currency": "CNY",
        "approximate": True,
    }
