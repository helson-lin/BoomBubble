"""Video job REST endpoints."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Annotated, Any

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.orm.attributes import set_committed_value

from boombuble.agents.event_security import bounded_agent_payload, sanitize_agent_payload
from boombuble.agents.run_lifecycle import (
    AgentRunEventState,
    build_agent_checkpoint,
    build_agent_turn_job_meta,
    finalize_agent_run_turn,
    persist_pending_agent_approval,
)
from boombuble.agents.skill_runtime import effective_cost_limits, parse_skill_manifest
from boombuble.agents.usage_persistence import AgentUsageAccumulator
from boombuble.api.auth import UserOut, current_user
from boombuble.api.authorization import (
    READ_ROLES,
    audit,
    authorized_assets_by_id,
    ensure_uris_access,
    get_authorized_job,
    get_project_access_role,
)
from boombuble.api.deps import session_dep
from boombuble.assets import register_artifact_asset
from boombuble.config import get_settings
from boombuble.creative_skills import canonical_manifest_json, validate_creative_skill
from boombuble.db.models import (
    AgentApproval,
    AgentEvent,
    AgentRun,
    AgentRunTask,
    Artifact,
    Asset,
    CanvasGraph,
    CanvasNode,
    Conversation,
    ConversationSkillBinding,
    CreativeSkill,
    CreativeSkillVersion,
    JobTask,
    Message,
    Project,
    ProjectMember,
    ProviderConfig,
    VideoJob,
)
from boombuble.logging_setup import get_logger
from boombuble.media.model_catalog import validate_llm_selection
from boombuble.orchestrator.canvas import (
    CanvasBaseRevisionRequired,
    CanvasRevisionConflict,
    CanvasService,
)
from boombuble.orchestrator.canvas_estimates import estimate_nodes
from boombuble.orchestrator.canvas_ports import CanvasGraphValidationError
from boombuble.orchestrator.canvas_runtime import (
    sanitize_run_message,
)
from boombuble.orchestrator.canvas_tasks import CanvasTaskService, canvas_task_out
from boombuble.orchestrator.dag import parallel_siblings
from boombuble.orchestrator.node_execution import NodeExecutionRequest
from boombuble.orchestrator.run_snapshot import (
    build_provider_execution_snapshot,
    build_run_snapshot,
    resolve_execution_request,
)
from boombuble.orchestrator.service import OrchestratorService
from boombuble.outbox import dispatch_pending_events, record_task_dispatches
from boombuble.provider_config import provider_runtime_snapshot, refresh_provider_overrides
from boombuble.schemas.api import (
    AgentEventSummary,
    AgentMessageRequest,
    AgentRunHistory,
    AgentRunReleaseResponse,
    AgentRunStatusResponse,
    AgentSessionDetailResponse,
    AgentSessionListResponse,
    AgentSessionMessage,
    AgentSessionSummary,
    ArtifactOut,
    CanvasTaskCreateRequest,
    CanvasTaskOut,
    CanvasTaskRetryRequest,
    CreateVideoJobRequest,
    CreateVideoJobResponse,
    FreeGraphEdgeIn,
    FreeGraphMutationResponse,
    FreeGraphNodeIn,
    FreeGraphResponse,
    FreeNodeRunRequest,
    FreeNodeRunResponse,
    JobArtifactsResponse,
    JobStatusResponse,
    ProjectListResponse,
    ProjectSummary,
    RenameJobRequest,
    RerunJobRequest,
    TaskSummary,
    TextNodeLlmChatRequest,
    TextNodeLlmChatResponse,
)
from boombuble.schemas.creative_skills import (
    CreativeSkillBindingResponse,
    CreativeSkillBindingSummary,
    CreativeSkillBindRequest,
    CreativeSkillManifestV1,
    CreativeSkillRunSnapshotSummary,
)
from boombuble.schemas.enums import ArtifactType, JobStatus, TaskName, TaskStatus

log = get_logger(__name__)
router = APIRouter(prefix="/api/v1/video-jobs", tags=["video-jobs"])
LEGACY_RUN_WAIT_SECONDS = 900
# Minimum wall-clock spacing between coalesced ``message.delta`` frames. This
# bounds SSE frame rate without ever sleeping: the previous per-delta 35 ms
# sleep applied backpressure straight into the LLM token stream (+35 s per
# 1000 tokens).
AGENT_STREAM_DELTA_INTERVAL_SECONDS = 0.035


async def _coalesce_agent_deltas(
    events: AsyncIterator[dict[str, Any]],
) -> AsyncIterator[dict[str, Any]]:
    """Merge bursts of ``message.delta`` frames into time-bounded SSE writes.

    Consecutive deltas arriving within the flush window are concatenated into
    one frame; the dashboard client appends ``delta`` text either way, so the
    rendered message is byte-identical. Non-delta events flush the pending
    buffer first to preserve ordering.
    """
    loop = asyncio.get_running_loop()
    buffer: dict[str, Any] | None = None
    last_flush = 0.0
    async for event in events:
        if event.get("type") == "message.delta":
            if buffer is None:
                buffer = dict(event)
            else:
                buffer["delta"] = str(buffer.get("delta") or "") + str(
                    event.get("delta") or ""
                )
            if loop.time() - last_flush >= AGENT_STREAM_DELTA_INTERVAL_SECONDS:
                yield buffer
                buffer = None
                last_flush = loop.time()
            continue
        if buffer is not None:
            yield buffer
            buffer = None
            last_flush = loop.time()
        yield event
    if buffer is not None:
        yield buffer


@dataclass(frozen=True)
class _ResolvedConversationSkill:
    binding: ConversationSkillBinding
    skill: CreativeSkill
    version: CreativeSkillVersion
    manifest: CreativeSkillManifestV1 | None
    availability: str
    visible: bool
    reference_assets: tuple[Asset, ...] = ()


async def _resolve_conversation_skill(
    session: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    user: UserOut,
    for_update: bool = False,
) -> _ResolvedConversationSkill | None:
    statement = (
        select(ConversationSkillBinding, CreativeSkill, CreativeSkillVersion)
        .join(CreativeSkill, CreativeSkill.id == ConversationSkillBinding.skill_id)
        .join(
            CreativeSkillVersion,
            (CreativeSkillVersion.skill_id == ConversationSkillBinding.skill_id)
            & (CreativeSkillVersion.version == ConversationSkillBinding.skill_version),
        )
        .where(ConversationSkillBinding.conversation_id == conversation_id)
    )
    if for_update:
        statement = statement.with_for_update(
            of=(ConversationSkillBinding, CreativeSkill, CreativeSkillVersion)
        )
    row = (await session.execute(statement)).one_or_none()
    if row is None:
        return None
    binding, skill, version = row
    actor_id = uuid.UUID(user.id)
    visible = bool(skill.owner_user_id == actor_id and binding.bound_by_user_id == actor_id)
    if not visible:
        return _ResolvedConversationSkill(
            binding=binding,
            skill=skill,
            version=version,
            manifest=None,
            availability="private",
            visible=False,
        )
    try:
        manifest = CreativeSkillManifestV1.model_validate(dict(version.manifest_json or {}))
    except ValidationError:
        return _ResolvedConversationSkill(
            binding=binding,
            skill=skill,
            version=version,
            manifest=None,
            availability="invalid_configuration",
            visible=True,
        )
    if skill.deleted_at is not None or skill.status == "deleted":
        availability = "deleted"
    elif skill.status != "active":
        availability = "disabled"
    else:
        # Cover is list metadata; re-authorize it if present, but do not require it
        # for an already-published version bound to a session.
        cover_asset_id = skill.cover_asset_id
        asset_ids = list(manifest.reference_asset_ids)
        if cover_asset_id is not None:
            asset_ids.append(cover_asset_id)
        authorized = await authorized_assets_by_id(
            session,
            asset_ids,
            user,
            for_update=for_update,
        )
        validation = validate_creative_skill(
            manifest,
            authorized_asset_ids=set(authorized),
            cover_asset_id=cover_asset_id,
            require_cover=False,
        )
        error_codes = {issue.code for issue in validation.issues if issue.level == "error"}
        if "asset_unavailable" in error_codes:
            availability = "invalid_assets"
        elif error_codes:
            availability = "invalid_configuration"
        else:
            availability = "active"
    return _ResolvedConversationSkill(
        binding=binding,
        skill=skill,
        version=version,
        manifest=manifest,
        availability=availability,
        visible=True,
        reference_assets=tuple(
            authorized[asset_id]
            for asset_id in manifest.reference_asset_ids
            if asset_id in authorized
        ),
    )


def _skill_reference_turn_assets(
    resolved: _ResolvedConversationSkill | None,
) -> list[dict[str, Any]]:
    """Expose authorized Skill images to vision without treating them as uploads."""

    if resolved is None or resolved.availability != "active":
        return []
    return [
        {
            "asset_id": str(asset.id),
            "uri": str(asset.uri),
            "name": str(asset.name),
            "mime_type": str(asset.mime_type or ""),
            "kind": str(asset.kind or "image"),
            "source": "skill_reference",
        }
        for asset in resolved.reference_assets
        if str(asset.uri or "").strip()
    ]


def _skill_binding_summary(
    resolved: _ResolvedConversationSkill | None,
) -> CreativeSkillBindingSummary | None:
    if resolved is None:
        return None
    binding = resolved.binding
    if not resolved.visible:
        return CreativeSkillBindingSummary(
            availability="private",
            bound_at=binding.bound_at,
            updated_at=binding.updated_at,
        )
    if resolved.manifest is None:
        return CreativeSkillBindingSummary(
            skill_id=resolved.skill.id,
            version=resolved.version.version,
            name=resolved.skill.name,
            content_hash=resolved.version.content_hash,
            availability="invalid_configuration",
            bound_at=binding.bound_at,
            updated_at=binding.updated_at,
        )
    return CreativeSkillBindingSummary(
        skill_id=resolved.skill.id,
        version=resolved.version.version,
        name=resolved.manifest.name,
        content_hash=resolved.version.content_hash,
        availability=resolved.availability,
        bound_at=binding.bound_at,
        updated_at=binding.updated_at,
    )


def _skill_run_summary(
    run: AgentRun,
    *,
    user: UserOut,
) -> CreativeSkillRunSnapshotSummary | None:
    snapshot = dict(getattr(run, "skill_snapshot", None) or {})
    if not snapshot:
        return None
    if getattr(run, "created_by_user_id", None) != uuid.UUID(user.id):
        return CreativeSkillRunSnapshotSummary(private=True)
    manifest = snapshot.get("manifest")
    return CreativeSkillRunSnapshotSummary(
        skill_id=snapshot.get("skill_id"),
        version=snapshot.get("version"),
        name=manifest.get("name") if isinstance(manifest, dict) else None,
        content_hash=snapshot.get("content_hash"),
    )


def _skill_snapshot(resolved: _ResolvedConversationSkill | None) -> dict[str, Any]:
    if resolved is None:
        return {}
    if resolved.availability != "active" or resolved.manifest is None:
        raise ValueError(resolved.availability)
    return {
        "snapshot_format": 1,
        "skill_id": str(resolved.skill.id),
        "version": resolved.version.version,
        "content_hash": resolved.version.content_hash,
        "manifest": canonical_manifest_json(resolved.manifest),
    }


async def _supersede_waiting_agent_runs(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    now: datetime,
) -> None:
    """Fence old background continuations after the new turn is validated."""

    await session.execute(
        update(AgentRun)
        .where(
            AgentRun.project_id == project_id,
            AgentRun.status.in_(["waiting_task", "resume_pending"]),
        )
        .values(
            status="superseded",
            finished_at=now,
            error_message="已被新的用户指令取代",
        )
    )


def _agent_event_output(event: dict[str, Any]) -> dict[str, Any]:
    """Persist a bounded audit payload while SSE keeps the authoritative graph."""

    raw = event.get("output") or event.get("result") or {}
    if not isinstance(raw, dict):
        raw = {"summary": str(raw)[:4000]}
    nodes = raw.get("nodes") if isinstance(raw.get("nodes"), list) else None
    edges = raw.get("edges") if isinstance(raw.get("edges"), list) else None
    compact = {
        key: value for key, value in raw.items() if key not in {"nodes", "edges", "free_graph"}
    }
    for key in ("status", "summary", "recovered_error_stage"):
        if key not in compact and event.get(key) is not None:
            compact[key] = event[key]
    if nodes is not None or edges is not None:
        compact["graph_summary"] = {
            "revision": raw.get("revision"),
            "node_count": len(nodes or []),
            "edge_count": len(edges or []),
            "node_ids": [str(item.get("id") or "") for item in (nodes or [])[:50]],
        }
    return bounded_agent_payload(compact)


async def _acquire_agent_run_slot(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    lease_seconds: int,
    idle_seconds: int | None = None,
    supersede_waiting: bool = True,
) -> bool:
    """Return false when another live Agent turn owns the project slot.

    A run is treated as dead (and released) when either:
    - it exceeded the hard lease from ``started_at``, or
    - it has had no AgentEvent activity for ``idle_seconds`` (covers
      disconnected SSE streams that never hit CancelledError cleanup).
    """

    await session.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    now = datetime.now(UTC)
    stale_before = now - timedelta(seconds=lease_seconds)
    # Default idle window: generous enough for long media tools, short enough
    # that a crashed tab does not block the project for a full hour.
    idle_window = max(120, int(idle_seconds if idle_seconds is not None else 600))
    idle_before = now - timedelta(seconds=idle_window)
    if supersede_waiting:
        await _supersede_waiting_agent_runs(session, project_id, now=now)
    active_runs = list(
        (
            await session.scalars(
                select(AgentRun)
                .where(
                    AgentRun.project_id == project_id,
                    AgentRun.status.in_(
                        ["running", "waiting_task", "resume_pending"]
                    ),
                )
                .with_for_update()
            )
        ).all()
    )
    active = False
    for running in active_runs:
        # Background continuations deliberately keep the project occupied
        # until the user releases them (or a resume worker advances them).
        # They do not emit AgentEvents while waiting for media, so applying
        # the foreground idle timeout here would incorrectly expire healthy
        # waiting_task runs.
        if running.status != "running":
            active = True
            continue
        started_at = running.started_at
        last_event_at = await session.scalar(
            select(func.max(AgentEvent.created_at)).where(AgentEvent.agent_run_id == running.id)
        )
        heartbeat_at = getattr(running, "last_event_at", None)
        # Resume workers heartbeat AgentRun even while one long model/tool
        # call produces no AgentEvent. Use the newest durable activity source.
        activity_at = max(
            (item for item in (last_event_at, heartbeat_at, started_at) if item),
            default=None,
        )
        still_fresh = (
            started_at is not None
            and started_at >= stale_before
            and activity_at is not None
            and activity_at >= idle_before
        )
        if still_fresh:
            active = True
            continue
        running.status = "failed"
        if activity_at is not None and activity_at < idle_before:
            running.error_message = "Agent 运行已中断（长时间无活动，已自动释放）"
        else:
            running.error_message = "Agent 运行租约已过期"
        running.finished_at = now
        log.warning(
            "agent_run_slot_expired",
            project_id=str(project_id),
            run_id=str(running.id),
            reason=running.error_message,
            started_at=str(started_at),
            last_event_at=str(last_event_at),
            heartbeat_at=str(heartbeat_at),
        )
    return not active


async def _finalize_orphaned_agent_run(
    session: AsyncSession,
    *,
    agent_run_id: uuid.UUID,
    assistant_message_id: uuid.UUID | None,
    conversation_id: uuid.UUID | None,
    error_message: str = "Agent 连接已中断",
) -> None:
    """Best-effort close a run left ``running`` after the SSE stream dies."""

    try:
        await session.rollback()
    except Exception:  # noqa: BLE001
        pass
    try:
        finished_at = datetime.now(UTC)
        result = await session.execute(
            update(AgentRun)
            .where(
                AgentRun.id == agent_run_id,
                AgentRun.status == "running",
            )
            .values(
                status="failed",
                error_message=error_message,
                finished_at=finished_at,
            )
        )
        if result.rowcount and assistant_message_id is not None:
            await session.execute(
                update(Message)
                .where(
                    Message.id == assistant_message_id,
                    Message.status.in_(["streaming", "pending"]),
                )
                .values(
                    status="failed",
                    completed_at=finished_at,
                    content=error_message,
                )
            )
        if result.rowcount and conversation_id is not None:
            await session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(updated_at=finished_at)
            )
        await session.commit()
        if result.rowcount:
            log.warning(
                "agent_run_orphaned_finalized",
                run_id=str(agent_run_id),
                message=error_message,
            )
    except Exception:  # noqa: BLE001
        log.exception(
            "agent_run_orphan_finalize_failed",
            run_id=str(agent_run_id),
        )


def _canvas_base_revision(raw: Any) -> int:
    if isinstance(raw, (bool, float)):
        raise HTTPException(
            status_code=422,
            detail={"code": "canvas_base_revision_invalid"},
        )
    try:
        revision = int(raw)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "canvas_base_revision_invalid"},
        ) from exc
    if revision < 1:
        raise HTTPException(
            status_code=422,
            detail={"code": "canvas_base_revision_invalid"},
        )
    return revision


_SETTLED_NODE_STATUSES = frozenset({"success", "completed", "done", "idle"})


def _graph_image_uri(project) -> str | None:
    """Return the newest usable image URI from the project's canvas graph."""

    def node_time(item: Any) -> float:
        value = getattr(item, "updated_at", None) or getattr(item, "created_at", None)
        return value.timestamp() if value is not None else 0.0

    graphs = sorted(
        list(getattr(project, "canvas_graphs", None) or []),
        key=lambda item: int(getattr(item, "version", 0) or 0),
        reverse=True,
    )
    for graph in graphs:
        nodes = sorted(
            list(getattr(graph, "nodes", None) or []),
            key=node_time,
            reverse=True,
        )
        for stored in nodes:
            kind = str(getattr(stored, "node_type", "") or "")
            if kind not in {"image_asset", "gen_image"}:
                continue
            node = dict(getattr(stored, "config_json", None) or {})
            candidates: list[Any] = []
            variants = node.get("variants")
            if isinstance(variants, list):
                selected_id = str(node.get("selectedVariantId") or "")
                selected = next(
                    (
                        item
                        for item in variants
                        if isinstance(item, dict)
                        and str(item.get("id") or "") == selected_id
                    ),
                    None,
                )
                candidates.extend([selected, *variants] if selected else variants)
            candidates.append(node)
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    continue
                if str(candidate.get("status") or "success") not in _SETTLED_NODE_STATUSES:
                    continue
                for key in (
                    "previewUrl",
                    "preview_url",
                    "outputUri",
                    "output_uri",
                    "remoteUrl",
                    "remote_url",
                ):
                    value = candidate.get(key)
                    if isinstance(value, str) and value.strip():
                        return value.strip()
    return None


def _project_cover(job, project=None, *, canvas_graphs=None) -> tuple[str | None, str | None, int]:
    """Return (cover_uri, cover_url, image_count) for dashboard cards.

    Prefers what the project *produced* (cover/poster artifact first, then the
    newest generated image) so the card reflects its own output; the first
    product input image is only a fallback when nothing was generated.
    ``canvas_graphs`` lets callers supply preloaded graph shims so listing
    many projects does not load every node of every graph version.
    """
    brief = job.product_brief if isinstance(job.product_brief, dict) else {}
    assets = brief.get("assets") if isinstance(brief.get("assets"), dict) else {}
    images = list(assets.get("images") or [])
    image_count = len(images)
    cover_uri: str | None = None
    if getattr(job, "artifacts", None):
        arts = list(job.artifacts)
        # Cover/poster artifacts rank first; generated images newest-first.
        arts.sort(
            key=lambda a: (
                0 if a.artifact_type in ("cover", "video_cover", "poster") else 1,
                -(a.created_at.timestamp() if a.created_at else 0),
            )
        )
        for art in arts:
            uri = art.uri or ""
            low = uri.lower()
            if art.artifact_type in ("cover", "video_cover", "poster") or low.endswith(
                (".jpg", ".jpeg", ".png", ".webp", ".gif")
            ):
                cover_uri = uri
                break
    # Free-canvas projects keep their generated/uploaded images in the latest
    # CanvasGraph, not in the legacy artifact list. Use one before falling
    # back to the original product input image.
    if not cover_uri and (project is not None or canvas_graphs is not None):
        graphs = (
            canvas_graphs
            if canvas_graphs is not None
            else list(getattr(project, "canvas_graphs", None) or [])
        )
        cover_uri = _graph_image_uri(SimpleNamespace(canvas_graphs=graphs))
    # Fall back to the first product input image.
    if not cover_uri:
        for img in images:
            if isinstance(img, str) and img.strip():
                cover_uri = img.strip()
                break
    cover_url: str | None = None
    if cover_uri:
        configured_storage_base = (get_settings().storage_public_base_url or "").strip().rstrip("/")
        is_configured_storage_url = bool(configured_storage_base) and cover_uri.split(
            "?", 1
        )[0].startswith(f"{configured_storage_base}/")
        if (
            cover_uri.startswith("http://") or cover_uri.startswith("https://")
        ) and not is_configured_storage_url:
            cover_url = cover_uri
        else:
            from urllib.parse import quote

            cover_url = f"/api/v1/media?uri={quote(cover_uri, safe='')}"
    return cover_uri, cover_url, image_count


def _project_name(job) -> str:
    """Return the project title shared by the list and canvas surfaces."""

    project = getattr(job, "project", None)
    if project is not None and str(project.name or "").strip():
        return str(project.name).strip()
    brief = job.product_brief if isinstance(job.product_brief, dict) else {}
    return str(brief.get("product_name") or "未命名项目").strip() or "未命名项目"


def _project_summary(project, job) -> ProjectSummary:
    name = str(project.name or _project_name(job)).strip() or "未命名项目"
    cover_uri, cover_url, image_count = _project_cover(job, project)
    return ProjectSummary(
        project_id=str(project.id),
        job_id=str(job.id),
        name=name,
        product_id=job.product_id,
        status=JobStatus(job.status),
        duration_sec=job.duration_sec,
        platform=job.platform,
        cover_uri=cover_uri,
        cover_url=cover_url,
        image_count=image_count,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _parse_job_id(job_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid job_id") from exc


def _parse_session_id(session_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid session_id") from exc


def _compact_agent_text(value: str, limit: int) -> str:
    compact = " ".join(str(value or "").split())
    if len(compact) <= limit:
        return compact
    return f"{compact[: max(1, limit - 1)].rstrip()}…"


def _agent_session_summary(
    conversation: Conversation,
    messages: list[Message],
) -> AgentSessionSummary:
    ordered = sorted(messages, key=lambda item: item.sequence)
    first_user = next((item.content for item in ordered if item.role == "user"), "")
    last_content = ordered[-1].content if ordered else ""
    return AgentSessionSummary(
        id=str(conversation.id),
        title=_compact_agent_text(first_user, 48) or "新会话",
        preview=_compact_agent_text(last_content, 80),
        message_count=len(ordered),
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


async def _agent_session_summaries(
    session: AsyncSession,
    conversations: list[Conversation],
) -> list[AgentSessionSummary]:
    """Build session summaries with three bounded queries instead of loading
    every message of every conversation into ORM entities."""

    ids = [conversation.id for conversation in conversations]
    if not ids:
        return []

    count_rows = await session.execute(
        select(Message.conversation_id, func.count())
        .where(Message.conversation_id.in_(ids))
        .group_by(Message.conversation_id)
    )
    counts: dict[uuid.UUID, int] = dict(count_rows.all())

    user_seq = (
        select(
            Message.conversation_id.label("cid"),
            Message.content.label("content"),
            func.row_number()
            .over(
                partition_by=Message.conversation_id,
                order_by=Message.sequence,
            )
            .label("rn"),
        )
        .where(Message.conversation_id.in_(ids), Message.role == "user")
        .subquery()
    )
    first_user_rows = await session.execute(
        select(user_seq.c.cid, user_seq.c.content).where(user_seq.c.rn == 1)
    )
    first_user: dict[uuid.UUID, str] = dict(first_user_rows.all())

    last_seq = (
        select(
            Message.conversation_id.label("cid"),
            Message.content.label("content"),
            func.row_number()
            .over(
                partition_by=Message.conversation_id,
                order_by=Message.sequence.desc(),
            )
            .label("rn"),
        )
        .where(Message.conversation_id.in_(ids))
        .subquery()
    )
    last_rows = await session.execute(
        select(last_seq.c.cid, last_seq.c.content).where(last_seq.c.rn == 1)
    )
    last_content: dict[uuid.UUID, str] = dict(last_rows.all())

    summaries: list[AgentSessionSummary] = []
    for conversation in conversations:
        cid = conversation.id
        summaries.append(
            AgentSessionSummary(
                id=str(cid),
                title=_compact_agent_text(first_user.get(cid, ""), 48) or "新会话",
                preview=_compact_agent_text(last_content.get(cid, ""), 80),
                message_count=counts.get(cid, 0),
                created_at=conversation.created_at,
                updated_at=conversation.updated_at,
            )
        )
    return summaries


async def _project_conversation(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    session_id: str | None,
) -> Conversation | None:
    if session_id:
        sid = _parse_session_id(session_id)
        conversation = await session.scalar(
            select(Conversation).where(
                Conversation.id == sid,
                Conversation.project_id == project_id,
            )
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Agent session not found")
        return conversation
    return await session.scalar(
        select(Conversation)
        .where(Conversation.project_id == project_id)
        .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
        .limit(1)
    )


async def _locked_project_conversation(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    session_id: str,
) -> Conversation:
    conversation = await session.scalar(
        select(Conversation)
        .where(
            Conversation.id == _parse_session_id(session_id),
            Conversation.project_id == project_id,
        )
        .with_for_update()
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Agent session not found")
    return conversation


def _raise_skill_validation(issues: list[Any]) -> None:
    first_message = next(
        (
            str(getattr(issue, "message", "") or "").strip()
            for issue in issues
            if str(getattr(issue, "message", "") or "").strip()
        ),
        "",
    )
    raise HTTPException(
        status_code=422,
        detail={
            "code": "skill_binding_invalid",
            "message": first_message or "Creative Skill 当前无法绑定",
            "issues": [
                issue.model_dump(mode="json") if hasattr(issue, "model_dump") else issue
                for issue in issues
            ],
        },
    )


def _redis_settings() -> RedisSettings:
    settings = get_settings()
    return RedisSettings.from_dsn(settings.redis_url)


async def _enqueue_pipeline(
    session: AsyncSession,
    job_id: uuid.UUID,
    tasks: list[str],
    version: int,
) -> None:
    """Persist dispatch intent before attempting Redis delivery."""
    await record_task_dispatches(session, job_id, tasks, version)
    await session.commit()
    try:
        redis = await create_pool(_redis_settings())
        try:
            await dispatch_pending_events(session, redis, limit=max(1, len(tasks)))
        finally:
            await redis.close()
        await session.commit()
    except Exception as exc:  # noqa: BLE001
        await session.rollback()
        log.warning("enqueue_failed_outbox_pending", job_id=str(job_id), error=str(exc))


async def _dispatch_canvas_outbox(session: AsyncSession, *, limit: int = 1) -> None:
    """Best-effort Redis delivery; the committed outbox remains authoritative."""

    try:
        redis = await create_pool(_redis_settings())
        try:
            await dispatch_pending_events(session, redis, limit=max(1, limit))
        finally:
            await redis.close()
    except Exception as exc:  # noqa: BLE001
        await session.rollback()
        log.warning("canvas_enqueue_outbox_pending", error=sanitize_run_message(str(exc)))


def _task_message(output: dict | None) -> str | None:
    if not output:
        return None
    for key in ("message", "stage", "summary"):
        val = output.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return None


def _job_status_response(job) -> JobStatusResponse:
    from boombuble.orchestrator.dag import all_task_names

    order = {TaskName.PLAN_WORKFLOW.value: 0}
    order.update({n.value: i + 1 for i, n in enumerate(all_task_names())})
    meta = job.meta if isinstance(job.meta, dict) else {}
    plan = meta.get("workflow_plan") if isinstance(meta.get("workflow_plan"), dict) else {}
    for i, node in enumerate(plan.get("nodes") or []):
        if isinstance(node, dict) and node.get("task_name"):
            order[str(node["task_name"])] = i + 1
    latest = [t for t in job.tasks if t.version == job.current_version]
    tasks = [
        TaskSummary(
            task_name=t.task_name,
            agent_name=t.agent_name,
            status=TaskStatus(t.status),
            retry_count=t.retry_count,
            version=t.version,
            error=t.error_message,
            message=_task_message(t.output_json if isinstance(t.output_json, dict) else None),
            output=t.output_json if isinstance(t.output_json, dict) else {},
            started_at=t.started_at,
            ended_at=t.ended_at,
        )
        for t in sorted(latest, key=lambda x: order.get(x.task_name, 99))
    ]
    return JobStatusResponse(
        project_id=str(job.project_id),
        job_id=str(job.id),
        project_name=_project_name(job),
        status=JobStatus(job.status),
        product_id=job.product_id,
        platform=job.platform,
        style=job.style,
        duration_sec=job.duration_sec,
        variant_count=job.variant_count,
        current_version=job.current_version,
        error_message=job.error_message,
        tasks=tasks,
        created_at=job.created_at,
        updated_at=job.updated_at,
        metadata=job.meta or {},
    )


@router.get("", response_model=ProjectListResponse)
async def list_video_jobs(
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
    limit: int = 50,
    offset: int = 0,
) -> ProjectListResponse:
    """List durable projects, summarized by their latest execution job."""
    from boombuble.db.models import Project

    owner_id = uuid.UUID(user.id)
    stmt = (
        select(Project)
        .outerjoin(
            ProjectMember,
            (ProjectMember.project_id == Project.id)
            & (ProjectMember.user_id == owner_id)
            & (ProjectMember.status == "active")
            & (ProjectMember.role.in_(READ_ROLES)),
        )
        .where(
            or_(
                user.role == "admin",
                Project.owner_user_id == owner_id,
                ProjectMember.user_id.is_not(None),
            )
        )
        .order_by(Project.updated_at.desc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 200)))
    )
    result = await session.execute(stmt)
    projects = list(result.scalars().unique().all())
    count_stmt = select(func.count(func.distinct(Project.id))).select_from(Project)
    if user.role != "admin":
        count_stmt = count_stmt.outerjoin(
            ProjectMember,
            (ProjectMember.project_id == Project.id)
            & (ProjectMember.user_id == owner_id)
            & (ProjectMember.status == "active")
            & (ProjectMember.role.in_(READ_ROLES)),
        ).where(
            or_(
                Project.owner_user_id == owner_id,
                ProjectMember.user_id.is_not(None),
            )
        )
    total = await session.scalar(count_stmt)

    project_ids = [project.id for project in projects]
    latest_jobs: dict[uuid.UUID, VideoJob] = {}
    artifacts_by_job: dict[uuid.UUID, list] = {}
    graph_shims: dict[uuid.UUID, list] = {}

    if project_ids:
        # Latest job per project via one window-function query instead of
        # loading every job × artifact × canvas node of every project.
        ranked_jobs = (
            select(
                VideoJob,
                func.row_number()
                .over(
                    partition_by=VideoJob.project_id,
                    order_by=VideoJob.updated_at.desc(),
                )
                .label("rn"),
            )
            .where(VideoJob.project_id.in_(project_ids))
            .subquery()
        )
        job_entity = aliased(VideoJob, ranked_jobs)
        latest_rows = await session.scalars(
            select(job_entity).where(ranked_jobs.c.rn == 1)
        )
        for job in latest_rows:
            latest_jobs[job.project_id] = job

        latest_job_ids = [job.id for job in latest_jobs.values()]
        if latest_job_ids:
            artifact_rows = await session.scalars(
                select(Artifact).where(Artifact.job_id.in_(latest_job_ids))
            )
            for art in artifact_rows:
                artifacts_by_job.setdefault(art.job_id, []).append(art)

        ranked_graphs = (
            select(
                CanvasGraph.id.label("gid"),
                CanvasGraph.project_id.label("pid"),
                CanvasGraph.version.label("ver"),
                func.row_number()
                .over(
                    partition_by=CanvasGraph.project_id,
                    order_by=CanvasGraph.version.desc(),
                )
                .label("rn"),
            )
            .where(CanvasGraph.project_id.in_(project_ids))
            .subquery()
        )
        graph_rows = await session.execute(
            select(ranked_graphs.c.gid, ranked_graphs.c.pid, ranked_graphs.c.ver).where(
                ranked_graphs.c.rn == 1
            )
        )
        latest_graphs = {row.pid: (row.gid, row.ver) for row in graph_rows}
        graph_ids = [gid for gid, _ver in latest_graphs.values()]
        nodes_by_graph: dict[uuid.UUID, list] = {}
        if graph_ids:
            node_rows = await session.execute(
                select(
                    CanvasNode.graph_id,
                    CanvasNode.node_type,
                    CanvasNode.config_json,
                    CanvasNode.updated_at,
                    CanvasNode.created_at,
                ).where(CanvasNode.graph_id.in_(graph_ids))
            )
            for row in node_rows:
                nodes_by_graph.setdefault(row.graph_id, []).append(
                    SimpleNamespace(
                        node_type=row.node_type,
                        config_json=row.config_json,
                        updated_at=row.updated_at,
                        created_at=row.created_at,
                    )
                )
        for project_id, (gid, ver) in latest_graphs.items():
            graph_shims[project_id] = [
                SimpleNamespace(version=ver, nodes=nodes_by_graph.get(gid, []))
            ]

    summaries = []
    for project in projects:
        latest_job = latest_jobs.get(project.id)
        if latest_job is None:
            continue
        # Inject the preloaded collection without ORM history events: a plain
        # assignment would lazy-load the old collection (MissingGreenlet in
        # async sessions) and defeat the batching.
        set_committed_value(
            latest_job, "artifacts", artifacts_by_job.get(latest_job.id, [])
        )
        summaries.append(
            _project_summary_with_graphs(project, latest_job, graph_shims.get(project.id))
        )
    return ProjectListResponse(
        projects=summaries,
        total=int(total or 0),
    )


def _project_summary_with_graphs(project, job, graphs) -> ProjectSummary:
    name = str(project.name or _project_name(job)).strip() or "未命名项目"
    cover_uri, cover_url, image_count = _project_cover(
        job, project, canvas_graphs=graphs
    )
    return ProjectSummary(
        project_id=str(project.id),
        job_id=str(job.id),
        name=name,
        product_id=job.product_id,
        status=JobStatus(job.status),
        duration_sec=job.duration_sec,
        platform=job.platform,
        cover_uri=cover_uri,
        cover_url=cover_url,
        image_count=image_count,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.post("", response_model=CreateVideoJobResponse, status_code=status.HTTP_201_CREATED)
async def create_video_job(
    body: CreateVideoJobRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreateVideoJobResponse:
    await refresh_provider_overrides(session)
    try:
        body.llm_provider, body.llm_model = validate_llm_selection(
            body.llm_provider,
            body.llm_model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if body.product is not None:
        product_uris = [
            *body.product.assets.images,
            *body.product.assets.videos,
            *(attachment.uri for attachment in body.product.assets.files),
            *([body.product.assets.logo] if body.product.assets.logo else []),
        ]
        await ensure_uris_access(session, product_uris, user)
    orch = OrchestratorService(session)
    try:
        job = await orch.create_job(
            body,
            owner_user_id=uuid.UUID(user.id),
            actor_role=user.role,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Snapshot before further commits expire ORM attributes (async-safe).
    job_id = job.id
    version = job.current_version
    work_mode = (body.work_mode or "agent").strip().lower()
    if work_mode != "pipeline":
        # Canvas projects run through Agent SSE turns or direct node execution.
        return CreateVideoJobResponse(
            project_id=str(job.project_id), job_id=str(job_id), status=JobStatus.READY
        )
    starters = await orch.enqueue_start(job_id)
    await _enqueue_pipeline(session, job_id, [t.value for t in starters], version)
    return CreateVideoJobResponse(
        project_id=str(job.project_id),
        job_id=str(job_id),
        status=JobStatus.VALIDATING,
    )


@router.get(
    "/{job_id}/agent-sessions",
    response_model=AgentSessionListResponse,
)
async def list_agent_sessions(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> AgentSessionListResponse:
    """List every Agent session in the current project, newest first."""

    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, with_details=False)
    conversations = list(
        (
            await session.scalars(
                select(Conversation)
                .where(Conversation.project_id == job.project_id)
                .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
            )
        )
        .unique()
        .all()
    )
    summaries = await _agent_session_summaries(session, conversations)
    return AgentSessionListResponse(
        sessions=summaries,
        latest_session_id=summaries[0].id if summaries else None,
    )


@router.post(
    "/{job_id}/agent-sessions",
    response_model=AgentSessionDetailResponse,
    status_code=201,
)
async def create_agent_session(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> AgentSessionDetailResponse:
    """Create an empty Agent session in the current project."""

    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, write=True, with_details=False)
    conversation = Conversation(project_id=job.project_id)
    session.add(conversation)
    await session.flush()
    await session.commit()
    await session.refresh(conversation)
    return AgentSessionDetailResponse(
        session=_agent_session_summary(conversation, []),
        messages=[],
    )


@router.put(
    "/{job_id}/agent-sessions/{session_id}/skill",
    response_model=CreativeSkillBindingResponse,
)
async def bind_agent_session_skill(
    job_id: str,
    session_id: str,
    body: CreativeSkillBindRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreativeSkillBindingResponse:
    """Bind the Skill's current published version to one writable session."""

    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, write=True, with_details=False)
    conversation = await _locked_project_conversation(
        session,
        project_id=job.project_id,
        session_id=session_id,
    )
    actor_id = uuid.UUID(user.id)
    skill = await session.scalar(
        select(CreativeSkill)
        .where(
            CreativeSkill.id == body.skill_id,
            CreativeSkill.owner_user_id == actor_id,
        )
        .with_for_update()
    )
    if skill is None or skill.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Skill not found")
    if skill.status != "active" or skill.current_version < 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "skill_not_active",
                "message": "只能绑定已发布且启用的 Creative Skill",
            },
        )
    version = await session.scalar(
        select(CreativeSkillVersion)
        .where(
            CreativeSkillVersion.skill_id == skill.id,
            CreativeSkillVersion.version == skill.current_version,
        )
        .with_for_update()
    )
    if version is None:
        raise HTTPException(
            status_code=409,
            detail={"code": "skill_version_missing"},
        )
    await refresh_provider_overrides(session)
    try:
        manifest = CreativeSkillManifestV1.model_validate(dict(version.manifest_json or {}))
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "skill_binding_invalid",
                "message": "Creative Skill 已发布版本配置无效",
            },
        ) from exc
    # Cover is list metadata for the registry; re-authorize when present, but do
    # not block binding solely because a published version has no cover.
    cover_asset_id = skill.cover_asset_id
    asset_ids = list(manifest.reference_asset_ids)
    if cover_asset_id is not None:
        asset_ids.append(cover_asset_id)
    authorized = await authorized_assets_by_id(
        session,
        asset_ids,
        user,
        for_update=True,
    )
    validation = validate_creative_skill(
        manifest,
        authorized_asset_ids=set(authorized),
        cover_asset_id=cover_asset_id,
        require_cover=False,
    )
    errors = [issue for issue in validation.issues if issue.level == "error"]
    if errors:
        _raise_skill_validation(errors)

    now = datetime.now(UTC)
    binding = await session.get(ConversationSkillBinding, conversation.id)
    if binding is None:
        binding = ConversationSkillBinding(
            conversation_id=conversation.id,
            skill_id=skill.id,
            skill_version=version.version,
            bound_by_user_id=actor_id,
            bound_at=now,
            updated_at=now,
        )
        session.add(binding)
    else:
        binding.skill_id = skill.id
        binding.skill_version = version.version
        binding.bound_by_user_id = actor_id
        binding.bound_at = now
        binding.updated_at = now
    conversation.updated_at = now
    await session.flush()
    await audit(
        session,
        action="conversation_skill.bind",
        user=user,
        resource_type="conversation",
        resource_id=conversation.id,
        detail={
            "skill_id": str(skill.id),
            "skill_version": version.version,
            "content_hash": version.content_hash,
        },
    )
    response = CreativeSkillBindingResponse(
        binding=CreativeSkillBindingSummary(
            skill_id=skill.id,
            version=version.version,
            name=manifest.name,
            content_hash=version.content_hash,
            availability="active",
            bound_at=binding.bound_at,
            updated_at=binding.updated_at,
        )
    )
    await session.commit()
    return response


@router.delete(
    "/{job_id}/agent-sessions/{session_id}/skill",
    response_model=CreativeSkillBindingResponse,
)
async def unbind_agent_session_skill(
    job_id: str,
    session_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreativeSkillBindingResponse:
    """Remove the next-turn Skill selection without touching run snapshots."""

    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, write=True, with_details=False)
    conversation = await _locked_project_conversation(
        session,
        project_id=job.project_id,
        session_id=session_id,
    )
    binding = await session.scalar(
        select(ConversationSkillBinding)
        .where(ConversationSkillBinding.conversation_id == conversation.id)
        .with_for_update()
    )
    previous = (
        {
            "skill_id": str(binding.skill_id),
            "skill_version": binding.skill_version,
        }
        if binding is not None
        else {}
    )
    if binding is not None:
        await session.delete(binding)
    conversation.updated_at = datetime.now(UTC)
    await audit(
        session,
        action="conversation_skill.unbind",
        user=user,
        resource_type="conversation",
        resource_id=conversation.id,
        detail=previous,
    )
    await session.commit()
    return CreativeSkillBindingResponse(binding=None)


@router.get(
    "/{job_id}/agent-sessions/{session_id}",
    response_model=AgentSessionDetailResponse,
)
async def get_agent_session(
    job_id: str,
    session_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> AgentSessionDetailResponse:
    """Read one Agent session and its ordered persisted messages."""

    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, with_details=False)
    conversation = await _project_conversation(
        session,
        project_id=job.project_id,
        session_id=session_id,
    )
    assert conversation is not None
    await refresh_provider_overrides(session)
    active_skill = _skill_binding_summary(
        await _resolve_conversation_skill(
            session,
            conversation_id=conversation.id,
            user=user,
        )
    )
    messages = list(
        (
            await session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.sequence.asc())
            )
        ).all()
    )
    runs = list(
        (
            await session.scalars(
                select(AgentRun)
                .where(AgentRun.conversation_id == conversation.id)
                .order_by(AgentRun.started_at.asc())
            )
        ).all()
    )
    run_ids = [run.id for run in runs]
    newest_events = (
        list(
            (
                await session.scalars(
                    select(AgentEvent)
                    .where(AgentEvent.agent_run_id.in_(run_ids))
                    .order_by(AgentEvent.created_at.desc(), AgentEvent.sequence.desc())
                    .limit(201)
                )
            ).all()
        )
        if run_ids
        else []
    )
    events_truncated = len(newest_events) > 200
    events = list(reversed(newest_events[:200]))
    events_by_run: dict[uuid.UUID, list[AgentEvent]] = {}
    for event in events:
        events_by_run.setdefault(event.agent_run_id, []).append(event)
    return AgentSessionDetailResponse(
        session=_agent_session_summary(conversation, messages),
        active_skill=active_skill,
        events_truncated=events_truncated,
        messages=[
            AgentSessionMessage(
                id=str(item.id),
                role=item.role,
                content=item.content,
                sequence=item.sequence,
                status=item.status,
                created_at=item.created_at,
                completed_at=item.completed_at,
                question_kind=(
                    "approval"
                    if isinstance(item.meta, dict)
                    and isinstance(item.meta.get("pending_approval"), dict)
                    else "clarification"
                    if isinstance(item.meta, dict) and item.meta.get("question_options")
                    else None
                ),
                question_options=[
                    str(option)
                    for option in (
                        item.meta.get("question_options") or []
                        if isinstance(item.meta, dict)
                        else []
                    )
                    if str(option).strip()
                ],
                pending_approval=(
                    item.meta.get("pending_approval")
                    if isinstance(item.meta, dict)
                    and isinstance(item.meta.get("pending_approval"), dict)
                    else None
                ),
            )
            for item in messages
        ],
        runs=[
            AgentRunHistory(
                id=str(run.id),
                trigger_message_id=(
                    str(run.trigger_message_id) if run.trigger_message_id else None
                ),
                assistant_message_id=(
                    str(run.assistant_message_id) if run.assistant_message_id else None
                ),
                execution_mode=run.execution_mode,
                status=run.status,
                wait_reason=run.wait_reason,
                started_at=run.started_at,
                finished_at=run.finished_at,
                failure_stage=run.failure_stage,
                error_message=run.error_message,
                input_tokens=run.input_tokens,
                output_tokens=run.output_tokens,
                media_task_count=int(run.media_task_count or 0),
                media_output_count=int(run.media_output_count or 0),
                media_estimated_cost_cny=(
                    float(run.media_estimated_cost_cny)
                    if run.media_estimated_cost_cny is not None
                    else float(run.media_cost_cny)
                    if run.media_cost_cny is not None
                    else None
                ),
                media_settled_cost_cny=(
                    float(run.media_settled_cost_cny)
                    if run.media_settled_cost_cny is not None
                    else None
                ),
                media_cost_unknown=bool(run.media_cost_unknown),
                llm_estimated_cost_cny=(
                    float(run.llm_estimated_cost_cny)
                    if run.llm_estimated_cost_cny is not None
                    else None
                ),
                llm_cost_unknown=bool(run.llm_cost_unknown),
                unknown_cost_sources=[str(source) for source in (run.unknown_cost_sources or [])],
                skill=_skill_run_summary(run, user=user),
                events=[
                    AgentEventSummary(
                        sequence=event.sequence,
                        event_type=event.event_type,
                        tool_name=event.tool_name,
                        input=bounded_agent_payload(event.input_json or {}),
                        output=bounded_agent_payload(event.output_json or {}),
                        created_at=event.created_at,
                    )
                    for event in events_by_run.get(run.id, [])
                ],
            )
            for run in runs
        ],
    )


def _agent_run_status_payload(run: AgentRun | None, *, active: bool) -> AgentRunStatusResponse:
    if run is None:
        return AgentRunStatusResponse(active=False)
    return AgentRunStatusResponse(
        active=active,
        run_id=str(run.id),
        conversation_id=(
            str(run.conversation_id) if getattr(run, "conversation_id", None) is not None else None
        ),
        status=run.status,
        wait_reason=getattr(run, "wait_reason", None),
        started_at=run.started_at,
        finished_at=run.finished_at,
        provider=run.provider,
        model=run.model,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        media_cost_cny=getattr(run, "media_cost_cny", None),
        media_cost_unknown=bool(getattr(run, "media_cost_unknown", False)),
        media_task_count=int(getattr(run, "media_task_count", 0) or 0),
        media_output_count=int(getattr(run, "media_output_count", 0) or 0),
        media_estimated_cost_cny=(
            float(run.media_estimated_cost_cny)
            if getattr(run, "media_estimated_cost_cny", None) is not None
            else float(run.media_cost_cny)
            if getattr(run, "media_cost_cny", None) is not None
            else None
        ),
        media_settled_cost_cny=(
            float(run.media_settled_cost_cny)
            if getattr(run, "media_settled_cost_cny", None) is not None
            else None
        ),
        llm_estimated_cost_cny=(
            float(run.llm_estimated_cost_cny)
            if getattr(run, "llm_estimated_cost_cny", None) is not None
            else None
        ),
        llm_cost_unknown=bool(getattr(run, "llm_cost_unknown", False)),
        unknown_cost_sources=[
            str(source) for source in (getattr(run, "unknown_cost_sources", []) or [])
        ],
        failure_stage=getattr(run, "failure_stage", None),
        error_message=run.error_message,
    )


@router.get(
    "/{job_id}/agent-run",
    response_model=AgentRunStatusResponse,
)
async def get_agent_run_status(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> AgentRunStatusResponse:
    """Return the live Agent turn if any, else the latest finished turn."""

    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, with_details=False)
    running = await session.scalar(
        select(AgentRun)
        .where(
            AgentRun.project_id == job.project_id,
            AgentRun.status.in_(["running", "waiting_task", "resume_pending"]),
        )
        .order_by(AgentRun.started_at.desc())
        .limit(1)
    )
    if running is not None:
        return _agent_run_status_payload(running, active=True)
    latest = await session.scalar(
        select(AgentRun)
        .where(AgentRun.project_id == job.project_id)
        .order_by(AgentRun.started_at.desc())
        .limit(1)
    )
    return _agent_run_status_payload(latest, active=False)


@router.post(
    "/{job_id}/agent-run/release",
    response_model=AgentRunReleaseResponse,
)
async def release_agent_run(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> AgentRunReleaseResponse:
    """Force-release stuck running Agent turns for this project.

    Use when the UI shows no live stream but the project still reports an
    occupied Agent slot (disconnected SSE / crashed tab).
    """

    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, write=True, with_details=False)
    await session.execute(select(Project.id).where(Project.id == job.project_id).with_for_update())
    running_runs = list(
        (
            await session.scalars(
                select(AgentRun)
                .where(
                    AgentRun.project_id == job.project_id,
                    AgentRun.status.in_(["running", "waiting_task", "resume_pending"]),
                )
                .with_for_update()
            )
        ).all()
    )
    finished_at = datetime.now(UTC)
    released_ids: list[str] = []
    for run in running_runs:
        run.status = "cancelled"
        run.error_message = "用户手动释放卡住的 Agent 轮次"
        run.failure_stage = run.failure_stage or "release.manual"
        run.finished_at = finished_at
        released_ids.append(str(run.id))
        assistant_message_id = getattr(run, "assistant_message_id", None)
        if (
            assistant_message_id is None
            and run.conversation_id is not None
            and run.message_id is not None
        ):
            trigger_sequence = await session.scalar(
                select(Message.sequence).where(Message.id == run.message_id)
            )
            if trigger_sequence is not None:
                legacy_candidates = list(
                    (
                        await session.scalars(
                            select(Message)
                            .where(
                                Message.conversation_id == run.conversation_id,
                                Message.role == "assistant",
                                Message.status.in_(["streaming", "pending"]),
                                Message.sequence > int(trigger_sequence),
                            )
                            .order_by(Message.sequence.asc())
                            .limit(2)
                        )
                    ).all()
                )
                if len(legacy_candidates) == 1:
                    assistant_message_id = legacy_candidates[0].id
                elif len(legacy_candidates) > 1:
                    log.warning(
                        "agent_run_release_legacy_message_ambiguous",
                        run_id=str(run.id),
                        candidate_count=len(legacy_candidates),
                    )
        if assistant_message_id is not None:
            await session.execute(
                update(Message)
                .where(
                    Message.id == assistant_message_id,
                    Message.role == "assistant",
                    Message.status.in_(["streaming", "pending"]),
                )
                .values(
                    status="cancelled",
                    completed_at=finished_at,
                    content="已手动释放卡住的 Agent 轮次",
                )
            )
        if run.conversation_id is not None:
            await session.execute(
                update(Conversation)
                .where(Conversation.id == run.conversation_id)
                .values(updated_at=finished_at)
            )
    if str(job.status) == JobStatus.PLANNING.value:
        job.status = JobStatus.READY.value
        job.error_message = None
    await session.commit()
    count = len(released_ids)
    preserved_task_count = 0
    if released_ids and hasattr(session, "scalar"):
        preserved_task_count = int(
            await session.scalar(
                select(func.count(JobTask.id))
                .join(AgentRunTask, AgentRunTask.task_id == JobTask.id)
                .where(
                    AgentRunTask.agent_run_id.in_([uuid.UUID(run_id) for run_id in released_ids]),
                    JobTask.status.in_(["pending", "running"]),
                )
            )
            or 0
        )
    return AgentRunReleaseResponse(
        released=count,
        run_ids=released_ids,
        preserved_task_count=preserved_task_count,
        message=(
            (
                f"已释放 {count} 个 Agent 轮次；"
                f"保留 {preserved_task_count} 个已入队任务，可在任务面板单独取消。"
                if preserved_task_count
                else f"已释放 {count} 个 Agent 轮次。"
            )
            if count
            else "当前没有占用中的 Agent 轮次。"
        ),
    )


@router.post("/{job_id}/agent-stream")
async def stream_agent_message(
    job_id: str,
    body: AgentMessageRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> StreamingResponse:
    """Run one ReAct turn and stream observable decisions/tool calls over SSE."""

    from boombuble.agents.react_agent import ReactAgentRuntime
    from boombuble.db.models import Artifact

    jid = _parse_job_id(job_id)
    orch = OrchestratorService(session)
    job = await get_authorized_job(session, jid, user, write=True, with_details=False)
    await refresh_provider_overrides(session)
    meta = dict(job.meta or {})
    if (meta.get("work_mode") or "pipeline") not in {"agent", "free"}:
        raise HTTPException(status_code=400, detail="job is not canvas mode")
    try:
        selected_llm_provider, selected_llm_model = validate_llm_selection(
            body.llm_provider,
            body.llm_model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    active_llm_provider = selected_llm_provider or str(meta.get("llm_provider") or "")
    active_llm_model = selected_llm_model or str(meta.get("llm_model") or "")
    job_project_id = job.project_id
    job_trace_id = str(job.trace_id or "")
    job_product_brief = dict(job.product_brief or {})
    if body.reference_images or body.attachments:
        attachment_uris = [
            *body.reference_images,
            *(attachment.uri for attachment in body.attachments),
        ]
        await ensure_uris_access(session, attachment_uris, user)
    conversation = await _project_conversation(
        session,
        project_id=job_project_id,
        session_id=body.session_id,
    )
    if conversation is None:
        conversation = Conversation(project_id=job_project_id)
        session.add(conversation)
        await session.flush()
        selected_conversation_id = conversation.id
        await session.commit()
    else:
        selected_conversation_id = conversation.id

    async def run_event_stream():
        nonlocal job, meta
        message = body.message.strip()
        trace_id = job_trace_id
        project_id = job_project_id
        product_brief = dict(job_product_brief)
        assets = dict(product_brief.get("assets") or {})
        image_uris = list(assets.get("images") or [])
        for uri in body.reference_images:
            if uri not in image_uris:
                image_uris.append(uri)
        if image_uris:
            # Keep authorized storage URIs intact. The runtime resolves each
            # visual exactly once into a provider-readable URL or data URL.
            assets["images"] = [str(uri) for uri in image_uris[:9]]
            product_brief["assets"] = assets
        trace: list[dict] = []
        event_state = AgentRunEventState()
        run_usage = AgentUsageAccumulator()
        settings = get_settings()
        # The project row lock closes the race between checking for a live run
        # and inserting the next one; stale runs expire after a bounded lease.
        if not await _acquire_agent_run_slot(
            session,
            project_id,
            lease_seconds=max(
                settings.react_run_lease_sec,
                int(settings.react_max_steps * settings.react_step_timeout_sec) + 60,
            ),
            # Disconnects often leave status=running with no further events.
            idle_seconds=max(180, int(settings.react_step_timeout_sec * 3)),
            # Validate the selected Skill before superseding an older
            # background continuation.
            supersede_waiting=False,
        ):
            await session.commit()
            error_event = {
                "type": "error",
                "code": "agent_run_conflict",
                "message": (
                    "当前项目仍有未结束的 Agent 轮次占用中。"
                    "请点击「停止 Agent」后重试；"
                    "若界面没有进行中的对话，稍等片刻会自动释放卡住的轮次。"
                ),
            }
            yield f"data: {json.dumps(error_event, ensure_ascii=False)}\n\n"
            return
        conversation = await session.scalar(
            select(Conversation)
            .where(
                Conversation.id == selected_conversation_id,
                Conversation.project_id == project_id,
            )
            .with_for_update()
        )
        if conversation is None:
            error_event = {"type": "error", "message": "Agent session not found"}
            yield f"data: {json.dumps(error_event, ensure_ascii=False)}\n\n"
            return
        resolved_skill = await _resolve_conversation_skill(
            session,
            conversation_id=conversation.id,
            user=user,
            for_update=True,
        )
        if resolved_skill is not None and resolved_skill.availability != "active":
            availability = resolved_skill.availability
            await session.rollback()
            error_event = {
                "type": "error",
                "code": "skill_binding_unavailable",
                "availability": availability,
                "message": ("当前会话绑定的 Creative Skill 已不可用。请移除或重新选择后再发送。"),
            }
            yield f"data: {json.dumps(error_event, ensure_ascii=False)}\n\n"
            return
        run_skill_snapshot = _skill_snapshot(resolved_skill)
        await _supersede_waiting_agent_runs(
            session,
            project_id,
            now=datetime.now(UTC),
        )
        stored_messages = list(
            (
                await session.scalars(
                    select(Message)
                    .where(
                        Message.conversation_id == conversation.id,
                        Message.role.in_(["user", "assistant"]),
                        Message.status == "completed",
                    )
                    .order_by(Message.sequence.desc())
                    .limit(20)
                )
            ).all()
        )
        stored_messages.reverse()
        previous_assistant_message = next(
            (
                item
                for item in reversed(stored_messages)
                if item.role == "assistant" and isinstance(item.meta, dict)
            ),
            None,
        )
        # Snapshot before commit: expire_on_commit=True makes later ORM attribute
        # access trigger async lazy loads and MissingGreenlet in this stream.
        previous_assistant_message_id = (
            previous_assistant_message.id if previous_assistant_message is not None else None
        )
        previous_assistant_meta = (
            dict(previous_assistant_message.meta or {})
            if previous_assistant_message is not None
            else {}
        )
        assistant_message_by_id = {
            item.id: item
            for item in stored_messages
            if item.role == "assistant" and isinstance(item.meta, dict)
        }
        assistant_meta_by_id = {
            item_id: dict(item.meta or {}) for item_id, item in assistant_message_by_id.items()
        }
        pending_approval = (
            dict(previous_assistant_meta.get("pending_approval") or {})
            if isinstance(previous_assistant_meta.get("pending_approval"), dict)
            else None
        )
        event_state.pending_approval = pending_approval
        history = [
            {"role": item.role, "content": item.content}
            for item in stored_messages
            if item.content.strip()
        ]
        next_sequence = (
            int(
                await session.scalar(
                    select(func.coalesce(func.max(Message.sequence), -1)).where(
                        Message.conversation_id == conversation.id
                    )
                )
                or -1
            )
            + 1
        )
        now = datetime.now(UTC)
        user_message = Message(
            id=uuid.uuid4(),
            conversation_id=conversation.id,
            role="user",
            content=message,
            sequence=next_sequence,
            status="completed",
            completed_at=now,
        )
        assistant_message = Message(
            id=uuid.uuid4(),
            conversation_id=conversation.id,
            role="assistant",
            content="",
            sequence=next_sequence + 1,
            status="streaming",
        )
        history.append({"role": "user", "content": message})
        conversation.updated_at = now
        session.add_all([user_message, assistant_message])
        # AgentRun.message_id has a database foreign key to Message. Flush the
        # messages first because no ORM relationship links these pending rows,
        # so SQLAlchemy cannot reliably infer their insert order.
        await session.flush()
        # The stream may have waited on the project/conversation locks after
        # the outer request refreshed this cache. Bind the exact row now.
        await refresh_provider_overrides(session)
        llm_default = provider_runtime_snapshot()["llm"]
        llm_execution_snapshot = build_provider_execution_snapshot(
            str(active_llm_provider or llm_default["provider"]),
            "llm",
            str(active_llm_model or "").strip() or None,
        )
        agent_run = AgentRun(
            id=uuid.uuid4(),
            project_id=project_id,
            conversation_id=conversation.id,
            job_id=jid,
            created_by_user_id=uuid.UUID(user.id),
            trigger_message_id=user_message.id,
            assistant_message_id=assistant_message.id,
            # Retain the historical meaning for compatibility readers.
            message_id=user_message.id,
            execution_mode=body.execution_mode,
            client_request_id=body.client_request_id,
            skill_id=(resolved_skill.skill.id if resolved_skill is not None else None),
            skill_version=(resolved_skill.version.version if resolved_skill is not None else None),
            skill_snapshot=run_skill_snapshot,
            status="running",
            checkpoint_json=build_agent_checkpoint(
                execution_mode=body.execution_mode,
                wait_reason=None,
                turn_scope=None,
                pending_approval=None,
                llm_provider_snapshot=llm_execution_snapshot,
            ),
            last_event_at=now,
            provider=str(llm_execution_snapshot["name"]),
            model=str(llm_execution_snapshot.get("model") or "") or None,
            config_version=int(llm_execution_snapshot.get("config_version") or 0),
        )
        session.add(agent_run)
        run_provider = agent_run.provider
        run_model = agent_run.model
        run_config_version = agent_run.config_version
        conversation_id = conversation.id
        assistant_message_id = assistant_message.id
        agent_run_id = agent_run.id
        await session.commit()
        # Ensures disconnect/crash cannot leave the project slot blocked.
        slot_closed = False

        if body.approval is not None:
            approval_id = body.approval.approval_id
            approval_row = await session.scalar(
                select(AgentApproval).where(AgentApproval.id == approval_id).with_for_update()
            )
            approval_source_message_id = (
                approval_row.source_message_id if approval_row is not None else None
            )
            approval_source_meta = dict(assistant_meta_by_id.get(approval_source_message_id) or {})
            if approval_source_message_id is not None and not approval_source_meta:
                approval_source_message = await session.scalar(
                    select(Message).where(Message.id == approval_source_message_id)
                )
                if (
                    approval_source_message is not None
                    and approval_source_message.conversation_id == conversation_id
                    and approval_source_message.role == "assistant"
                    and isinstance(approval_source_message.meta, dict)
                ):
                    assistant_message_by_id[approval_source_message_id] = approval_source_message
                    approval_source_meta = dict(approval_source_message.meta or {})
            source_pending_approval = (
                dict(approval_source_meta.get("pending_approval") or {})
                if isinstance(approval_source_meta.get("pending_approval"), dict)
                else None
            )
            approval_is_current = bool(
                approval_row is not None
                and approval_row.status == "pending"
                and approval_row.project_id == project_id
                and approval_row.conversation_id == conversation_id
                and approval_source_message_id is not None
                and source_pending_approval
                and str(source_pending_approval.get("id") or "") == approval_id
                and approval_row.expires_at >= datetime.now(UTC)
            )
            if not approval_is_current:
                failed_at = datetime.now(UTC)
                stale_message = "该审批已失效、已被处理或不属于当前会话，请重新发起操作。"
                if (
                    approval_row is not None
                    and approval_row.project_id == project_id
                    and approval_row.conversation_id == conversation_id
                    and approval_source_message_id is not None
                    and source_pending_approval
                    and str(source_pending_approval.get("id") or "") == approval_id
                ):
                    cleared_source_meta = dict(approval_source_meta)
                    cleared_source_meta["pending_approval"] = None
                    await session.execute(
                        update(Message)
                        .where(Message.id == approval_source_message_id)
                        .values(meta=cleared_source_meta)
                    )
                await session.execute(
                    update(Message)
                    .where(Message.id == assistant_message_id)
                    .values(
                        content=stale_message,
                        status="failed",
                        completed_at=failed_at,
                    )
                )
                await session.execute(
                    update(AgentRun)
                    .where(AgentRun.id == agent_run_id)
                    .values(
                        status="failed",
                        error_message=stale_message,
                        failure_stage="approval.stale",
                        finished_at=failed_at,
                    )
                )
                await session.commit()
                yield (
                    "data: "
                    + json.dumps(
                        {"type": "session", "session_id": str(conversation_id)},
                        ensure_ascii=False,
                    )
                    + "\n\n"
                )
                yield (
                    "data: "
                    + json.dumps(
                        {
                            "type": "error",
                            "code": "approval_stale",
                            "message": stale_message,
                            "failure_stage": "approval.stale",
                        },
                        ensure_ascii=False,
                    )
                    + "\n\n"
                )
                return
            # Bind approval consumption to the message that issued this exact
            # authorization. A later assistant message must not invalidate it.
            previous_assistant_message_id = approval_source_message_id
            previous_assistant_meta = approval_source_meta
            previous_assistant_message = assistant_message_by_id.get(approval_source_message_id)
            pending_approval = source_pending_approval
            if body.approval.decision == "reject":
                rejected_at = datetime.now(UTC)
                approval_row.status = "rejected"
                approval_row.decision = "reject"
                approval_row.decided_by_user_id = uuid.UUID(user.id)
                approval_row.decided_at = rejected_at
                if previous_assistant_message_id is not None:
                    # Prefer SQL update so we never *read* an expired ORM identity
                    # after the turn-start commit (MissingGreenlet under async).
                    cleared_source_meta = dict(previous_assistant_meta)
                    cleared_source_meta["pending_approval"] = None
                    await session.execute(
                        update(Message)
                        .where(Message.id == previous_assistant_message_id)
                        .values(meta=cleared_source_meta)
                    )
                    # Best-effort local write for unexpired test doubles; never
                    # re-read attributes from the possibly-expired instance.
                    if previous_assistant_message is not None:
                        try:
                            previous_assistant_message.meta = cleared_source_meta
                        except Exception:  # noqa: BLE001
                            pass
                pending_approval = None
                acknowledgement = "已取消该操作，画布和媒体任务均未执行。"
                history.append({"role": "assistant", "content": acknowledgement})
                await session.execute(
                    update(Message)
                    .where(Message.id == assistant_message_id)
                    .values(
                        content=acknowledgement,
                        status="completed",
                        completed_at=rejected_at,
                        meta={"question_options": [], "pending_approval": None},
                    )
                )
                await session.execute(
                    update(Conversation)
                    .where(Conversation.id == conversation_id)
                    .values(updated_at=rejected_at)
                )
                await session.execute(
                    update(AgentRun)
                    .where(AgentRun.id == agent_run_id)
                    .values(status="completed", finished_at=rejected_at)
                )
                await session.commit()

                def reject_turn(current: dict[str, Any]) -> dict[str, Any]:
                    return {
                        **current,
                        "agent_runtime": "react",
                        "agent_session_id": str(conversation_id),
                        "agent_interaction": "respond",
                        "agent_response": acknowledgement,
                        "agent_questions": [],
                        "agent_question_options": [],
                        "agent_messages": history[-20:],
                        "agent_continuation": False,
                    }

                await CanvasService(session).merge_job_meta(
                    jid,
                    reject_turn,
                    status=JobStatus.READY.value,
                )
                yield (
                    "data: "
                    + json.dumps(
                        {"type": "session", "session_id": str(conversation_id)},
                        ensure_ascii=False,
                    )
                    + "\n\n"
                )
                yield (
                    "data: "
                    + json.dumps({"type": "message.start", "message": ""}, ensure_ascii=False)
                    + "\n\n"
                )
                yield (
                    "data: "
                    + json.dumps(
                        {"type": "message.delta", "delta": acknowledgement},
                        ensure_ascii=False,
                    )
                    + "\n\n"
                )
                yield (
                    "data: "
                    + json.dumps(
                        {"type": "message.done", "message": acknowledgement},
                        ensure_ascii=False,
                    )
                    + "\n\n"
                )
                yield (
                    "data: "
                    + json.dumps(
                        {
                            "type": "done",
                            "status": "complete",
                            "run_id": str(agent_run_id),
                            "run_status": "completed",
                            "persisted": True,
                        },
                        ensure_ascii=False,
                    )
                    + "\n\n"
                )
                return

        def begin_turn(current: dict[str, Any]) -> dict[str, Any]:
            previous_question_options = [
                str(item)
                for item in (previous_assistant_meta.get("question_options") or [])
                if str(item).strip()
            ]
            return {
                **current,
                **(
                    {
                        "llm_provider": selected_llm_provider,
                        "llm_model": selected_llm_model,
                    }
                    if selected_llm_provider and selected_llm_model
                    else {}
                ),
                "agent_runtime": "react",
                "agent_execution_mode": body.execution_mode,
                "agent_session_id": str(conversation_id),
                "agent_messages": history[-20:],
                "agent_response": "",
                "agent_questions": [],
                "agent_question_options": previous_question_options,
                "agent_limit_reached": False,
                "agent_continuation": bool(previous_assistant_meta.get("continuation")),
                "workflow_plan": None,
            }

        try:
            next_meta, version = await CanvasService(session).merge_job_meta(
                jid,
                begin_turn,
                status=JobStatus.PLANNING.value,
                increment_version=True,
            )
        except Exception:
            await _finalize_orphaned_agent_run(
                session,
                agent_run_id=agent_run_id,
                assistant_message_id=assistant_message_id,
                conversation_id=conversation_id,
                error_message="Agent 会话初始化失败，占用已自动释放",
            )
            raise
        meta = next_meta
        session_event = {"type": "session", "session_id": str(conversation_id)}
        yield f"data: {json.dumps(session_event, ensure_ascii=False)}\n\n"

        try:
            attachment_files = [
                attachment.model_dump(mode="json") for attachment in body.attachments
            ]
            if attachment_files:
                from boombuble.agents.attachment_context import load_attachment_context

                product_brief["attachment_context"] = await load_attachment_context(
                    attachment_files
                )
            skill_manifest = parse_skill_manifest(run_skill_snapshot)
            effective_media_runs, effective_confirmation = effective_cost_limits(
                server_max_media_runs=settings.react_max_media_runs,
                server_confirmation_cny=settings.react_cost_confirmation_cny,
                skill_manifest=skill_manifest,
            )
            llm_provider_configs = {
                (str(run_provider), "llm"): dict(llm_execution_snapshot.get("config") or {})
            }
            # Job metadata is only a compatibility mirror. A legacy client or
            # stale write may have drifted it after the normalized head was
            # created, so the model must receive the same authoritative graph
            # that manual execution and background resume use.
            authoritative_graph = await CanvasService(session).get_graph(jid)
            event_state.pending_approval = pending_approval
            runtime = ReactAgentRuntime(
                job_id=jid,
                version=version,
                trace_id=trace_id,
                interpret_goal=True,
                product_brief=product_brief,
                conversation=history[-20:],
                # Conversation-scoped state must not leak through project meta.
                job_meta={
                    **next_meta,
                    "free_graph": authoritative_graph,
                    "free_graph_revision": authoritative_graph.get("revision"),
                    "llm_provider": run_provider,
                    "llm_model": run_model,
                    "agent_question_options": previous_assistant_meta.get("question_options") or [],
                    "agent_trace": previous_assistant_meta.get("trace") or [],
                    "agent_continuation": bool(previous_assistant_meta.get("continuation")),
                    "agent_pending_approval": pending_approval,
                    "agent_turn_scope": previous_assistant_meta.get("turn_scope") or {},
                },
                session=session,
                max_steps=settings.react_max_steps,
                step_timeout_sec=settings.react_step_timeout_sec,
                request_base=str(request.base_url),
                max_media_runs=effective_media_runs,
                cost_mode=settings.react_cost_mode,
                cost_confirmation_cny=effective_confirmation,
                actor_user_id=uuid.UUID(user.id),
                agent_run_id=agent_run_id,
                task_wait_timeout_sec=settings.react_task_wait_timeout_sec,
                task_poll_interval_sec=settings.react_task_poll_interval_sec,
                execution_mode=body.execution_mode,
                approval_response=(
                    body.approval.model_dump(mode="json") if body.approval is not None else None
                ),
                approval_source_message_id=previous_assistant_message_id,
                approval_project_id=project_id,
                approval_conversation_id=conversation_id,
                persistent_approvals=True,
                skill_snapshot=run_skill_snapshot,
                llm_config_version=int(run_config_version or 0),
                llm_provider_snapshot=llm_execution_snapshot,
                llm_provider_configs=llm_provider_configs,
                turn_assets=[
                    *_skill_reference_turn_assets(resolved_skill),
                    *[
                        {
                            "uri": uri,
                            "name": f"参考图 {index + 1}",
                            "mime_type": "image/*",
                            "kind": "image",
                        }
                        for index, uri in enumerate(body.reference_images)
                    ],
                    *[attachment.model_dump(mode="json") for attachment in body.attachments],
                ],
            )
            async for raw_event in _coalesce_agent_deltas(runtime.run()):
                event = dict(raw_event)
                artifacts = event.pop("_artifacts", [])
                artifact_ids: list[str] = []
                for artifact in artifacts:
                    row = Artifact(
                        job_id=jid,
                        artifact_type=artifact.get("artifact_type") or "cover",
                        uri=artifact.get("uri") or "",
                        version=version,
                        variant_index=int(artifact.get("variant_index") or 0),
                        meta=artifact.get("metadata") or {},
                    )
                    session.add(row)
                    await session.flush()
                    await register_artifact_asset(session, row, job)
                    artifact_ids.append(str(row.id))
                if artifact_ids:
                    event["artifact_ids"] = artifact_ids
                run_usage.absorb_event(event)
                event_state.absorb(event)
                if event.get("type") in {"trace", "tool.call", "tool.result"}:
                    persisted_event = sanitize_agent_payload(event)
                    if not isinstance(persisted_event, dict):
                        persisted_event = {"type": str(event.get("type") or "trace")}
                    trace.append(persisted_event)
                    session.add(
                        AgentEvent(
                            agent_run_id=agent_run_id,
                            event_type=str(event.get("type")),
                            tool_name=(
                                str(
                                    event.get("tool")
                                    or event.get("tool_name")
                                    or event.get("name")
                                    or ""
                                )
                                or None
                            ),
                            input_json=bounded_agent_payload(
                                event.get("input")
                                or event.get("args")
                                or event.get("arguments")
                                or {}
                            ),
                            output_json=_agent_event_output(event),
                            sequence=len(trace) - 1,
                        )
                    )
                if event.get("type") == "question" and event_state.pending_approval:
                    await persist_pending_agent_approval(
                        session,
                        run_id=agent_run_id,
                        project_id=project_id,
                        conversation_id=conversation_id,
                        assistant_message_id=assistant_message_id,
                        pending_approval=event_state.pending_approval,
                        completed_at=datetime.now(UTC),
                    )
                    # The question is not visible to the client until both
                    # its scoped authorization row and recovery metadata are durable.
                    await session.execute(
                        update(Message)
                        .where(Message.id == assistant_message_id)
                        .values(
                            meta={
                                "question_options": event_state.question_options,
                                "pending_approval": event_state.pending_approval,
                                "trace": trace[-40:],
                            }
                        )
                    )
                    await session.commit()
                # Runtime completion is internal until all durable state has
                # committed. Sending it earlier lets the next client request
                # race the still-running database row.
                if event.get("type") == "done":
                    continue
                yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"

            # Persist audit events before the shared Project→AgentRun finalizer.
            await session.commit()
            finalization = await finalize_agent_run_turn(
                session,
                run_id=agent_run_id,
                project_id=project_id,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message_id,
                execution_mode=body.execution_mode,
                llm_provider_snapshot=llm_execution_snapshot,
                llm_provider=run_provider,
                llm_model=run_model,
                llm_config_version=run_config_version,
                state=event_state,
                usage=run_usage,
                trace=trace,
                resumed=False,
            )
            if finalization is None:
                await session.rollback()
                current_run = await session.get(AgentRun, agent_run_id)
                slot_closed = True
                persisted_terminal = {
                    **(
                        event_state.terminal_event
                        or {"type": "done", "status": event_state.runtime_status}
                    ),
                    "run_id": str(agent_run_id),
                    "run_status": (
                        str(current_run.status) if current_run is not None else "cancelled"
                    ),
                    "persisted": True,
                }
                yield (
                    f"data: {json.dumps(persisted_terminal, ensure_ascii=False, default=str)}\n\n"
                )
                return
            history.append({"role": "assistant", "content": event_state.final_message})
            await CanvasService(session).merge_job_meta(
                jid,
                lambda current: build_agent_turn_job_meta(
                    current,
                    conversation_id=conversation_id,
                    state=event_state,
                    usage=run_usage,
                    trace=trace,
                    history=history,
                ),
                status=JobStatus.READY.value,
            )
            slot_closed = True
            persisted_terminal = {
                **(
                    event_state.terminal_event
                    or {"type": "done", "status": event_state.runtime_status}
                ),
                "run_id": str(agent_run_id),
                "run_status": finalization.persisted_run_status,
                "persisted": True,
            }
            yield (f"data: {json.dumps(persisted_terminal, ensure_ascii=False, default=str)}\n\n")
        except asyncio.CancelledError:
            # Browser-side Stop closes the SSE request. Finalize the persisted
            # turn so it does not remain "streaming"/"running" in history.
            await session.rollback()
            cancelled_at = datetime.now(UTC)
            cancelled_state = AgentRunEventState(
                runtime_status="cancelled",
                turn_scope=dict(event_state.turn_scope),
                failure_stage=event_state.failure_stage or "cancel.user",
            )
            cancellation = await finalize_agent_run_turn(
                session,
                run_id=agent_run_id,
                project_id=project_id,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message_id,
                execution_mode=body.execution_mode,
                llm_provider_snapshot=llm_execution_snapshot,
                llm_provider=run_provider,
                llm_model=run_model,
                llm_config_version=run_config_version,
                state=cancelled_state,
                usage=run_usage,
                trace=trace,
                resumed=False,
                completed_at=cancelled_at,
                run_error_message="用户已停止本轮 Agent",
            )
            if cancellation is None:
                await session.rollback()
                slot_closed = True
                raise
            await CanvasService(session).merge_job_meta(
                jid,
                lambda current: build_agent_turn_job_meta(
                    current,
                    conversation_id=conversation_id,
                    state=cancelled_state,
                    usage=run_usage,
                    trace=trace,
                    history=history,
                ),
                status=JobStatus.READY.value,
            )
            slot_closed = True
            raise
        except Exception as exc:  # noqa: BLE001
            safe_error = sanitize_run_message(str(exc))
            await session.rollback()
            failed_at = datetime.now(UTC)
            failed_state = AgentRunEventState(
                final_message=safe_error,
                runtime_status="failed",
                turn_scope=dict(event_state.turn_scope),
                failure_stage=event_state.failure_stage or "runtime.error",
            )
            failure = await finalize_agent_run_turn(
                session,
                run_id=agent_run_id,
                project_id=project_id,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message_id,
                execution_mode=body.execution_mode,
                llm_provider_snapshot=llm_execution_snapshot,
                llm_provider=run_provider,
                llm_model=run_model,
                llm_config_version=run_config_version,
                state=failed_state,
                usage=run_usage,
                trace=trace,
                resumed=False,
                completed_at=failed_at,
                run_error_message=safe_error,
            )
            if failure is None:
                await session.rollback()
                current_run = await session.get(AgentRun, agent_run_id)
                slot_closed = True
                terminal = {
                    "type": "done",
                    "status": "cancelled",
                    "run_id": str(agent_run_id),
                    "run_status": (
                        str(current_run.status) if current_run is not None else "cancelled"
                    ),
                    "persisted": True,
                }
                yield f"data: {json.dumps(terminal, ensure_ascii=False)}\n\n"
                return
            failed = await orch.get_job(jid, with_details=False)
            if failed is not None:
                failed.status = JobStatus.FAILED_RETRYABLE.value
                failed.error_message = safe_error
            await session.commit()
            slot_closed = True
            error_event = {
                "type": "error",
                "message": safe_error,
                "failure_stage": event_state.failure_stage or "runtime.error",
                "usage": {
                    "input_tokens": run_usage.input_tokens,
                    "output_tokens": run_usage.output_tokens,
                },
            }
            yield f"data: {json.dumps(error_event, ensure_ascii=False)}\n\n"
        finally:
            if not slot_closed:
                await _finalize_orphaned_agent_run(
                    session,
                    agent_run_id=agent_run_id,
                    assistant_message_id=assistant_message_id,
                    conversation_id=conversation_id,
                    error_message="Agent 连接已中断，占用已自动释放",
                )

    async def event_stream():
        try:
            async for chunk in run_event_stream():
                yield chunk
        except Exception:  # noqa: BLE001
            # Headers are already committed when a StreamingResponse iterator
            # starts. Convert setup failures into a valid terminal SSE event
            # instead of making the proxy report a misleading 502.
            await session.rollback()
            log.exception("agent_stream_setup_failed", job_id=str(jid))
            error_event = {
                "type": "error",
                "message": "Agent 会话初始化失败，请重试。",
            }
            yield f"data: {json.dumps(error_event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/{job_id}/canvas-tasks", status_code=202)
async def create_canvas_tasks(
    job_id: str,
    body: CanvasTaskCreateRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    try:
        batch_id, tasks = await CanvasTaskService(session).enqueue_nodes(
            jid,
            body.node_ids,
            scope=body.scope,
            force=body.force,
            client_request_id=body.client_request_id,
            created_by_user_id=uuid.UUID(user.id),
            root_node_ids=body.root_node_ids,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    task_payloads = [canvas_task_out(task) for task in tasks]
    await _dispatch_canvas_outbox(session, limit=len(tasks))
    return {"batch_id": str(batch_id), "tasks": task_payloads}


@router.get("/{job_id}/canvas-tasks")
async def list_canvas_tasks(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, with_details=False)
    tasks = await CanvasTaskService(session).list(jid)
    return {"job_id": job_id, "tasks": [canvas_task_out(task) for task in tasks]}


@router.get("/{job_id}/canvas-tasks/{task_id}", response_model=CanvasTaskOut)
async def get_canvas_task(
    job_id: str,
    task_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, with_details=False)
    try:
        task = await CanvasTaskService(session).get(jid, uuid.UUID(task_id))
    except (LookupError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="canvas task not found") from exc
    return canvas_task_out(task)


@router.post("/{job_id}/canvas-tasks/{task_id}/cancel", response_model=CanvasTaskOut)
async def cancel_canvas_task_route(
    job_id: str,
    task_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    try:
        task = await CanvasTaskService(session).cancel(jid, uuid.UUID(task_id))
    except (LookupError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="canvas task not found") from exc
    task_payload = canvas_task_out(task)
    await _dispatch_canvas_outbox(session)
    return task_payload


@router.post("/{job_id}/canvas-tasks/{task_id}/retry", response_model=CanvasTaskOut)
async def retry_canvas_task_route(
    job_id: str,
    task_id: str,
    body: CanvasTaskRetryRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    try:
        task = await CanvasTaskService(session).retry(
            jid,
            uuid.UUID(task_id),
            client_request_id=body.client_request_id,
            created_by_user_id=uuid.UUID(user.id),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="canvas task not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    task_payload = canvas_task_out(task)
    await _dispatch_canvas_outbox(session)
    return task_payload


@router.post("/{job_id}/canvas-tasks/{task_id}/restore")
async def restore_canvas_task_result(
    job_id: str,
    task_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    """Restore a historical result without submitting a provider request."""

    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    try:
        patch = await CanvasTaskService(session).restore_result(jid, uuid.UUID(task_id))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="canvas task result not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "job_id": job_id, "task_id": task_id, "node_patch": patch}


@router.post("/{job_id}/canvas-tasks/{task_id}/rerun", response_model=CanvasTaskOut)
async def rerun_canvas_task_from_history(
    job_id: str,
    task_id: str,
    body: CanvasTaskRetryRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    """Create a new task from a historical task's immutable input snapshot."""

    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    try:
        task = await CanvasTaskService(session).rerun_from_history(
            jid,
            uuid.UUID(task_id),
            client_request_id=body.client_request_id,
            created_by_user_id=uuid.UUID(user.id),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="canvas task not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    task_payload = canvas_task_out(task)
    await _dispatch_canvas_outbox(session)
    return task_payload


@router.post(
    "/{job_id}/free-nodes/{node_id}/llm-chat",
    response_model=TextNodeLlmChatResponse,
)
async def chat_text_node_llm(
    job_id: str,
    node_id: str,
    body: TextNodeLlmChatRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> TextNodeLlmChatResponse:
    """Generate text-node copy through a standalone LLM chat.

    This is not an Agent turn: it does not bind Creative Skills, occupy the
    Agent run slot, or mutate the canvas graph. The client writes the returned
    text onto the node.
    """

    from boombuble.agents.attachment_context import load_attachment_context
    from boombuble.llm.factory import get_llm_client
    from boombuble.llm.service import chat_plain_text
    from boombuble.media.uri_resolver import consume_url

    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, write=True, with_details=False)
    await refresh_provider_overrides(session)
    meta = job.meta if isinstance(job.meta, dict) else {}
    if (meta.get("work_mode") or "pipeline") == "pipeline":
        raise HTTPException(status_code=400, detail="job is not canvas mode")

    graph = await CanvasService(session).get_graph(jid)
    target_node = next(
        (item for item in graph["nodes"] if item.get("id") == node_id),
        None,
    )
    if target_node is None:
        raise HTTPException(status_code=404, detail="文本节点不存在")
    if target_node.get("kind") != "text":
        raise HTTPException(status_code=400, detail="只有文本节点可以使用独立 LLM 对话")
    if target_node.get("locked"):
        raise HTTPException(status_code=409, detail="节点已锁定，请先解锁再生成")

    try:
        selected_provider, selected_model = validate_llm_selection(
            body.llm_provider,
            body.llm_model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not selected_provider or not selected_model:
        raise HTTPException(status_code=400, detail="请选择可用的 LLM 渠道和模型")

    attachment_uris = [
        *body.reference_images,
        *(attachment.uri for attachment in body.attachments),
    ]
    if attachment_uris:
        await ensure_uris_access(session, attachment_uris, user)

    document_files = [
        attachment.model_dump(mode="json")
        for attachment in body.attachments
        if not str(attachment.mime_type or "").startswith("image/")
    ]
    attachment_context = (
        await load_attachment_context(document_files) if document_files else []
    )
    request_base = str(request.base_url)
    image_uris = [
        *body.reference_images,
        *(
            attachment.uri
            for attachment in body.attachments
            if str(attachment.mime_type or "").startswith("image/")
        ),
    ]
    image_urls = [
        consume_url(uri, request_base=request_base)
        for uri in image_uris
        if uri
    ]
    current_text = (body.current_text or "").strip() or "（空）"
    attachment_block = ""
    if attachment_context:
        parts = [
            f"《{item['name']}》\n{item['content']}"
            for item in attachment_context
        ]
        attachment_block = "\n\n附件文本：\n" + "\n\n".join(parts)
    user_prompt = (
        f"当前文本：\n{current_text}\n\n"
        f"用户要求：\n{body.message.strip()}"
        f"{attachment_block}"
    )
    system_prompt = (
        "你正在为画布上的一个文本节点撰写内容。"
        "只输出可直接放入该节点的最终文本，不要解释过程，不要使用 markdown 标题包装，"
        "不要调用工具、不要修改画布。"
    )
    try:
        text, llm_meta = await chat_plain_text(
            system=system_prompt,
            user=user_prompt,
            client=get_llm_client(selected_provider),
            model=selected_model,
            image_urls=image_urls,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.warning("text_node_llm_chat_failed", node_id=node_id, error=str(exc)[:300])
        raise HTTPException(status_code=502, detail="模型没有返回可用文本") from exc
    if not text.strip():
        raise HTTPException(status_code=502, detail="模型没有返回可用文本")
    return TextNodeLlmChatResponse(
        node_id=node_id,
        text=text.strip(),
        provider=str(llm_meta.get("provider") or selected_provider),
        model=str(llm_meta.get("model") or selected_model),
    )


@router.post("/{job_id}/free-nodes/run", response_model=FreeNodeRunResponse)
async def run_free_node(
    job_id: str,
    body: FreeNodeRunRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> FreeNodeRunResponse:
    """Execute one free-canvas node (gen_image | gen_video), wiring parent media as inputs."""
    from uuid import UUID

    from boombuble.db.models import Artifact
    from boombuble.media.visual_style import has_explicit_style_lock

    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, write=True)
    await refresh_provider_overrides(session)
    meta = job.meta if isinstance(job.meta, dict) else {}
    # Free nodes run on any canvas job (agent / free); legacy pipeline jobs stay closed.
    if (meta.get("work_mode") or "pipeline") == "pipeline":
        raise HTTPException(status_code=400, detail="job is not canvas mode")

    canvas = CanvasService(session)
    graph = await canvas.get_graph(jid)
    graph_style_lock = graph.get("styleLock")
    target_node = next(
        (item for item in graph["nodes"] if item.get("id") == body.node_id),
        None,
    )
    if target_node and target_node.get("locked"):
        raise HTTPException(status_code=409, detail="节点已锁定，请先解锁再运行")
    # The dashboard may submit a newly-created node before its debounced graph
    # save reaches the server; the runner still validates the supplied kind
    # and style lock, so do not turn that harmless race into a false 404.
    node_style_lock = target_node.get("styleLock") if target_node else None
    requested_style_lock = str(body.style_lock or "").strip() or None
    effective_style_lock = (
        requested_style_lock
        if has_explicit_style_lock(requested_style_lock)
        else graph_style_lock
        if has_explicit_style_lock(graph_style_lock)
        else node_style_lock
        if has_explicit_style_lock(node_style_lock)
        else None
    )
    if effective_style_lock and not has_explicit_style_lock(graph_style_lock):
        graph = await canvas.set_style_lock(jid, str(effective_style_lock), graph=graph)

    parent_uris = list(body.parent_uris or [])
    for reference_uri in body.reference_uris or []:
        if reference_uri and reference_uri not in parent_uris:
            parent_uris.append(reference_uri)
    input_media_uris = [
        str(item.get("uri"))
        for item in body.input_media
        if isinstance(item, dict) and item.get("uri")
    ]
    await ensure_uris_access(session, [*parent_uris, *input_media_uris], user)
    # Resolve artifact ids → uris
    for aid in body.parent_artifact_ids or []:
        try:
            au = UUID(str(aid))
        except ValueError:
            continue
        art = await session.get(Artifact, au)
        if art and art.job_id == jid and art.uri:
            parent_uris.append(art.uri)

    capability = {
        "gen_image": "image",
        "gen_video": "video",
        "tts": "tts",
        "text": "local",
    }.get(body.kind)
    runtime_provider = (
        provider_runtime_snapshot().get(capability, {})
        if capability and capability != "local"
        else {}
    )
    effective_model = (
        body.image_model or (target_node or {}).get("model") or meta.get("image_model")
        if body.kind == "gen_image"
        else body.video_model or (target_node or {}).get("model") or meta.get("video_model")
        if body.kind == "gen_video"
        else body.voice or (target_node or {}).get("voice")
        if body.kind == "tts"
        else None
    ) or runtime_provider.get("model")
    effective_provider = (
        body.model_provider or (target_node or {}).get("modelProvider")
        if body.kind in ("gen_image", "gen_video")
        else body.provider or (target_node or {}).get("provider")
    ) or runtime_provider.get("provider")
    effective_duration = body.duration_sec or int(
        (target_node or {}).get("durationSec") or job.duration_sec
    )
    request = resolve_execution_request(
        NodeExecutionRequest(
            job_id=str(jid),
            version=int(job.current_version or 1),
            node_id=body.node_id,
            kind=body.kind,
            prompt=body.prompt,
            content=body.content,
            parent_uris=list(dict.fromkeys(parent_uris)),
            input_media=body.input_media,
            operation_config=body.operation_config,
            product_brief=dict(job.product_brief or {}),
            model=effective_model,
            provider=effective_provider,
            voice=body.voice,
            duration_sec=effective_duration,
            aspect_ratio=body.aspect_ratio,
            image_size=body.image_size,
            video_resolution=body.video_resolution,
            video_mode=body.video_mode,
            style_lock=effective_style_lock,
            camera_control=body.camera_control,
            variant_count=body.variant_count or int((target_node or {}).get("variantCount") or 1),
        )
    )
    fingerprint = build_run_snapshot(request, force=body.force)["input_fingerprint"]
    client_request_id = (
        f"legacy:{body.node_id}:{fingerprint}" if not body.force else f"legacy:{uuid.uuid4()}"
    )
    task = await CanvasTaskService(session).enqueue_explicit(
        jid,
        request,
        force=body.force,
        client_request_id=client_request_id,
        created_by_user_id=uuid.UUID(user.id),
        source="agent" if body.agent_message else "manual",
    )
    task_id = task.id
    await _dispatch_canvas_outbox(session)
    deadline = asyncio.get_running_loop().time() + LEGACY_RUN_WAIT_SECONDS
    while asyncio.get_running_loop().time() < deadline:
        session.expire_all()
        current = await CanvasTaskService(session).get(jid, task_id)
        if current.status in {
            TaskStatus.SUCCESS.value,
            TaskStatus.CACHED.value,
            TaskStatus.SKIPPED.value,
            TaskStatus.FAILED.value,
            TaskStatus.CANCELLED.value,
        }:
            output = dict(current.output_json or {})
            artifact_ids = list(output.pop("artifact_ids", []) or [])
            output.pop("node_patch", None)
            return FreeNodeRunResponse(
                job_id=str(jid),
                node_id=body.node_id,
                kind=body.kind,
                ok=current.status
                in {
                    TaskStatus.SUCCESS.value,
                    TaskStatus.CACHED.value,
                    TaskStatus.SKIPPED.value,
                },
                message=str(output.get("message") or current.error_message or current.status),
                output=output,
                artifact_ids=artifact_ids,
            )
        await asyncio.sleep(0.5)
    pending = FreeNodeRunResponse(
        job_id=str(jid),
        node_id=body.node_id,
        kind=body.kind,
        ok=True,
        message="任务已进入后台队列",
        output={"task_id": str(task_id), "status": "pending"},
        artifact_ids=[],
    )
    return JSONResponse(status_code=202, content=pending.model_dump(mode="json"))


@router.post("/{job_id}/free-nodes/estimate")
async def estimate_free_nodes(
    job_id: str,
    body: dict[str, Any],
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    """Estimate an exact serial node scope from admin-configured rates."""
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, with_details=False)
    graph = await CanvasService(session).get_graph(jid)
    requested = {str(item) for item in body.get("node_ids") or []}
    supplied_nodes = body.get("nodes") if isinstance(body.get("nodes"), list) else None
    source_nodes = supplied_nodes if supplied_nodes is not None else graph["nodes"]
    nodes = [
        node
        for node in source_nodes
        if isinstance(node, dict)
        if not requested or str(node.get("id")) in requested
        if str(node.get("kind") or "") not in {"image_asset", "video_asset"}
    ]
    rows = list((await session.scalars(select(ProviderConfig))).all())
    configs = {
        (row.provider, row.capability): dict(row.config_json or {}) for row in rows if row.enabled
    }
    return estimate_nodes(nodes, configs)


@router.put("/{job_id}/free-graph")
async def save_free_graph(
    job_id: str,
    body: dict,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict:
    """Persist a revisioned free-canvas graph with optimistic concurrency."""
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    graph = body.get("graph") if isinstance(body.get("graph"), dict) else body
    raw_revision = body.get("base_revision", body.get("baseRevision"))
    base_revision = _canvas_base_revision(raw_revision) if raw_revision is not None else None
    canvas = CanvasService(session)
    try:
        saved = await canvas.replace_graph(
            jid,
            list(graph.get("nodes") or []),
            list(graph.get("edges") or []),
            graph.get("styleLock") or graph.get("style_lock"),
            base_revision=base_revision,
            reason="autosave",
            created_by_user_id=uuid.UUID(user.id),
        )
    except CanvasGraphValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": exc.code, "message": str(exc), "edge_ids": exc.edges},
        ) from exc
    except CanvasBaseRevisionRequired as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "canvas_base_revision_required"},
        ) from exc
    except CanvasRevisionConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "canvas_revision_conflict",
                "expected": exc.expected,
                "current": exc.actual,
            },
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "job_id": str(jid), "revision": saved["revision"]}


@router.get("/{job_id}/free-graph/versions")
async def list_free_graph_versions(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    """List the newest bounded revisions for this job's project."""
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, with_details=False)
    versions = await CanvasService(session).list_versions(jid)
    return {"job_id": job_id, "versions": versions}


@router.get("/{job_id}/free-graph/versions/{version}")
async def get_free_graph_version(
    job_id: str,
    version: int,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    """Read one immutable historical graph without changing the head."""

    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, with_details=False)
    try:
        graph = await CanvasService(session).get_version(jid, version)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"job_id": job_id, **graph}


@router.post("/{job_id}/free-graph/versions/{version}/restore")
async def restore_free_graph_version(
    job_id: str,
    version: int,
    body: dict[str, Any],
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    """Restore a historical revision by copying it into a new head revision."""
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    raw_revision = body.get("base_revision", body.get("baseRevision"))
    if raw_revision is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "canvas_base_revision_required"},
        )
    base_revision = _canvas_base_revision(raw_revision)
    try:
        graph = await CanvasService(session).restore_version(
            jid,
            version,
            base_revision=base_revision,
            created_by_user_id=uuid.UUID(user.id),
        )
    except CanvasRevisionConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "canvas_revision_conflict",
                "expected": exc.expected,
                "current": exc.actual,
            },
        ) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "job_id": job_id, **graph}


@router.get("/{job_id}/free-graph", response_model=FreeGraphResponse)
async def get_free_graph(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> FreeGraphResponse:
    """Read the current canvas (nodes + edges)."""
    job = await get_authorized_job(
        session, _parse_job_id(job_id), user, with_details=False
    )
    access_role = await get_project_access_role(session, job.project, user)
    canvas = CanvasService(session)
    try:
        return FreeGraphResponse(
            **await canvas.get_graph(_parse_job_id(job_id)),
            access_role=access_role,
            can_write=access_role in {"owner", "admin", "editor", "operator"},
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/{job_id}/free-graph/nodes",
    response_model=FreeGraphMutationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_free_graph_node(
    job_id: str,
    body: FreeGraphNodeIn,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> FreeGraphMutationResponse:
    """Add a model/skill node to the canvas."""
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    canvas = CanvasService(session)
    try:
        graph = await canvas.upsert_node(jid, body.model_dump(exclude_none=True))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FreeGraphMutationResponse(job_id=job_id, **graph)


@router.put(
    "/{job_id}/free-graph/nodes/{node_id}",
    response_model=FreeGraphMutationResponse,
)
async def update_free_graph_node(
    job_id: str,
    node_id: str,
    body: FreeGraphNodeIn,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> FreeGraphMutationResponse:
    """Update an existing canvas node (kind/prompt/model/wiring inputs)."""
    payload = body.model_dump(exclude_none=True)
    payload["id"] = node_id
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    canvas = CanvasService(session)
    try:
        graph = await canvas.upsert_node(jid, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FreeGraphMutationResponse(job_id=job_id, **graph)


@router.delete(
    "/{job_id}/free-graph/nodes/{node_id}",
    response_model=FreeGraphMutationResponse,
)
async def delete_free_graph_node(
    job_id: str,
    node_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> FreeGraphMutationResponse:
    """Delete a canvas node and its incident edges."""
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    canvas = CanvasService(session)
    try:
        graph = await canvas.delete_node(jid, node_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FreeGraphMutationResponse(job_id=job_id, **graph)


@router.post(
    "/{job_id}/free-graph/edges",
    response_model=FreeGraphMutationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_free_graph_edge(
    job_id: str,
    body: FreeGraphEdgeIn,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> FreeGraphMutationResponse:
    """Connect two canvas nodes (from upstream → to downstream)."""
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    canvas = CanvasService(session)
    try:
        graph = await canvas.add_edge(
            jid,
            body.from_,
            body.to,
            body.id,
            body.from_port,
            body.to_port,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CanvasGraphValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": exc.code, "message": str(exc), "edge_ids": exc.edges},
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FreeGraphMutationResponse(job_id=job_id, **graph)


@router.delete(
    "/{job_id}/free-graph/edges/{edge_id}",
    response_model=FreeGraphMutationResponse,
)
async def delete_free_graph_edge(
    job_id: str,
    edge_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> FreeGraphMutationResponse:
    """Delete a canvas edge by id."""
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    canvas = CanvasService(session)
    try:
        graph = await canvas.delete_edge(jid, edge_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FreeGraphMutationResponse(job_id=job_id, **graph)


@router.patch("/{job_id}", response_model=JobStatusResponse)
async def rename_video_job(
    job_id: str,
    body: RenameJobRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> JobStatusResponse:
    """Rename the durable project, not the execution snapshot."""
    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, write=True, with_details=False)
    if job.project is None:
        raise HTTPException(status_code=500, detail="job project is missing")
    job.project.name = body.name.strip()
    job.project.updated_at = datetime.now(UTC)
    await session.commit()
    orch = OrchestratorService(session)
    refreshed = await orch.get_job(jid)
    assert refreshed is not None
    return _job_status_response(refreshed)


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_video_job(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> None:
    """Delete a project and hide its assets without deleting stored files."""
    jid = _parse_job_id(job_id)
    job = await get_authorized_job(session, jid, user, write=True, with_details=False)
    await session.execute(
        update(Asset)
        .where(Asset.project_id == job.project_id)
        .values(
            project_id=None,
            artifact_id=None,
            deleted_at=datetime.now(UTC),
        )
    )
    await audit(
        session,
        action="project.delete",
        user=user,
        resource_type="project",
        resource_id=job.project_id,
        detail={"job_id": str(jid)},
    )
    project = job.project
    await session.delete(project)
    await session.commit()


@router.get("/{job_id}", response_model=JobStatusResponse)
async def get_video_job(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> JobStatusResponse:
    job = await get_authorized_job(session, _parse_job_id(job_id), user)
    return _job_status_response(job)


@router.get("/{job_id}/artifacts", response_model=JobArtifactsResponse)
async def get_job_artifacts(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> JobArtifactsResponse:
    orch = OrchestratorService(session)
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user)
    artifacts = await orch.list_artifacts(jid)
    return JobArtifactsResponse(
        job_id=str(jid),
        artifacts=[
            ArtifactOut(
                id=str(a.id),
                artifact_type=ArtifactType(a.artifact_type),
                uri=a.uri,
                version=a.version,
                variant_index=a.variant_index,
                metadata=a.meta or {},
            )
            for a in artifacts
        ],
    )


@router.post("/{job_id}/rerun", response_model=JobStatusResponse)
async def rerun_video_job(
    job_id: str,
    body: RerunJobRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> JobStatusResponse:
    orch = OrchestratorService(session)
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True)

    from_status = body.from_status or JobStatus.SCRIPTING
    job = await orch.prepare_rerun(
        jid,
        script=body.script,
        from_status=from_status,
        note=body.note,
        image_prompt=body.image_prompt,
        image_prompts=body.image_prompts,
        video_prompt=body.video_prompt,
        video_prompts=body.video_prompts,
    )
    version = job.current_version
    restart_first = _first_task_for_status(from_status)
    to_run = parallel_siblings(restart_first)
    await _enqueue_pipeline(session, jid, [t.value for t in to_run], version)
    # Reload with tasks for response (fresh after commit)
    job = await orch.get_job(jid)
    assert job is not None
    return _job_status_response(job)


def _first_task_for_status(status: JobStatus) -> TaskName:
    mapping: dict[JobStatus, TaskName] = {
        JobStatus.VALIDATING: TaskName.VALIDATE_PRODUCT,
        JobStatus.SCRIPTING: TaskName.GENERATE_SCRIPT,
        JobStatus.STORYBOARDING: TaskName.GENERATE_STORYBOARD,
        JobStatus.ASSET_PROCESSING: TaskName.PROCESS_ASSETS,
        JobStatus.VOICE_SYNTHESIS: TaskName.SYNTHESIZE_VOICE,
        JobStatus.VIDEO_RENDERING: TaskName.COMPOSE_VIDEO,
        JobStatus.QA_CHECKING: TaskName.QA_CHECK,
        JobStatus.EXPERIMENTING: TaskName.GENERATE_VARIANTS,
    }
    return mapping.get(status, TaskName.GENERATE_SCRIPT)
