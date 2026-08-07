"""Canvas orchestration service.

Agent 编排画布的统一入口：对 job.meta.free_graph 做节点 / 连线的细粒度
读写（创建项目画布、添加/更新节点、配置连线、查询状态）。路由端点与
React Agent 工具都调用本服务，保证行为一致。
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.db.models import CanvasEdge, CanvasGraph, CanvasNode, VideoJob
from boombuble.media.visual_style import (
    has_explicit_style_lock,
    looks_like_character_reference,
)

NODE_KINDS = ("gen_image", "gen_video", "tts", "text")
DEFAULT_TITLES = {
    "gen_image": "生图",
    "gen_video": "生视频",
    "tts": "配音",
    "text": "文本",
}
# snake_case API fields → camelCase free-graph node fields (frontend format)
_FIELD_MAP: dict[str, str] = {
    "aspect_ratio": "aspectRatio",
    "image_size": "imageSize",
    "video_resolution": "videoResolution",
    "video_mode": "videoMode",
    "duration_sec": "durationSec",
    "reference_uris": "referenceUris",
    "style_lock": "styleLock",
    "reference_role": "referenceRole",
    "camera_control": "cameraControl",
    "variant_count": "variantCount",
    "selected_variant_id": "selectedVariantId",
    "model_provider": "modelProvider",
}


def _node_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize an API node payload into the free-graph node shape."""
    node: dict[str, Any] = {}
    for key, value in raw.items():
        if value is None:
            continue
        node[_FIELD_MAP.get(key, key)] = value
    return node


def _canonical_node(node: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(node.get("id") or f"fn_{uuid.uuid4().hex[:8]}"),
    }
    # Keep merge patches sparse.  Previously a status-only update reset the
    # node to x=0/y=0 and erased its prompt because missing fields were given
    # defaults before merging.
    if "x" in node:
        out["x"] = float(node.get("x") or 0)
    if "y" in node:
        out["y"] = float(node.get("y") or 0)
    if "prompt" in node:
        out["prompt"] = str(node.get("prompt") or "")
    if "content" in node:
        out["content"] = str(node.get("content") or "")
    # kind / title only when explicitly provided — a merge patch must never
    # clobber the existing node's kind with a default.
    if node.get("kind"):
        out["kind"] = str(node["kind"])
    if node.get("title"):
        out["title"] = str(node["title"])
    for field in (
        "model",
        "modelProvider",
        "content",
        "aspectRatio",
        "imageSize",
        "videoResolution",
        "videoMode",
        "durationSec",
        "provider",
        "voice",
        "status",
        "message",
        "previewUrl",
        "previewKind",
        "remoteUrl",
        "outputUri",
        "artifactIds",
        "referenceUris",
        "styleLock",
        "referenceRole",
        "cameraControl",
        "variantCount",
        "variants",
        "selectedVariantId",
    ):
        if node.get(field) is not None:
            out[field] = node[field]
    return out


class CanvasService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _load_job(self, job_id: uuid.UUID) -> VideoJob:
        from sqlalchemy import select

        row = (
            await self.session.execute(select(VideoJob).where(VideoJob.id == job_id))
        ).scalar_one_or_none()
        if row is None:
            raise LookupError("job not found")
        meta = row.meta if isinstance(row.meta, dict) else {}
        if (meta.get("work_mode") or "pipeline") not in ("free", "agent"):
            raise ValueError("job is not canvas mode")
        return row

    @staticmethod
    def _graph_of(job: VideoJob) -> dict[str, Any]:
        meta = job.meta if isinstance(job.meta, dict) else {}
        graph = meta.get("free_graph") or {}
        if not isinstance(graph, dict):
            graph = {}
        nodes: list[dict[str, Any]] = []
        for raw_node in graph.get("nodes") or []:
            if not isinstance(raw_node, dict):
                continue
            node = dict(raw_node)
            kind = str(node.get("kind") or "")
            if kind in ("gen_image", "gen_video"):
                node.setdefault("variantCount", 1)
            if kind == "gen_video":
                # Agent-created nodes may omit the mode. Keep a real, visible
                # default so the inspector can switch among first/last frame
                # and reference-video modes immediately.
                node.setdefault("videoMode", "first_frame")
                node.setdefault("videoResolution", "720p")
                node.setdefault("durationSec", 10)
            nodes.append(node)
        return {
            "nodes": nodes,
            "edges": [e for e in graph.get("edges") or [] if isinstance(e, dict)],
            "styleLock": str(
                graph.get("styleLock") or graph.get("style_lock") or ""
            ).strip()
            or None,
        }

    async def _commit_graph(
        self,
        job: VideoJob,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        style_lock: str | None = None,
    ) -> dict[str, Any]:
        meta = dict(job.meta or {})
        previous = meta.get("free_graph") if isinstance(meta.get("free_graph"), dict) else {}
        requested_style_lock = str(style_lock or "").strip() or None
        previous_style_lock = str(previous.get("styleLock") or "").strip() or None
        resolved_style_lock = (
            requested_style_lock
            if has_explicit_style_lock(requested_style_lock)
            else previous_style_lock
            if has_explicit_style_lock(previous_style_lock)
            else None
        )
        graph: dict[str, Any] = {"nodes": nodes, "edges": edges}
        if resolved_style_lock:
            graph["styleLock"] = resolved_style_lock
        meta["free_graph"] = graph
        job.meta = meta
        await self._persist_normalized_graph(job, nodes, edges, resolved_style_lock)
        await self.session.commit()
        return graph

    async def _persist_normalized_graph(
        self,
        job: VideoJob,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        style_lock: str | None,
    ) -> None:
        """Mirror the current JSON graph into queryable normalized tables."""

        # Unit tests use a tiny session double for the legacy JSON behavior.
        # Production always uses AsyncSession, where the normalized mirror is
        # available after migration 004.
        if not isinstance(self.session, AsyncSession):
            return
        graph = await self.session.scalar(
            select(CanvasGraph).where(
                CanvasGraph.project_id == job.project_id,
                CanvasGraph.version == 1,
            )
        )
        if graph is None:
            graph = CanvasGraph(project_id=job.project_id, version=1, style_lock=style_lock)
            self.session.add(graph)
            await self.session.flush()
        else:
            graph.style_lock = style_lock
            await self.session.execute(delete(CanvasNode).where(CanvasNode.graph_id == graph.id))
            await self.session.execute(delete(CanvasEdge).where(CanvasEdge.graph_id == graph.id))
        for node in nodes:
            if not isinstance(node, dict):
                continue
            client_id = str(node.get("id") or "")
            if not client_id:
                continue
            self.session.add(
                CanvasNode(
                    graph_id=graph.id,
                    client_id=client_id,
                    node_type=str(node.get("kind") or "text"),
                    title=str(node.get("title") or "") or None,
                    config_json=dict(node),
                    status=str(node.get("status") or "idle"),
                    position_x=float(node.get("x") or 0),
                    position_y=float(node.get("y") or 0),
                )
            )
        for edge in edges:
            if not isinstance(edge, dict):
                continue
            self.session.add(
                CanvasEdge(
                    graph_id=graph.id,
                    client_id=str(edge.get("id") or ""),
                    from_node_id=str(edge.get("from") or ""),
                    to_node_id=str(edge.get("to") or ""),
                )
            )

    async def get_graph(self, job_id: uuid.UUID) -> dict[str, Any]:
        job = await self._load_job(job_id)
        return {"job_id": str(job_id), **self._graph_of(job)}

    async def replace_graph(
        self,
        job_id: uuid.UUID,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        style_lock: str | None = None,
    ) -> dict[str, Any]:
        job = await self._load_job(job_id)
        previous_graph = self._graph_of(job)
        canon_nodes: list[dict[str, Any]] = []
        requested_style_lock = str(style_lock or "").strip() or None
        stored_style_lock = previous_graph.get("styleLock")
        resolved_style_lock = (
            requested_style_lock
            if has_explicit_style_lock(requested_style_lock)
            else stored_style_lock
            if has_explicit_style_lock(stored_style_lock)
            else next(
                (
                    str(n.get("styleLock") or "").strip()
                    for n in nodes
                    if isinstance(n, dict)
                    and has_explicit_style_lock(n.get("styleLock"))
                ),
                None,
            )
        )
        for n in nodes:
            node = _canonical_node(n)
            node.setdefault("kind", "text")
            node.setdefault("title", DEFAULT_TITLES.get(node["kind"], node["kind"]))
            node.setdefault("x", 48.0 + len(canon_nodes) * 256.0)
            node.setdefault("y", 56.0)
            node.setdefault("prompt", "")
            if node.get("kind") in ("gen_image", "gen_video"):
                node.setdefault("variantCount", 1)
            if node.get("kind") == "gen_video":
                node.setdefault("videoMode", "first_frame")
                node.setdefault("videoResolution", "720p")
                node.setdefault("durationSec", 10)
            if node.get("kind") in ("gen_image", "gen_video"):
                if not node.get("referenceRole") and looks_like_character_reference(
                    node.get("title"), node.get("prompt")
                ):
                    node["referenceRole"] = "character"
                if resolved_style_lock:
                    node["styleLock"] = resolved_style_lock
            canon_nodes.append(node)
        canon_edges: list[dict[str, Any]] = []
        for edge in edges:
            edge_id = str(
                edge.get("id")
                or f"e_{edge.get('from')}_{edge.get('to')}"
            )
            canon_edges.append(
                {
                    "id": edge_id,
                    "from": str(edge.get("from") or ""),
                    "to": str(edge.get("to") or ""),
                }
            )
        return await self._commit_graph(
            job, canon_nodes, canon_edges, style_lock=resolved_style_lock
        )

    async def upsert_node(
        self, job_id: uuid.UUID, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Add a node, or merge-update it in place when id already exists."""
        job = await self._load_job(job_id)
        graph = self._graph_of(job)
        node = _canonical_node(_node_payload(payload))
        existing_style_lock = str(graph.get("styleLock") or "").strip() or None
        if node.get("kind") in ("gen_image", "gen_video") and not node.get("referenceRole"):
            if looks_like_character_reference(node.get("title"), node.get("prompt")):
                node["referenceRole"] = "character"
        if node.get("kind") in ("gen_image", "gen_video") and not node.get("styleLock"):
            if has_explicit_style_lock(existing_style_lock):
                node["styleLock"] = existing_style_lock
        elif (
            node.get("kind") in ("gen_image", "gen_video")
            and not has_explicit_style_lock(node.get("styleLock"))
            and has_explicit_style_lock(existing_style_lock)
        ):
            node["styleLock"] = existing_style_lock
        node_id = node["id"]
        existing = next((n for n in graph["nodes"] if n.get("id") == node_id), None)
        if existing is not None:
            nodes = [
                {**n, **node} if n.get("id") == node_id else n
                for n in graph["nodes"]
            ]
        else:
            node.setdefault("kind", "text")
            node.setdefault("title", DEFAULT_TITLES.get(node["kind"], node["kind"]))
            # Agent tool calls generally omit layout. Give each new node a
            # visible, non-overlapping default position.
            node.setdefault("x", 48.0 + len(graph["nodes"]) * 256.0)
            node.setdefault("y", 56.0)
            node.setdefault("prompt", "")
            if node.get("kind") in ("gen_image", "gen_video"):
                node.setdefault("variantCount", 1)
            nodes = [*graph["nodes"], node]
        return await self._commit_graph(
            job,
            nodes,
            graph["edges"],
            style_lock=(
                existing_style_lock
                if has_explicit_style_lock(existing_style_lock)
                else node.get("styleLock")
                if has_explicit_style_lock(node.get("styleLock"))
                else None
            ),
        )

    async def set_style_lock(
        self, job_id: uuid.UUID, style_lock: str, *, graph: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Persist the project visual language and propagate it to media nodes."""

        lock = str(style_lock or "").strip()
        if not lock:
            raise ValueError("style_lock is required")
        job = await self._load_job(job_id)
        current = graph or self._graph_of(job)
        nodes = [
            {
                **node,
                **(
                    {"styleLock": lock}
                    if node.get("kind") in ("gen_image", "gen_video")
                    else {}
                ),
            }
            for node in current["nodes"]
        ]
        return await self._commit_graph(job, nodes, current["edges"], style_lock=lock)

    async def delete_node(self, job_id: uuid.UUID, node_id: str) -> dict[str, Any]:
        job = await self._load_job(job_id)
        graph = self._graph_of(job)
        nodes = [n for n in graph["nodes"] if n.get("id") != node_id]
        edges = [
            e
            for e in graph["edges"]
            if e.get("from") != node_id and e.get("to") != node_id
        ]
        return await self._commit_graph(job, nodes, edges)

    async def add_edge(
        self, job_id: uuid.UUID, from_id: str, to_id: str, edge_id: str | None = None
    ) -> dict[str, Any]:
        job = await self._load_job(job_id)
        graph = self._graph_of(job)
        node_ids = {n.get("id") for n in graph["nodes"]}
        if from_id not in node_ids or to_id not in node_ids:
            raise ValueError("edge references unknown node")
        if from_id == to_id:
            raise ValueError("self-loop edge is not allowed")
        existing = {
            (e.get("from"), e.get("to")) for e in graph["edges"]
        }
        if (from_id, to_id) in existing:
            raise ValueError("edge already exists")
        edges = [
            *graph["edges"],
            {
                "id": edge_id or f"e_{from_id}_{to_id}",
                "from": from_id,
                "to": to_id,
            },
        ]
        return await self._commit_graph(job, graph["nodes"], edges)

    async def delete_edge(self, job_id: uuid.UUID, edge_id: str) -> dict[str, Any]:
        job = await self._load_job(job_id)
        graph = self._graph_of(job)
        edges = [e for e in graph["edges"] if e.get("id") != edge_id]
        return await self._commit_graph(job, graph["nodes"], edges)
