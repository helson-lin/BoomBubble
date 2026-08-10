"""LLM usage semantics, rate snapshots and joint cost projection for Agent runs."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

UsageStatus = Literal["present", "missing", "partial"]

# Conservative output budget used when the LLM client does not send max_tokens.
DEFAULT_NEXT_OUTPUT_TOKEN_ESTIMATE = 2048


@dataclass
class UsageDelta:
    """One decide-step usage observation."""

    status: UsageStatus
    input_tokens: int = 0
    output_tokens: int = 0
    provider: str | None = None
    model: str | None = None


@dataclass
class LlmRate:
    provider: str
    model: str
    config_version: int = 0
    input_per_1k_tokens: float | None = None
    output_per_1k_tokens: float | None = None

    @property
    def known(self) -> bool:
        return (
            self.input_per_1k_tokens is not None
            and self.output_per_1k_tokens is not None
        )

    def to_snapshot(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "config_version": int(self.config_version or 0),
            "input_per_1k_tokens": self.input_per_1k_tokens,
            "output_per_1k_tokens": self.output_per_1k_tokens,
            "pricing": "known" if self.known else "unknown",
            "currency": "CNY",
        }


@dataclass
class LlmCostLedger:
    """Aggregates multi-step ReAct LLM usage without treating missing as zero."""

    input_tokens: int = 0
    output_tokens: int = 0
    known_cost_cny: float = 0.0
    usage_missing: bool = False
    rate_unknown: bool = False
    steps_with_usage: int = 0
    steps_missing_usage: int = 0
    rate: LlmRate | None = None
    unknown_sources: list[str] = field(default_factory=list)

    def record(self, delta: UsageDelta, rate: LlmRate | None = None) -> None:
        if rate is not None:
            self.rate = rate
        if delta.status == "missing":
            self.usage_missing = True
            self.steps_missing_usage += 1
            self._note_unknown("llm:usage_missing")
            return
        if delta.status == "partial":
            self.usage_missing = True
            self.steps_missing_usage += 1
            self._note_unknown("llm:usage_partial")
        self.steps_with_usage += 1
        self.input_tokens += max(0, int(delta.input_tokens or 0))
        self.output_tokens += max(0, int(delta.output_tokens or 0))
        active_rate = rate or self.rate
        if active_rate is None or not active_rate.known:
            self.rate_unknown = True
            source = (
                f"llm:{active_rate.provider}/{active_rate.model}"
                if active_rate is not None
                else "llm:rate_unknown"
            )
            self._note_unknown(source)
            return
        step_cost = estimate_llm_cost_cny(
            input_tokens=delta.input_tokens,
            output_tokens=delta.output_tokens,
            rate=active_rate,
        )
        if step_cost is None:
            self.rate_unknown = True
            self._note_unknown(f"llm:{active_rate.provider}/{active_rate.model}")
        else:
            self.known_cost_cny = round(self.known_cost_cny + step_cost, 6)

    def _note_unknown(self, source: str) -> None:
        if source not in self.unknown_sources:
            self.unknown_sources.append(source)

    @property
    def cost_unknown(self) -> bool:
        return self.usage_missing or self.rate_unknown

    def usage_payload(self) -> dict[str, Any]:
        return {
            "input_tokens": int(self.input_tokens),
            "output_tokens": int(self.output_tokens),
            "usage_missing": bool(self.usage_missing),
            "steps_with_usage": int(self.steps_with_usage),
            "steps_missing_usage": int(self.steps_missing_usage),
            "known_cost_cny": round(self.known_cost_cny, 6),
            "cost_unknown": self.cost_unknown,
        }


def parse_usage_delta(meta: dict[str, Any] | None) -> UsageDelta:
    """Distinguish real zero-token usage from a provider that omitted usage."""

    if not isinstance(meta, dict):
        return UsageDelta(status="missing")
    usage = meta.get("usage")
    explicit = meta.get("usage_present")
    if explicit is False:
        return UsageDelta(
            status="missing",
            provider=_as_str(meta.get("provider")),
            model=_as_str(meta.get("model")),
        )
    if not isinstance(usage, dict):
        return UsageDelta(
            status="missing",
            provider=_as_str(meta.get("provider")),
            model=_as_str(meta.get("model")),
        )

    prompt = usage.get("prompt_tokens")
    if prompt is None:
        prompt = usage.get("input_tokens")
    completion = usage.get("completion_tokens")
    if completion is None:
        completion = usage.get("output_tokens")

    # usage_present True with explicit zeros is a real zero-token response.
    if explicit is True:
        return UsageDelta(
            status="present",
            input_tokens=_as_nonneg_int(prompt),
            output_tokens=_as_nonneg_int(completion),
            provider=_as_str(meta.get("provider")),
            model=_as_str(meta.get("model")),
        )

    # Without the explicit flag, only treat usage as present when at least one
    # recognized token field was returned (including a literal 0).
    has_prompt = prompt is not None
    has_completion = completion is not None
    if not has_prompt and not has_completion:
        return UsageDelta(
            status="missing",
            provider=_as_str(meta.get("provider")),
            model=_as_str(meta.get("model")),
        )
    if has_prompt ^ has_completion:
        return UsageDelta(
            status="partial",
            input_tokens=_as_nonneg_int(prompt),
            output_tokens=_as_nonneg_int(completion),
            provider=_as_str(meta.get("provider")),
            model=_as_str(meta.get("model")),
        )
    return UsageDelta(
        status="present",
        input_tokens=_as_nonneg_int(prompt),
        output_tokens=_as_nonneg_int(completion),
        provider=_as_str(meta.get("provider")),
        model=_as_str(meta.get("model")),
    )


def resolve_llm_rate(
    *,
    provider: str | None,
    model: str | None,
    config_version: int = 0,
    provider_configs: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> LlmRate:
    """Resolve admin-configured LLM CNY rates; missing rates stay unknown."""

    provider_name = str(provider or "").strip() or "unknown"
    model_name = str(model or "").strip() or "unknown"
    rate = LlmRate(
        provider=provider_name,
        model=model_name,
        config_version=int(config_version or 0),
    )
    configs = provider_configs or {}
    config = configs.get((provider_name, "llm")) or {}
    pricing = config.get("pricing") if isinstance(config.get("pricing"), dict) else {}
    model_rate = (
        pricing.get(model_name) if isinstance(pricing.get(model_name), dict) else pricing
    )
    if not isinstance(model_rate, dict):
        return rate
    rate.input_per_1k_tokens = _as_optional_float(
        model_rate.get("input_per_1k_tokens")
        if model_rate.get("input_per_1k_tokens") is not None
        else model_rate.get("input_cny_per_1k")
    )
    rate.output_per_1k_tokens = _as_optional_float(
        model_rate.get("output_per_1k_tokens")
        if model_rate.get("output_per_1k_tokens") is not None
        else model_rate.get("output_cny_per_1k")
    )
    return rate


def estimate_llm_cost_cny(
    *,
    input_tokens: int,
    output_tokens: int,
    rate: LlmRate | None,
) -> float | None:
    if rate is None or not rate.known:
        return None
    assert rate.input_per_1k_tokens is not None
    assert rate.output_per_1k_tokens is not None
    cost = (
        max(0, int(input_tokens)) / 1000.0 * float(rate.input_per_1k_tokens)
        + max(0, int(output_tokens)) / 1000.0 * float(rate.output_per_1k_tokens)
    )
    return round(cost, 6)


def estimate_next_llm_step(
    *,
    context_chars: int,
    rate: LlmRate | None,
    max_output_tokens: int = DEFAULT_NEXT_OUTPUT_TOKEN_ESTIMATE,
) -> dict[str, Any]:
    """Estimate the next decide-step cost from context size and max output."""

    estimated_input = max(1, int(round(max(0, context_chars) / 4)))
    estimated_output = max(1, int(max_output_tokens))
    cost = estimate_llm_cost_cny(
        input_tokens=estimated_input,
        output_tokens=estimated_output,
        rate=rate,
    )
    return {
        "estimated_input_tokens": estimated_input,
        "estimated_output_tokens": estimated_output,
        "known_cost_cny": cost if cost is not None else 0.0,
        "cost_cny": cost,
        "cost_unknown": cost is None,
        "rate": rate.to_snapshot() if rate is not None else None,
    }


def project_joint_cost(
    *,
    incurred_llm_cny: float,
    next_llm_estimate_cny: float | None,
    next_llm_unknown: bool,
    incurred_media_cny: float,
    next_media_estimate_cny: float | None,
    next_media_unknown: bool,
    other_unknown_sources: list[str] | None = None,
) -> dict[str, Any]:
    """Build the cumulative projection used for joint confirmation."""

    known_total = (
        max(0.0, float(incurred_llm_cny or 0.0))
        + max(0.0, float(next_llm_estimate_cny or 0.0))
        + max(0.0, float(incurred_media_cny or 0.0))
        + max(0.0, float(next_media_estimate_cny or 0.0))
    )
    unknown_sources: list[str] = []
    if next_llm_unknown:
        unknown_sources.append("llm:next_step")
    if next_media_unknown:
        unknown_sources.append("media:next_step")
    for source in other_unknown_sources or []:
        if source and source not in unknown_sources:
            unknown_sources.append(str(source))
    return {
        "incurred_llm_cny": round(float(incurred_llm_cny or 0.0), 6),
        "next_llm_estimate_cny": (
            round(float(next_llm_estimate_cny), 6)
            if next_llm_estimate_cny is not None
            else None
        ),
        "incurred_media_cny": round(float(incurred_media_cny or 0.0), 6),
        "next_media_estimate_cny": (
            round(float(next_media_estimate_cny), 6)
            if next_media_estimate_cny is not None
            else None
        ),
        "total_known_cost_cny": round(known_total, 6),
        "has_unknown_cost": bool(unknown_sources),
        "unknown_cost_sources": unknown_sources,
    }


def requires_cost_confirmation(
    projection: dict[str, Any],
    *,
    confirmation_cny: float,
    # Media/LLM unknown still requires confirmation for paid tool submits.
    # Pure next-LLM unknown without rates is handled by the caller.
    treat_unknown_as_confirmation: bool = True,
) -> bool:
    known = float(projection.get("total_known_cost_cny") or 0.0)
    if known > float(confirmation_cny):
        return True
    if treat_unknown_as_confirmation and projection.get("has_unknown_cost"):
        return True
    return False


def decimal_or_none(value: float | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(round(float(value), 6)))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _as_nonneg_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _as_optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_str(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None
