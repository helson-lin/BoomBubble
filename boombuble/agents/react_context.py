"""Pure context selection for the single ReAct runtime."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

_IMAGE_NODE_KINDS = frozenset(
    {
        "gen_image",
        "image_asset",
        "remove_background",
        "outpaint",
        "upscale",
        "inpaint",
    }
)
_VIDEO_NODE_KINDS = frozenset({"gen_video", "video_asset", "publish_video"})
_IMAGE_SUFFIXES = frozenset({".avif", ".gif", ".heic", ".jpeg", ".jpg", ".png", ".webp"})


@dataclass(frozen=True)
class VisualCandidate:
    source: str
    source_id: str
    uri: str
    selection_reason: str
    priority: int
    order: int
    kind: str = "image"
    title: str = ""
    recency: float = 0.0

    def runtime_descriptor(self) -> dict[str, str]:
        return {
            "source": self.source,
            "source_id": self.source_id,
            "selection_reason": self.selection_reason,
            "kind": self.kind,
            **({"title": self.title} if self.title else {}),
            "uri": self.uri,
        }


def _looks_like_image(asset: dict[str, Any]) -> bool:
    kind = str(asset.get("kind") or "").lower()
    mime_type = str(asset.get("mime_type") or asset.get("mimeType") or "").lower()
    uri = str(asset.get("uri") or "")
    suffix = PurePosixPath(urlsplit(uri).path).suffix.lower()
    return (
        kind in {"image", "reference_image"}
        or mime_type.startswith("image/")
        or suffix in _IMAGE_SUFFIXES
    )


def _node_visual_uri(node: dict[str, Any]) -> str:
    kind = str(node.get("kind") or "")
    preview_kind = str(node.get("previewKind") or "")
    if preview_kind == "image" or kind in _IMAGE_NODE_KINDS:
        return str(
            node.get("outputUri") or node.get("remoteUrl") or node.get("previewUrl") or ""
        ).strip()
    if kind in _VIDEO_NODE_KINDS:
        return str(
            node.get("thumbnailUri") or node.get("posterUri") or node.get("coverUri") or ""
        ).strip()
    return ""


def _node_recency(node: dict[str, Any]) -> float:
    history = node.get("runHistory")
    values: list[Any] = []
    if isinstance(history, list):
        values.extend(
            item.get("createdAt")
            for item in history
            if isinstance(item, dict) and item.get("createdAt")
        )
    values.extend([node.get("updatedAt"), node.get("createdAt")])
    parsed_values: list[float] = []
    for raw in values:
        text = str(raw or "").strip()
        if not text:
            continue
        try:
            parsed_values.append(
                datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC).timestamp()
            )
        except ValueError:
            continue
    return max(parsed_values, default=0.0)


class VisualContextSelector:
    """Select only goal-relevant visual candidates before URI resolution."""

    def __init__(
        self,
        *,
        graph: dict[str, Any],
        project_images: list[Any] | None = None,
        turn_assets: list[dict[str, Any]] | None = None,
        goal: str = "",
        target_node_ids: set[str] | None = None,
        inspection_node_id: str | None = None,
        max_inputs: int = 9,
        fallback_generated_limit: int = 3,
    ) -> None:
        self.graph = graph if isinstance(graph, dict) else {}
        self.project_images = list(project_images or [])
        self.turn_assets = [dict(item) for item in (turn_assets or []) if isinstance(item, dict)]
        self.goal = str(goal or "").casefold()
        self.target_node_ids = {str(item) for item in (target_node_ids or set()) if str(item)}
        self.inspection_node_id = str(inspection_node_id or "").strip() or None
        self.max_inputs = max(1, min(9, int(max_inputs)))
        self.fallback_generated_limit = max(0, int(fallback_generated_limit))

    def _nodes(self) -> list[dict[str, Any]]:
        return [item for item in self.graph.get("nodes") or [] if isinstance(item, dict)]

    def _goal_targets(self, nodes: list[dict[str, Any]]) -> set[str]:
        targets = set(self.target_node_ids)
        if self.inspection_node_id:
            targets.add(self.inspection_node_id)
        if not self.goal:
            return targets
        for node in nodes:
            node_id = str(node.get("id") or "")
            title = str(node.get("title") or "").strip().casefold()
            if (len(node_id) >= 2 and node_id.casefold() in self.goal) or (
                len(title) >= 2 and title in self.goal
            ):
                targets.add(node_id)
        return targets

    def _upstream_ids(self, targets: set[str]) -> set[str]:
        upstream: set[str] = set()
        frontier = set(targets)
        edges = [item for item in self.graph.get("edges") or [] if isinstance(item, dict)]
        while frontier:
            next_frontier: set[str] = set()
            for edge in edges:
                source = str(edge.get("from") or "")
                target = str(edge.get("to") or "")
                if (
                    target in frontier
                    and source
                    and source not in targets
                    and source not in upstream
                ):
                    upstream.add(source)
                    next_frontier.add(source)
            frontier = next_frontier
        return upstream

    def select(self, *, inspection_only: bool = False) -> list[dict[str, str]]:
        nodes = self._nodes()
        targets = self._goal_targets(nodes)
        upstream = self._upstream_ids(targets)
        candidates: list[VisualCandidate] = []
        order = 0

        if not inspection_only:
            for index, asset in enumerate(self.turn_assets):
                if not _looks_like_image(asset):
                    continue
                uri = str(asset.get("uri") or "").strip()
                if not uri:
                    continue
                candidates.append(
                    VisualCandidate(
                        source=(
                            "skill_reference"
                            if asset.get("source") == "skill_reference"
                            else "user_explicit"
                        ),
                        source_id=str(asset.get("asset_id") or asset.get("id") or index),
                        uri=uri,
                        selection_reason=(
                            "active_skill_reference"
                            if asset.get("source") == "skill_reference"
                            else "user_explicit_attachment"
                        ),
                        priority=1 if asset.get("source") == "skill_reference" else 0,
                        order=order,
                        title=str(asset.get("name") or ""),
                    )
                )
                order += 1

        generated: list[VisualCandidate] = []
        for node in nodes:
            if str(node.get("status") or "") != "success":
                continue
            node_id = str(node.get("id") or "")
            uri = _node_visual_uri(node)
            if not node_id or not uri:
                continue
            if self.inspection_node_id == node_id:
                reason, priority = "inspected_node", 1
            elif node_id in targets:
                reason, priority = "requested_target", 2
            elif node_id in upstream:
                reason, priority = "upstream_of_target", 3
            else:
                reason, priority = "recent_success", 5
            generated.append(
                VisualCandidate(
                    source="generated_node",
                    source_id=node_id,
                    uri=uri,
                    selection_reason=reason,
                    priority=priority,
                    order=order,
                    kind=str(node.get("kind") or "image"),
                    title=str(node.get("title") or ""),
                    recency=_node_recency(node),
                )
            )
            order += 1

        if inspection_only:
            generated = [item for item in generated if item.source_id == self.inspection_node_id]
        else:
            focused = [item for item in generated if item.priority < 5]
            recent = sorted(
                (item for item in generated if item.priority == 5),
                key=lambda item: (-item.recency, item.order),
            )[: self.fallback_generated_limit]
            candidates.extend(focused)
            candidates.extend(recent)
            for index, raw_uri in enumerate(self.project_images[:2]):
                uri = str(raw_uri or "").strip()
                if not uri:
                    continue
                candidates.append(
                    VisualCandidate(
                        source="project_reference",
                        source_id=str(index),
                        uri=uri,
                        selection_reason="project_reference_fallback",
                        priority=6,
                        order=order,
                    )
                )
                order += 1
        candidates.extend(generated if inspection_only else [])

        selected: list[dict[str, str]] = []
        seen_uris: set[str] = set()
        for candidate in sorted(
            candidates,
            key=lambda item: (item.priority, -item.recency, item.order),
        ):
            if candidate.uri in seen_uris:
                continue
            seen_uris.add(candidate.uri)
            selected.append(candidate.runtime_descriptor())
            if len(selected) >= self.max_inputs:
                break
        return selected


def checkpoint_asset_refs(assets: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Keep stable asset identity for resume without bytes or signed query strings."""

    refs: list[dict[str, str]] = []
    for index, asset in enumerate(assets[:10]):
        if not isinstance(asset, dict):
            continue
        uri = str(asset.get("uri") or "").strip()
        if not uri or uri.startswith("data:"):
            continue
        parsed = urlsplit(uri)
        stable_uri = uri
        if parsed.scheme in {"http", "https"}:
            stable_uri = parsed._replace(query="", fragment="").geturl()
        refs.append(
            {
                "uri": stable_uri[:1000],
                "name": str(asset.get("name") or f"asset-{index + 1}")[:200],
                "mime_type": str(asset.get("mime_type") or asset.get("mimeType") or "")[:120],
                "kind": str(asset.get("kind") or "")[:40],
                **(
                    {"source": str(asset.get("source"))[:40]}
                    if asset.get("source")
                    else {}
                ),
                **(
                    {"asset_id": str(asset.get("asset_id") or asset.get("id"))[:120]}
                    if asset.get("asset_id") or asset.get("id")
                    else {}
                ),
            }
        )
    return refs
