"""Shared persistence helpers for cumulative Agent usage snapshots."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from boombuble.agents.llm_budget import decimal_or_none
from boombuble.agents.media_usage import AgentMediaUsageSnapshot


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
    media_estimated_cost: float | None = None,
    media_settled_cost: float | None = None,
) -> dict[str, Any]:
    """Build database values from one cumulative Runtime usage snapshot."""

    resolved_media_estimate = (
        known_media_cost if media_estimated_cost is None else media_estimated_cost
    )
    has_media_activity = bool(
        known_media_cost
        or media_unknown
        or media_task_count
        or media_output_count
        or resolved_media_estimate
        or media_settled_cost is not None
    )
    return {
        "input_tokens": input_tokens if input_tokens or not llm_usage_missing else None,
        "output_tokens": output_tokens if output_tokens or not llm_usage_missing else None,
        "media_cost_cny": float(known_media_cost) if has_media_activity else None,
        "media_estimated_cost_cny": (
            decimal_or_none(resolved_media_estimate)
            if resolved_media_estimate
            or media_task_count
            or media_output_count
            or media_settled_cost is not None
            else None
        ),
        "media_settled_cost_cny": decimal_or_none(media_settled_cost),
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
    if not media_unknown:
        unknown_sources = [
            source
            for source in unknown_sources
            if source != "media:provider_rate_or_settlement"
            and not source.startswith("media_task:")
        ]
    elif not any(
        source == "media:provider_rate_or_settlement" or source.startswith("media_task:")
        for source in unknown_sources
    ):
        unknown_sources.append("media:provider_rate_or_settlement")
    if llm_usage_missing and "llm:usage_missing" not in unknown_sources:
        unknown_sources.append("llm:usage_missing")
    if llm_cost_unknown and not any(item.startswith("llm:") for item in unknown_sources):
        unknown_sources.append(f"llm:{llm_provider or 'unknown'}/{llm_model or 'unknown'}")

    rate_snapshot = dict(prior_rate_snapshot or {})
    media_rates: list[dict[str, Any]] = []
    media_rate_signatures: set[str] = set()
    for item in [
        *(
            list(rate_snapshot.get("media") or [])
            if isinstance(rate_snapshot.get("media"), list)
            else []
        ),
        *(item for item in media_rate_snapshot if isinstance(item, dict)),
    ]:
        if not isinstance(item, dict):
            continue
        signature = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)
        if signature in media_rate_signatures:
            continue
        media_rate_signatures.add(signature)
        media_rates.append(dict(item))
    media_rates = media_rates[-20:]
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


@dataclass
class AgentUsageAccumulator:
    """Shared cumulative event collector for initial SSE and background resume."""

    input_tokens: int = 0
    output_tokens: int = 0
    llm_known_cost_cny: float = 0.0
    llm_cost_unknown: bool = False
    llm_usage_missing: bool = False
    media_cost_cny: float = 0.0
    media_estimated_cost_cny: float = 0.0
    media_settled_cost_cny: float | None = None
    media_cost_unknown: bool = False
    media_task_count: int = 0
    media_output_count: int = 0
    prior_unknown_sources: list[str] = field(default_factory=list)
    prior_rate_snapshot: dict[str, Any] = field(default_factory=dict)
    media_rate_snapshot: list[dict[str, Any]] = field(default_factory=list)
    llm_rate_snapshot: dict[str, Any] | None = None

    @classmethod
    def from_run(cls, run: Any) -> AgentUsageAccumulator:
        unknown_sources = [str(item) for item in (run.unknown_cost_sources or []) if str(item)]
        media_cost = float(run.media_cost_cny or 0.0)
        return cls(
            input_tokens=int(run.input_tokens or 0),
            output_tokens=int(run.output_tokens or 0),
            llm_known_cost_cny=float(run.llm_estimated_cost_cny or 0.0),
            llm_cost_unknown=bool(run.llm_cost_unknown),
            llm_usage_missing=any(
                source.startswith("llm:usage") for source in unknown_sources
            ),
            media_cost_cny=media_cost,
            media_estimated_cost_cny=float(
                run.media_estimated_cost_cny
                if run.media_estimated_cost_cny is not None
                else media_cost
            ),
            media_settled_cost_cny=(
                float(run.media_settled_cost_cny)
                if run.media_settled_cost_cny is not None
                else None
            ),
            media_cost_unknown=bool(run.media_cost_unknown),
            media_task_count=int(run.media_task_count or 0),
            media_output_count=int(run.media_output_count or 0),
            prior_unknown_sources=unknown_sources,
            prior_rate_snapshot=dict(run.rate_snapshot or {}),
        )

    def media_snapshot(self) -> AgentMediaUsageSnapshot:
        sources = tuple(
            source
            for source in self.prior_unknown_sources
            if source == "media:provider_rate_or_settlement"
            or source.startswith("media_task:")
        )
        prior_media_rates = self.prior_rate_snapshot.get("media")
        return AgentMediaUsageSnapshot(
            known_cost_cny=self.media_cost_cny,
            estimated_cost_cny=self.media_estimated_cost_cny,
            settled_cost_cny=self.media_settled_cost_cny,
            cost_unknown=self.media_cost_unknown,
            task_count=self.media_task_count,
            output_count=self.media_output_count,
            unknown_task_sources=sources,
            rate_snapshots=tuple(
                item for item in (prior_media_rates or []) if isinstance(item, dict)
            ),
        )

    def seed_runtime(self, runtime: Any) -> None:
        runtime.input_tokens = self.input_tokens
        runtime.output_tokens = self.output_tokens
        runtime.llm_ledger.input_tokens = self.input_tokens
        runtime.llm_ledger.output_tokens = self.output_tokens
        runtime.llm_ledger.known_cost_cny = self.llm_known_cost_cny
        runtime.llm_ledger.rate_unknown = self.llm_cost_unknown
        runtime.llm_ledger.usage_missing = self.llm_usage_missing
        runtime.llm_ledger.unknown_sources = [
            source for source in self.prior_unknown_sources if source.startswith("llm:")
        ]
        runtime.seed_media_usage(self.media_snapshot())
        runtime.media_rate_snapshots = [
            dict(item) for item in self.media_snapshot().rate_snapshots[-20:]
        ]

    def replace_media(self, snapshot: AgentMediaUsageSnapshot) -> None:
        """Replace transient event totals with authoritative linked-task totals."""

        self.media_cost_cny = snapshot.known_cost_cny
        self.media_estimated_cost_cny = snapshot.estimated_cost_cny
        self.media_settled_cost_cny = snapshot.settled_cost_cny
        self.media_cost_unknown = snapshot.cost_unknown
        self.media_task_count = snapshot.task_count
        self.media_output_count = snapshot.output_count
        self.prior_unknown_sources = [
            source
            for source in self.prior_unknown_sources
            if source != "media:provider_rate_or_settlement"
            and not source.startswith("media_task:")
        ]
        self.prior_unknown_sources.extend(snapshot.unknown_task_sources)
        self.media_rate_snapshot = [dict(item) for item in snapshot.rate_snapshots[-20:]]

    def absorb_event(self, event: dict[str, Any]) -> None:
        usage = event.get("usage")
        if isinstance(usage, dict):
            try:
                self.input_tokens = max(
                    self.input_tokens, int(usage.get("input_tokens") or 0)
                )
                self.output_tokens = max(
                    self.output_tokens, int(usage.get("output_tokens") or 0)
                )
                self.llm_known_cost_cny = max(
                    self.llm_known_cost_cny,
                    float(usage.get("known_cost_cny") or 0.0),
                )
            except (TypeError, ValueError):
                pass
            self.llm_cost_unknown = self.llm_cost_unknown or bool(usage.get("cost_unknown"))
            self.llm_usage_missing = self.llm_usage_missing or bool(usage.get("usage_missing"))

        media_budget = event.get("media_budget")
        if not isinstance(media_budget, dict):
            return
        try:
            if "known_cost_cny" in media_budget:
                self.media_cost_cny = float(media_budget.get("known_cost_cny") or 0.0)
            if "estimated_cost_cny" in media_budget:
                self.media_estimated_cost_cny = float(
                    media_budget.get("estimated_cost_cny") or 0.0
                )
            if "settled_cost_cny" in media_budget:
                raw_settled = media_budget.get("settled_cost_cny")
                self.media_settled_cost_cny = (
                    float(raw_settled) if raw_settled is not None else None
                )
            if "task_count" in media_budget or "runs_started" in media_budget:
                self.media_task_count = int(
                    media_budget.get("task_count")
                    or media_budget.get("runs_started")
                    or 0
                )
            if "outputs_started" in media_budget or "runs_started" in media_budget:
                self.media_output_count = int(
                    media_budget.get("outputs_started")
                    or media_budget.get("runs_started")
                    or 0
                )
        except (TypeError, ValueError):
            pass
        if "has_unknown_cost" in media_budget:
            self.media_cost_unknown = bool(media_budget.get("has_unknown_cost"))
        if isinstance(media_budget.get("rate_snapshot"), list):
            self.media_rate_snapshot = [
                item
                for item in media_budget["rate_snapshot"][-20:]
                if isinstance(item, dict)
            ]
        if isinstance(media_budget.get("llm_rate"), dict):
            self.llm_rate_snapshot = dict(media_budget["llm_rate"])
        llm_usage = media_budget.get("llm")
        if isinstance(llm_usage, dict):
            self.llm_cost_unknown = self.llm_cost_unknown or bool(
                llm_usage.get("cost_unknown")
            )
            self.llm_usage_missing = self.llm_usage_missing or bool(
                llm_usage.get("usage_missing")
            )
            try:
                self.llm_known_cost_cny = max(
                    self.llm_known_cost_cny,
                    float(llm_usage.get("known_cost_cny") or 0.0),
                )
            except (TypeError, ValueError):
                pass
        joint = media_budget.get("joint")
        if isinstance(joint, dict):
            for source in joint.get("unknown_cost_sources") or []:
                text = str(source)
                if text and text not in self.prior_unknown_sources:
                    self.prior_unknown_sources.append(text)
            try:
                self.llm_known_cost_cny = max(
                    self.llm_known_cost_cny,
                    float(joint.get("incurred_llm_cny") or 0.0),
                )
            except (TypeError, ValueError):
                pass

    def persistence_values(
        self,
        *,
        llm_provider: str | None,
        llm_model: str | None,
        llm_config_version: int = 0,
    ) -> dict[str, Any]:
        return {
            **cumulative_usage_values(
                input_tokens=self.input_tokens,
                output_tokens=self.output_tokens,
                llm_usage_missing=self.llm_usage_missing,
                llm_known_cost=self.llm_known_cost_cny,
                llm_cost_unknown=self.llm_cost_unknown,
                known_media_cost=self.media_cost_cny,
                media_unknown=self.media_cost_unknown,
                media_task_count=self.media_task_count,
                media_output_count=self.media_output_count,
                media_estimated_cost=self.media_estimated_cost_cny,
                media_settled_cost=self.media_settled_cost_cny,
            ),
            **cumulative_usage_audit_values(
                prior_unknown_sources=self.prior_unknown_sources,
                prior_rate_snapshot=self.prior_rate_snapshot,
                media_unknown=self.media_cost_unknown,
                llm_usage_missing=self.llm_usage_missing,
                llm_cost_unknown=self.llm_cost_unknown,
                llm_provider=llm_provider,
                llm_model=llm_model,
                llm_config_version=llm_config_version,
                llm_rate_snapshot=self.llm_rate_snapshot,
                media_rate_snapshot=self.media_rate_snapshot,
            ),
        }
