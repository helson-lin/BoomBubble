"""Shared persistence helpers for cumulative Agent usage snapshots."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from boombuble.agents.llm_budget import decimal_or_none


def cumulative_usage_values(
    *,
    input_tokens: int,
    output_tokens: int,
    llm_usage_missing: bool,
    llm_known_cost: float,
    llm_cost_unknown: bool,
    known_media_cost: float,
    media_unknown: bool,
    media_task_count: int,
    media_output_count: int,
) -> dict[str, Any]:
    """Build database values from one cumulative Runtime usage snapshot."""

    return {
        "input_tokens": input_tokens if input_tokens or not llm_usage_missing else None,
        "output_tokens": output_tokens if output_tokens or not llm_usage_missing else None,
        "media_cost_cny": known_media_cost or None,
        "media_estimated_cost_cny": (
            Decimal(str(round(known_media_cost, 6))) if known_media_cost else None
        ),
        "media_cost_unknown": media_unknown,
        "media_task_count": media_task_count,
        "media_output_count": media_output_count,
        "llm_estimated_cost_cny": decimal_or_none(llm_known_cost),
        "llm_cost_unknown": bool(llm_cost_unknown or llm_usage_missing),
    }


def cumulative_usage_audit_values(
    *,
    prior_unknown_sources: Iterable[str] = (),
    prior_rate_snapshot: dict[str, Any] | None = None,
    media_unknown: bool,
    llm_usage_missing: bool,
    llm_cost_unknown: bool,
    llm_provider: str | None,
    llm_model: str | None,
    llm_config_version: int = 0,
    llm_rate_snapshot: dict[str, Any] | None = None,
    media_rate_snapshot: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Build stable unknown-source and rate audit fields for every terminal path."""

    unknown_sources = list(dict.fromkeys(str(item) for item in prior_unknown_sources if str(item)))
    if media_unknown and "media:provider_rate_or_settlement" not in unknown_sources:
        unknown_sources.append("media:provider_rate_or_settlement")
    if llm_usage_missing and "llm:usage_missing" not in unknown_sources:
        unknown_sources.append("llm:usage_missing")
    if llm_cost_unknown and not any(item.startswith("llm:") for item in unknown_sources):
        unknown_sources.append(f"llm:{llm_provider or 'unknown'}/{llm_model or 'unknown'}")

    rate_snapshot = dict(prior_rate_snapshot or {})
    media_rates = [
        *(
            list(rate_snapshot.get("media") or [])
            if isinstance(rate_snapshot.get("media"), list)
            else []
        ),
        *(item for item in media_rate_snapshot if isinstance(item, dict)),
    ][-20:]
    if media_rates or "media" in rate_snapshot:
        rate_snapshot["media"] = media_rates
    if llm_rate_snapshot:
        rate_snapshot["llm"] = dict(llm_rate_snapshot)
    elif "llm" not in rate_snapshot:
        rate_snapshot["llm"] = {
            "provider": llm_provider,
            "model": llm_model,
            "config_version": int(llm_config_version or 0),
            "pricing": "unknown",
        }
    return {
        "unknown_cost_sources": unknown_sources,
        "rate_snapshot": rate_snapshot,
    }
