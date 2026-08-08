"""Canvas orchestration service.

Agent 编排画布的统一入口：对 job.meta.free_graph 做节点 / 连线的细粒度
读写（创建项目画布、添加/更新节点、配置连线、查询状态）。路由端点与
React Agent 工具都调用本服务，保证行为一致。
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from boombuble.db.models import CanvasEdge, CanvasGraph, CanvasNode, Project, VideoJob
from boombuble.media.visual_style import (
    has_explicit_style_lock,
    looks_like_character_reference,
)
from boombuble.orchestrator.canvas_ports import (
    CanvasGraphValidationError,
    normalize_graph_edges,
)

NODE_KINDS = ("gen_image", "gen_video", "tts", "text")
MAX_GRAPH_REVISIONS = 30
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
        "locked",
        "inputFingerprint",
        "cacheHit",
        "cacheSourceRunId",
        "runHistory",
    ):
        if node.get(field) is not None:
            out[field] = node[field]
    return out


class CanvasRevisionConflict(ValueError):
    """Raised when a stale full-graph save would overwrite newer data."""

    def __init__(self, expected: int, actual: int) -> None:
        super().__init__(f"canvas revision conflict: expected {expected}, current {actual}")
        self.expected = expected
        self.actual = actual


def _graph_digest(graph: dict[str, Any]) -> str:
    payload = {
        "nodes": graph.get("nodes") or [],
        "edges": graph.get("edges") or [],
        "styleLock": graph.get("styleLock") or None,
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


_RUNTIME_NODE_FIELDS = {
    "status",
    "message",
    "previewUrl",
    "previewKind",
    "remoteUrl",
    "outputUri",
    "artifactIds",
    "variants",
    "selectedVariantId",
    "inputFingerprint",
    "cacheHit",
    "cacheSourceRunId",
    "runHistory",
}


def _locked_editable_projection(node: dict[str, Any]) -> dict[str, Any]:
    """Fields that may not change while a node is locked (position is allowed)."""

    return {
        key: value
        for key, value in node.items()
        if key not in _RUNTIME_NODE_FIELDS and key not in {"x", "y", "locked"}
    }


class CanvasService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _load_job(self, job_id: uuid.UUID, *, for_update: bool = False) -> VideoJob:
        from sqlalchemy import select

        statement = select(VideoJob).where(VideoJob.id == job_id)
        row = (await self.session.execute(statement)).scalar_one_or_none()
        if row is None:
            raise LookupError("job not found")
        if for_update and isinstance(self.session, AsyncSession):
            # Canvas revisions are project-scoped. Serializing on the project
            # prevents two jobs in the same project from claiming one version.
            await self.session.execute(
                select(Project.id)
                .where(Project.id == row.project_id)
                .with_for_update()
            )
            row = (
                await self.session.execute(
                    statement.execution_options(populate_existing=True)
                )
            ).scalar_one()
        meta = row.meta if isinstance(row.meta, dict) else {}
        if (meta.get("work_mode") or "pipeline") not in ("free", "agent"):
            raise ValueError("job is not canvas mode")
        return row

    async def _project_revision(self, job: VideoJob) -> int:
        meta_revision = int((job.meta or {}).get("free_graph_revision") or 1)
        if not isinstance(self.session, AsyncSession):
            return meta_revision
        stored = await self.session.scalar(
            select(func.max(CanvasGraph.version)).where(
                CanvasGraph.project_id == job.project_id
            )
        )
        return max(meta_revision, int(stored or 1))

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
        raw_edges = [e for e in graph.get("edges") or [] if isinstance(e, dict)]
        try:
            normalized_edges = normalize_graph_edges(nodes, raw_edges)
        except CanvasGraphValidationError:
            # Keep malformed legacy edges readable so an administrator can
            # remove or repair them. Any new save or execution still performs
            # strict validation and will return the structured errors.
            normalized_edges = raw_edges
        return {
            "nodes": nodes,
            "edges": normalized_edges,
            "styleLock": str(
                graph.get("styleLock") or graph.get("style_lock") or ""
            ).strip()
            or None,
            "revision": int(meta.get("free_graph_revision") or 1),
        }

    async def _commit_graph(
        self,
        job: VideoJob,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        style_lock: str | None = None,
        *,
        base_revision: int | None = None,
        reason: str = "edit",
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
        current_revision = await self._project_revision(job)
        if base_revision is not None and base_revision != current_revision:
            raise CanvasRevisionConflict(base_revision, current_revision)
        normalized_edges = normalize_graph_edges(nodes, edges)
        graph: dict[str, Any] = {"nodes": nodes, "edges": normalized_edges}
        if resolved_style_lock:
            graph["styleLock"] = resolved_style_lock
        previous_graph = self._graph_of(job)
        if _graph_digest(previous_graph) == _graph_digest(graph):
            return {**graph, "revision": current_revision}
        next_revision = current_revision + 1
        meta["free_graph"] = graph
        meta["free_graph_revision"] = next_revision
        job.meta = meta
        await self._persist_normalized_graph(
            job,
            nodes,
            normalized_edges,
            resolved_style_lock,
            revision=next_revision,
        )
        await self.session.commit()
        return {**graph, "revision": next_revision}

    async def _persist_normalized_graph(
        self,
        job: VideoJob,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        style_lock: str | None,
        *,
        revision: int,
    ) -> None:
        """Persist one immutable, bounded, queryable graph revision."""

        # Unit tests use a tiny session double for the legacy JSON behavior.
        # Production always uses AsyncSession, where the normalized mirror is
        # available after migration 004.
        if not isinstance(self.session, AsyncSession):
            return
        graph = CanvasGraph(
            project_id=job.project_id,
            version=revision,
            style_lock=style_lock,
        )
        self.session.add(graph)
        await self.session.flush()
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
        stale_ids = list(
            (
                await self.session.scalars(
                    select(CanvasGraph.id)
                    .where(CanvasGraph.project_id == job.project_id)
                    .order_by(CanvasGraph.version.desc())
                    .offset(MAX_GRAPH_REVISIONS)
                )
            ).all()
        )
        if stale_ids:
            await self.session.execute(delete(CanvasGraph).where(CanvasGraph.id.in_(stale_ids)))
        for edge in edges:
            if not isinstance(edge, dict):
                continue
            self.session.add(
                CanvasEdge(
                    graph_id=graph.id,
                    client_id=str(edge.get("id") or ""),
                    from_node_id=str(edge.get("from") or ""),
                    to_node_id=str(edge.get("to") or ""),
                    from_port=str(edge.get("fromPort") or "") or None,
                    to_port=str(edge.get("toPort") or "") or None,
                )
            )

    async def get_graph(self, job_id: uuid.UUID) -> dict[str, Any]:
        job = await self._load_job(job_id)
        graph = self._graph_of(job)
        graph["revision"] = await self._project_revision(job)
        return {"job_id": str(job_id), **graph}

    async def list_versions(self, job_id: uuid.UUID) -> list[dict[str, Any]]:
        job = await self._load_job(job_id)
        if not isinstance(self.session, AsyncSession):
            graph = self._graph_of(job)
            return [
                {
                    "version": graph["revision"],
                    "created_at": datetime.now(UTC).isoformat(),
                    "node_count": len(graph["nodes"]),
                    "edge_count": len(graph["edges"]),
                    "is_head": True,
                }
            ]
        rows = list(
            (
                await self.session.scalars(
                    select(CanvasGraph)
                    .where(CanvasGraph.project_id == job.project_id)
                    .options(selectinload(CanvasGraph.nodes), selectinload(CanvasGraph.edges))
                    .order_by(CanvasGraph.version.desc())
                    .limit(MAX_GRAPH_REVISIONS)
                )
            ).all()
        )
        head = await self._project_revision(job)
        return [
            {
                "version": row.version,
                "created_at": row.created_at.isoformat(),
                "node_count": len(row.nodes),
                "edge_count": len(row.edges),
                "is_head": row.version == head,
            }
            for row in rows
        ]

    async def restore_version(self, job_id: uuid.UUID, version: int) -> dict[str, Any]:
        job = await self._load_job(job_id, for_update=True)
        if not isinstance(self.session, AsyncSession):
            raise LookupError("canvas version not found")
        row = await self.session.scalar(
            select(CanvasGraph)
            .where(
                CanvasGraph.project_id == job.project_id,
                CanvasGraph.version == version,
            )
            .options(selectinload(CanvasGraph.nodes), selectinload(CanvasGraph.edges))
        )
        if row is None:
            raise LookupError("canvas version not found")
        nodes = [dict(item.config_json or {}) for item in row.nodes]
        edges = [
            {
                "id": item.client_id,
                "from": item.from_node_id,
                "to": item.to_node_id,
                **(
                    {"fromPort": item.from_port}
                    if getattr(item, "from_port", None)
                    else {}
                ),
                **(
                    {"toPort": item.to_port}
                    if getattr(item, "to_port", None)
                    else {}
                ),
            }
            for item in row.edges
        ]
        return await self.replace_graph(
            job_id,
            nodes,
            edges,
            row.style_lock,
        )

    async def replace_graph(
        self,
        job_id: uuid.UUID,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        style_lock: str | None = None,
        *,
        base_revision: int | None = None,
    ) -> dict[str, Any]:
        job = await self._load_job(job_id, for_update=True)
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
        previous_by_id = {
            str(item.get("id")): item for item in previous_graph["nodes"] if item.get("id")
        }
        next_by_id = {str(item.get("id")): item for item in canon_nodes if item.get("id")}
        for node_id, previous_node in previous_by_id.items():
            if not previous_node.get("locked"):
                continue
            next_node = next_by_id.get(node_id)
            if next_node is None:
                raise ValueError("节点已锁定，请先解锁再删除")
            if _locked_editable_projection(previous_node) != _locked_editable_projection(next_node):
                raise ValueError("节点已锁定，请先解锁再修改配置")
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
                    **(
                        {"fromPort": str(edge.get("fromPort") or edge.get("from_port"))}
                        if edge.get("fromPort") or edge.get("from_port")
                        else {}
                    ),
                    **(
                        {"toPort": str(edge.get("toPort") or edge.get("to_port"))}
                        if edge.get("toPort") or edge.get("to_port")
                        else {}
                    ),
                }
            )
        normalized_canon_edges = normalize_graph_edges(canon_nodes, canon_edges)
        for node_id, previous_node in previous_by_id.items():
            if not previous_node.get("locked"):
                continue
            old_incident = {
                (
                    str(edge.get("from")),
                    str(edge.get("to")),
                    str(edge.get("fromPort") or ""),
                    str(edge.get("toPort") or ""),
                )
                for edge in previous_graph["edges"]
                if edge.get("from") == node_id or edge.get("to") == node_id
            }
            new_incident = {
                (
                    str(edge.get("from")),
                    str(edge.get("to")),
                    str(edge.get("fromPort") or ""),
                    str(edge.get("toPort") or ""),
                )
                for edge in normalized_canon_edges
                if edge.get("from") == node_id or edge.get("to") == node_id
            }
            if old_incident != new_incident:
                raise ValueError("节点已锁定，请先解锁再修改连线")
        return await self._commit_graph(
            job,
            canon_nodes,
            normalized_canon_edges,
            style_lock=resolved_style_lock,
            base_revision=base_revision,
        )

    async def upsert_node(
        self, job_id: uuid.UUID, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Add a node, or merge-update it in place when id already exists."""
        job = await self._load_job(job_id, for_update=True)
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
            if existing.get("locked"):
                merged = {**existing, **node}
                if _locked_editable_projection(existing) != _locked_editable_projection(merged):
                    raise ValueError("节点已锁定，请先解锁再修改配置")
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
        job = await self._load_job(job_id, for_update=True)
        # Callers may have read ``graph`` before waiting on the project lock.
        # Always rebuild from the locked row so a style update cannot resurrect
        # deleted nodes, old edges, or an obsolete locked state.
        _ = graph
        current = self._graph_of(job)
        nodes = [
            {
                **node,
                **(
                    {"styleLock": lock}
                    if node.get("kind") in ("gen_image", "gen_video")
                    and not node.get("locked")
                    else {}
                ),
            }
            for node in current["nodes"]
        ]
        return await self._commit_graph(job, nodes, current["edges"], style_lock=lock)

    async def record_run_summary(
        self,
        job_id: uuid.UUID,
        *,
        node_id: str,
        summary: dict[str, Any],
        agent_message: str | None = None,
        assistant_message: str | None = None,
        meta_patch: dict[str, Any] | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        """Merge legacy run metadata without replacing the authoritative graph."""

        job = await self._load_job(job_id, for_update=True)
        meta = dict(job.meta or {})
        free_nodes = dict(meta.get("free_nodes") or {})
        free_nodes[node_id] = dict(summary)
        meta["free_nodes"] = free_nodes
        meta["work_mode"] = meta.get("work_mode") or "free"
        if agent_message:
            history = list(meta.get("agent_messages") or [])
            if not history or history[-1].get("content") != agent_message:
                history.append({"role": "user", "content": agent_message})
            history.append(
                {"role": "assistant", "content": assistant_message or "节点执行完成"}
            )
            meta["agent_messages"] = history[-100:]
        if meta_patch:
            meta.update(meta_patch)
        job.meta = meta
        if status:
            job.status = status
        await self.session.commit()
        return meta

    async def merge_job_meta(
        self,
        job_id: uuid.UUID,
        updater: Callable[[dict[str, Any]], dict[str, Any]],
        *,
        status: str | None = None,
        increment_version: bool | Callable[[], bool] = False,
    ) -> tuple[dict[str, Any], int]:
        """Apply a metadata update while preserving the locked canvas head."""

        job = await self._load_job(job_id, for_update=True)
        current = dict(job.meta or {})
        updated = dict(updater(dict(current)))
        # CanvasService is the sole authority for these fields. Even a faulty
        # caller-supplied updater cannot replace them with a stale snapshot.
        for protected in ("free_graph", "free_graph_revision"):
            if protected in current:
                updated[protected] = current[protected]
            else:
                updated.pop(protected, None)
        job.meta = updated
        should_increment = (
            increment_version() if callable(increment_version) else increment_version
        )
        if should_increment:
            job.current_version = int(job.current_version or 1) + 1
        if status:
            job.status = status
        version = int(job.current_version or 1)
        await self.session.commit()
        return updated, version

    async def delete_node(self, job_id: uuid.UUID, node_id: str) -> dict[str, Any]:
        job = await self._load_job(job_id, for_update=True)
        graph = self._graph_of(job)
        target = next((n for n in graph["nodes"] if n.get("id") == node_id), None)
        if target and target.get("locked"):
            raise ValueError("节点已锁定，请先解锁再删除")
        nodes = [n for n in graph["nodes"] if n.get("id") != node_id]
        edges = [
            e
            for e in graph["edges"]
            if e.get("from") != node_id and e.get("to") != node_id
        ]
        return await self._commit_graph(job, nodes, edges)

    async def add_edge(
        self,
        job_id: uuid.UUID,
        from_id: str,
        to_id: str,
        edge_id: str | None = None,
        from_port: str | None = None,
        to_port: str | None = None,
    ) -> dict[str, Any]:
        job = await self._load_job(job_id, for_update=True)
        graph = self._graph_of(job)
        node_ids = {n.get("id") for n in graph["nodes"]}
        if from_id not in node_ids or to_id not in node_ids:
            raise ValueError("edge references unknown node")
        if from_id == to_id:
            raise ValueError("self-loop edge is not allowed")
        locked_ids = {str(n.get("id")) for n in graph["nodes"] if n.get("locked")}
        if from_id in locked_ids or to_id in locked_ids:
            raise ValueError("节点已锁定，请先解锁再修改连线")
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
                **({"fromPort": from_port} if from_port else {}),
                **({"toPort": to_port} if to_port else {}),
            },
        ]
        return await self._commit_graph(job, graph["nodes"], edges)

    async def delete_edge(self, job_id: uuid.UUID, edge_id: str) -> dict[str, Any]:
        job = await self._load_job(job_id, for_update=True)
        graph = self._graph_of(job)
        target = next((edge for edge in graph["edges"] if edge.get("id") == edge_id), None)
        if target:
            locked_ids = {str(n.get("id")) for n in graph["nodes"] if n.get("locked")}
            if target.get("from") in locked_ids or target.get("to") in locked_ids:
                raise ValueError("节点已锁定，请先解锁再修改连线")
        edges = [e for e in graph["edges"] if e.get("id") != edge_id]
        return await self._commit_graph(job, graph["nodes"], edges)
