"""Durable Agent media reservations and authoritative usage reconciliation."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

PAID_MEDIA_KINDS = frozenset(
    {
        "gen_image",
        "gen_video",
        "tts",
        "bgm",
        "remove_background",
        "outpaint",
        "upscale",
        "inpaint",
    }
)
MEDIA_RESERVATION_KEY = "agent_media_reservation"
MEDIA_RESERVATION_SCHEMA_VERSION = 1
MEDIA_TERMINAL_STATUSES = frozenset(
    {"success", "failed", "cancelled", "canceled", "cached", "skipped"}
)


def _nonnegative_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed < 0 or parsed != parsed or parsed in {float("inf"), float("-inf")}:
        return None
    return parsed


def _positive_int(value: Any, *, default: int = 1) -> int:
    try:
        return max(1, int(value or default))
    except (TypeError, ValueError):
        return max(1, int(default))


@dataclass(frozen=True)
class AgentMediaReservation:
    """The amount approved when one paid canvas task is enqueued."""

    outputs: int = 1
    estimated_cost_cny: float = 0.0
    cost_unknown: bool = False
    rate_snapshot: dict[str, Any] | None = None

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": MEDIA_RESERVATION_SCHEMA_VERSION,
            "outputs": _positive_int(self.outputs),
            "estimated_cost_cny": f"{max(0.0, float(self.estimated_cost_cny)):.6f}",
            "cost_unknown": bool(self.cost_unknown),
        }
        if isinstance(self.rate_snapshot, dict):
            payload["rate_snapshot"] = dict(self.rate_snapshot)
        return payload

    @classmethod
    def from_payload(
        cls,
        payload: Any,
        *,
        fallback_outputs: int = 1,
        missing_is_unknown: bool = False,
    ) -> AgentMediaReservation:
        if not isinstance(payload, dict):
            return cls(
                outputs=_positive_int(fallback_outputs),
                cost_unknown=missing_is_unknown,
            )
        estimate = _nonnegative_float(payload.get("estimated_cost_cny"))
        return cls(
            outputs=_positive_int(payload.get("outputs"), default=fallback_outputs),
            estimated_cost_cny=estimate or 0.0,
            cost_unknown=bool(payload.get("cost_unknown")),
            rate_snapshot=(
                dict(payload["rate_snapshot"])
                if isinstance(payload.get("rate_snapshot"), dict)
                else None
            ),
        )


def build_media_reservation(
    *,
    outputs: int,
    estimated_cost_cny: float,
    cost_unknown: bool,
    rate_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return AgentMediaReservation(
        outputs=outputs,
        estimated_cost_cny=estimated_cost_cny,
        cost_unknown=cost_unknown,
        rate_snapshot=rate_snapshot,
    ).to_payload()


def media_reservation_from_task(task: Any) -> AgentMediaReservation:
    input_json = getattr(task, "input_json", {})
    input_json = input_json if isinstance(input_json, dict) else {}
    return AgentMediaReservation.from_payload(
        input_json.get(MEDIA_RESERVATION_KEY),
        fallback_outputs=_positive_int(input_json.get("variant_count")),
        # Legacy linked paid tasks did not persist a reservation. Until the
        # provider settles them, treating their price as known zero would be
        # a fail-open approval decision.
        missing_is_unknown=MEDIA_RESERVATION_KEY not in input_json,
    )


def task_proven_zero_cost(task: Any, status: str | None = None) -> bool:
    normalized = str(status or getattr(task, "status", "") or "").lower()
    output_json = getattr(task, "output_json", {})
    output_json = output_json if isinstance(output_json, dict) else {}
    if output_json.get("provider_invoked") is False:
        return True
    return normalized in {"cached", "skipped"} or (
        normalized in {"cancelled", "canceled"}
        and getattr(task, "started_at", None) is None
    )


def task_settled_cost(task: Any) -> float | None:
    output_json = getattr(task, "output_json", {})
    if not isinstance(output_json, dict):
        return None
    return _nonnegative_float(output_json.get("cost_cny"))


@dataclass(frozen=True)
class AgentMediaUsageSnapshot:
    """One authoritative cumulative view derived from linked durable tasks."""

    known_cost_cny: float = 0.0
    estimated_cost_cny: float = 0.0
    settled_cost_cny: float | None = None
    cost_unknown: bool = False
    task_count: int = 0
    output_count: int = 0
    unknown_task_sources: tuple[str, ...] = ()
    rate_snapshots: tuple[dict[str, Any], ...] = ()


def aggregate_agent_media_usage(tasks: Iterable[Any]) -> AgentMediaUsageSnapshot:
    """Rebuild usage from task reservations and terminal worker evidence."""

    known_cost = 0.0
    estimated_cost = 0.0
    settled_cost = 0.0
    has_settlement = False
    task_count = 0
    output_count = 0
    unknown_sources: list[str] = []
    rate_snapshots: list[dict[str, Any]] = []

    for task in tasks:
        if str(getattr(task, "kind", "") or "") not in PAID_MEDIA_KINDS:
            continue
        reservation = media_reservation_from_task(task)
        if reservation.rate_snapshot:
            rate_snapshots.append(dict(reservation.rate_snapshot))
        # Preserve the amount that was presented at approval time for audit,
        # even when later worker evidence proves the actual charge was zero.
        estimated_cost += reservation.estimated_cost_cny
        status = str(getattr(task, "status", "") or "").lower()
        terminal = status in MEDIA_TERMINAL_STATUSES
        if terminal and task_proven_zero_cost(task, status):
            # A cache hit, skipped task, or cancellation before provider
            # invocation is a real zero settlement, not missing telemetry.
            has_settlement = True
            continue

        task_count += 1
        output_count += reservation.outputs
        actual_cost = task_settled_cost(task) if terminal else None
        if actual_cost is not None:
            known_cost += actual_cost
            settled_cost += actual_cost
            has_settlement = True
            continue

        known_cost += reservation.estimated_cost_cny
        if terminal or reservation.cost_unknown:
            unknown_sources.append(f"media_task:{getattr(task, 'id', 'unknown')}")

    return AgentMediaUsageSnapshot(
        known_cost_cny=round(known_cost, 6),
        estimated_cost_cny=round(estimated_cost, 6),
        settled_cost_cny=round(settled_cost, 6) if has_settlement else None,
        cost_unknown=bool(unknown_sources),
        task_count=task_count,
        output_count=output_count,
        unknown_task_sources=tuple(dict.fromkeys(unknown_sources)),
        rate_snapshots=tuple(rate_snapshots[-20:]),
    )


@dataclass
class AgentMediaLedger:
    """Mutable Runtime view using the same reservation/settlement semantics."""

    known_cost_cny: float = 0.0
    estimated_cost_cny: float = 0.0
    settled_cost_cny: float | None = None
    task_count: int = 0
    output_count: int = 0
    settled_unknown_sources: set[str] = field(default_factory=set)
    pending: dict[str, AgentMediaReservation] = field(default_factory=dict)

    @property
    def cost_unknown(self) -> bool:
        return bool(self.settled_unknown_sources) or any(
            reservation.cost_unknown for reservation in self.pending.values()
        )

    def seed(self, snapshot: AgentMediaUsageSnapshot) -> None:
        self.known_cost_cny = max(0.0, float(snapshot.known_cost_cny))
        self.estimated_cost_cny = max(0.0, float(snapshot.estimated_cost_cny))
        self.settled_cost_cny = snapshot.settled_cost_cny
        self.task_count = max(0, int(snapshot.task_count))
        self.output_count = max(0, int(snapshot.output_count))
        self.settled_unknown_sources = set(snapshot.unknown_task_sources)
        self.pending.clear()

    def reserve(self, task_id: str, reservation: AgentMediaReservation) -> None:
        if task_id in self.pending:
            return
        self.pending[task_id] = reservation
        self.known_cost_cny = round(
            self.known_cost_cny + reservation.estimated_cost_cny, 6
        )
        self.estimated_cost_cny = round(
            self.estimated_cost_cny + reservation.estimated_cost_cny, 6
        )
        self.task_count += 1
        self.output_count += reservation.outputs

    def settle(self, task_id: str, *, status: str, task: Any) -> None:
        reservation = self.pending.pop(task_id, None)
        if reservation is None:
            return
        if task_proven_zero_cost(task, status):
            self.known_cost_cny = max(
                0.0, self.known_cost_cny - reservation.estimated_cost_cny
            )
            self.task_count = max(0, self.task_count - 1)
            self.output_count = max(0, self.output_count - reservation.outputs)
            self.settled_cost_cny = float(self.settled_cost_cny or 0.0)
            return

        actual_cost = task_settled_cost(task)
        if actual_cost is not None:
            self.known_cost_cny = max(
                0.0,
                round(
                    self.known_cost_cny
                    - reservation.estimated_cost_cny
                    + actual_cost,
                    6,
                ),
            )
            self.settled_cost_cny = round(
                float(self.settled_cost_cny or 0.0) + actual_cost, 6
            )
            return
        self.settled_unknown_sources.add(f"media_task:{task_id}")
