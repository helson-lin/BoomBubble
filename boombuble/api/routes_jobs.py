"""Video job REST endpoints."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from boombuble.api.auth import UserOut, current_user
from boombuble.api.authorization import audit, ensure_uris_access, get_authorized_job
from boombuble.api.deps import session_dep
from boombuble.assets import register_artifact_asset
from boombuble.config import get_settings
from boombuble.db.models import (
    AgentEvent,
    AgentRun,
    Asset,
    Conversation,
    Message,
    ProjectMember,
    ProviderConfig,
    VideoJob,
)
from boombuble.logging_setup import get_logger
from boombuble.orchestrator.canvas import CanvasRevisionConflict, CanvasService
from boombuble.orchestrator.canvas_estimates import estimate_nodes
from boombuble.orchestrator.canvas_ports import CanvasGraphValidationError, validate_graph
from boombuble.orchestrator.canvas_runtime import (
    append_run_history,
    build_run_snapshot,
    execution_payload,
    node_input_fingerprint,
)
from boombuble.orchestrator.dag import parallel_siblings
from boombuble.orchestrator.service import OrchestratorService
from boombuble.outbox import dispatch_pending_events, record_task_dispatches
from boombuble.provider_config import (
    effective_config,
    get_provider_override,
    provider_runtime_snapshot,
    refresh_provider_overrides,
)
from boombuble.schemas.api import (
    AgentMessageRequest,
    ArtifactOut,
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
)
from boombuble.schemas.enums import ArtifactType, JobStatus, TaskName, TaskStatus

log = get_logger(__name__)
router = APIRouter(prefix="/api/v1/video-jobs", tags=["video-jobs"])


def _project_cover(job) -> tuple[str | None, str | None, int]:
    """Return (cover_uri, cover_url, image_count) for dashboard cards.

    Prefers what the project *produced* (cover/poster artifact first, then the
    newest generated image) so the card reflects its own output; the first
    product input image is only a fallback when nothing was generated.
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
    # Fall back to the first product input image.
    if not cover_uri:
        for img in images:
            if isinstance(img, str) and img.strip():
                cover_uri = img.strip()
                break
    cover_url: str | None = None
    if cover_uri:
        if cover_uri.startswith("http://") or cover_uri.startswith("https://"):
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
    cover_uri, cover_url, image_count = _project_cover(job)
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
            & (ProjectMember.status == "active"),
        )
        .where(
            or_(
                user.role == "admin",
                Project.owner_user_id == owner_id,
                ProjectMember.user_id.is_not(None),
            )
        )
        .options(selectinload(Project.jobs).selectinload(VideoJob.artifacts))
        .order_by(Project.updated_at.desc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 200)))
    )
    result = await session.execute(stmt)
    projects = list(result.scalars().unique().all())
    count_stmt = select(func.count(func.distinct(Project.id))).select_from(Project)
    if user.role != "admin":
        count_stmt = (
            count_stmt.outerjoin(
                ProjectMember,
                (ProjectMember.project_id == Project.id)
                & (ProjectMember.user_id == owner_id)
                & (ProjectMember.status == "active"),
            )
            .where(
                or_(
                    Project.owner_user_id == owner_id,
                    ProjectMember.user_id.is_not(None),
                )
            )
        )
    total = await session.scalar(count_stmt)
    summaries = []
    for project in projects:
        latest_job = max(project.jobs, key=lambda item: item.updated_at) if project.jobs else None
        if latest_job is not None:
            summaries.append(_project_summary(project, latest_job))
    return ProjectListResponse(
        projects=summaries,
        total=int(total or 0),
    )


@router.post("", response_model=CreateVideoJobResponse, status_code=status.HTTP_201_CREATED)
async def create_video_job(
    body: CreateVideoJobRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> CreateVideoJobResponse:
    await refresh_provider_overrides(session)
    if body.product is not None:
        product_uris = [
            *body.product.assets.images,
            *body.product.assets.videos,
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
    if work_mode == "free" or body.agent_action or body.agent_runtime == "react":
        # Free canvas and direct Agent capability calls do not start Planner.
        return CreateVideoJobResponse(
            project_id=str(job.project_id), job_id=str(job_id), status=JobStatus.READY
        )
    starters = await orch.enqueue_start(job_id)
    await _enqueue_pipeline(session, job_id, [t.value for t in starters], version)
    return CreateVideoJobResponse(
        project_id=str(job.project_id),
        job_id=str(job_id),
        status=JobStatus.PLANNING if work_mode == "agent" else JobStatus.VALIDATING,
    )


@router.post("/{job_id}/agent-messages", response_model=JobStatusResponse)
async def send_agent_message(
    job_id: str,
    body: AgentMessageRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> JobStatusResponse:
    """Continue a general Agent conversation and ask the Planner for a new turn."""

    orch = OrchestratorService(session)
    jid = _parse_job_id(job_id)
    existing = await get_authorized_job(session, jid, user, write=True, with_details=False)
    if (existing.meta or {}).get("work_mode") != "agent":
        raise HTTPException(status_code=400, detail="job is not an agent project")
    try:
        job, version = await orch.append_agent_message(jid, body.message)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    starters = await orch.enqueue_start(jid)
    await _enqueue_pipeline(session, jid, [task.value for task in starters], version)
    refreshed = await orch.get_job(jid)
    assert refreshed is not None
    return _job_status_response(refreshed)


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
    if meta.get("work_mode") != "agent":
        raise HTTPException(status_code=400, detail="job is not an agent project")

    async def event_stream():
        nonlocal job, meta
        message = body.message.strip()
        trace_id = str(job.trace_id or "")
        project_id = job.project_id
        product_brief = dict(job.product_brief or {})
        # Hand real URLs (CDN / API proxy) to the LLM instead of storage keys.
        assets = dict(product_brief.get("assets") or {})
        image_uris = assets.get("images") or []
        if image_uris:
            from boombuble.media.uri_resolver import consume_url

            assets["images"] = [
                consume_url(str(u), request_base=str(request.base_url))
                for u in image_uris
            ]
            product_brief["assets"] = assets
        trace: list[dict] = []
        final_message = ""
        question_options: list[str] = []
        final_status = ""
        start_state: dict[str, Any] = {}

        def begin_turn(current: dict[str, Any]) -> dict[str, Any]:
            history = list(current.get("agent_messages") or [])
            appended = not history or history[-1].get("content") != message
            if appended:
                history.append({"role": "user", "content": message})
            previous_question_options = [
                str(item)
                for item in (current.get("agent_question_options") or [])
                if str(item).strip()
            ]
            start_state["history"] = history[-20:]
            start_state["increment_version"] = appended
            return {
                **current,
                "agent_runtime": "react",
                "agent_messages": history[-20:],
                "agent_response": "",
                "agent_questions": [],
                "agent_question_options": previous_question_options,
                "agent_limit_reached": False,
                "agent_continuation": bool(current.get("agent_limit_reached")),
                "workflow_plan": None,
            }

        next_meta, version = await CanvasService(session).merge_job_meta(
            jid,
            begin_turn,
            status=JobStatus.PLANNING.value,
            increment_version=lambda: bool(start_state.get("increment_version")),
        )
        history = list(start_state.get("history") or [])
        meta = next_meta
        conversation = await session.scalar(
            select(Conversation).where(Conversation.project_id == project_id).limit(1)
        )
        if conversation is None:
            conversation = Conversation(project_id=project_id)
            session.add(conversation)
            await session.flush()
        next_sequence = int(
            await session.scalar(
                select(func.coalesce(func.max(Message.sequence), -1)).where(
                    Message.conversation_id == conversation.id
                )
            )
            or -1
        ) + 1
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=message,
            sequence=next_sequence,
            status="completed",
            completed_at=datetime.now(UTC),
        )
        session.add(user_message)
        await session.flush()
        llm_snapshot = provider_runtime_snapshot()["llm"]
        agent_run = AgentRun(
            project_id=project_id,
            conversation_id=conversation.id,
            message_id=user_message.id,
            status="running",
            provider=str(meta.get("llm_provider") or llm_snapshot["provider"]),
            model=(
                str(meta.get("llm_model") or "").strip()
                or str(llm_snapshot.get("model") or "")
                or None
            ),
            config_version=int(llm_snapshot.get("config_version") or 0),
        )
        session.add(agent_run)
        await session.flush()
        conversation_id = conversation.id
        agent_run_id = agent_run.id
        await session.commit()

        runtime = ReactAgentRuntime(
            job_id=jid,
            version=version,
            trace_id=trace_id,
            product_brief=product_brief,
            conversation=history[-20:],
            # job.meta is expired after commit — use the snapshot we built
            job_meta=dict(next_meta),
            session=session,
            max_steps=get_settings().react_max_steps,
        )
        try:
            async for raw_event in runtime.run():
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
                if event.get("type") in {"trace", "tool.call", "tool.result"}:
                    trace.append(event)
                    session.add(
                        AgentEvent(
                            agent_run_id=agent_run_id,
                            event_type=str(event.get("type")),
                            tool_name=(
                                str(event.get("tool") or event.get("tool_name") or "") or None
                            ),
                            input_json=event.get("input") or event.get("args") or {},
                            output_json=event.get("output") or event.get("result") or {},
                            sequence=len(trace) - 1,
                        )
                    )
                if event.get("type") == "message.done":
                    final_message = str(event.get("message") or "")
                elif event.get("type") == "question":
                    # A limit turn emits its explanatory message before the
                    # continuation question. Keep that response as the
                    # persisted assistant message instead of replacing it
                    # with the shorter question text.
                    if not final_message:
                        final_message = str(event.get("message") or "")
                    question_options = [str(item) for item in event.get("options") or []]
                elif event.get("type") == "done":
                    final_status = str(event.get("status") or "")
                yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
                await asyncio.sleep(0)

            history.append({"role": "assistant", "content": final_message})
            assistant_sequence = next_sequence + 1
            session.add(
                Message(
                    conversation_id=conversation_id,
                    role="assistant",
                    content=final_message,
                    sequence=assistant_sequence,
                    status="completed",
                    completed_at=datetime.now(UTC),
                )
            )
            await session.execute(
                update(AgentRun)
                .where(AgentRun.id == agent_run_id)
                .values(status="success", finished_at=datetime.now(UTC))
            )

            def finish_turn(current: dict[str, Any]) -> dict[str, Any]:
                return {
                    **current,
                    "agent_runtime": "react",
                    "agent_interaction": (
                        "continue"
                        if final_status == "limit"
                        else "clarify"
                        if question_options
                        else "respond"
                    ),
                    "agent_response": final_message,
                    "agent_questions": [final_message] if question_options else [],
                    "agent_question_options": question_options,
                    "agent_messages": history[-20:],
                    "agent_trace": trace[-40:],
                    "agent_limit_reached": final_status == "limit",
                    "agent_continuation": False,
                }

            await CanvasService(session).merge_job_meta(
                jid,
                finish_turn,
                status=JobStatus.READY.value,
            )
        except Exception as exc:  # noqa: BLE001
            await session.rollback()
            failed = await orch.get_job(jid, with_details=False)
            if failed is not None:
                failed.status = JobStatus.FAILED_RETRYABLE.value
                failed.error_message = str(exc)
                await session.commit()
            await session.execute(
                update(AgentRun)
                .where(AgentRun.id == agent_run_id)
                .values(
                    status="failed",
                    error_message=str(exc),
                    finished_at=datetime.now(UTC),
                )
            )
            await session.commit()
            error_event = {"type": "error", "message": str(exc)}
            yield f"data: {json.dumps(error_event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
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

    from boombuble.agents.free_node import (
        run_gen_image,
        run_gen_tts,
        run_gen_video,
        run_text,
    )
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
    try:
        validate_graph(graph["nodes"], graph["edges"])
    except CanvasGraphValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "canvas_graph_invalid",
                "message": "画布连线无效，请修复后再运行",
                "errors": exc.errors,
            },
        ) from exc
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
    await ensure_uris_access(session, parent_uris, user)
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
        "text": "llm",
    }[body.kind]
    runtime_provider = provider_runtime_snapshot()[capability]
    effective_provider = (
        body.model_provider or (target_node or {}).get("modelProvider")
        if body.kind in ("gen_image", "gen_video")
        else body.provider or (target_node or {}).get("provider")
    ) or runtime_provider.get("provider")
    selected_provider_config = effective_config(str(effective_provider), capability)
    effective_model = (
        body.image_model or (target_node or {}).get("model") or meta.get("image_model")
        if body.kind == "gen_image"
        else body.video_model or (target_node or {}).get("model") or meta.get("video_model")
        if body.kind == "gen_video"
        else body.voice or (target_node or {}).get("voice")
        if body.kind == "tts"
        else None
    ) or selected_provider_config.get("default_model") or runtime_provider.get("model")
    effective_duration = body.duration_sec or int(
        (target_node or {}).get("durationSec") or job.duration_sec
    )
    config_version = int(
        (get_provider_override(str(effective_provider or ""), capability) or {}).get("version")
        or runtime_provider.get("config_version")
        or 0
    )
    execution_input = execution_payload(
        kind=body.kind,
        prompt=body.prompt,
        content=body.content,
        model_provider=effective_provider,
        model=effective_model,
        variant_count=body.variant_count
        or int((target_node or {}).get("variantCount") or 1),
        parent_uris=parent_uris,
        parent_artifact_ids=body.parent_artifact_ids,
        reference_uris=body.reference_uris,
        style_lock=effective_style_lock,
        settings={
            "durationSec": effective_duration if body.kind == "gen_video" else None,
            "aspectRatio": body.aspect_ratio,
            "imageSize": body.image_size,
            "videoResolution": body.video_resolution,
            "videoMode": body.video_mode,
            "cameraControl": body.camera_control,
            "providerConfigVersion": config_version,
        },
    )
    fingerprint = node_input_fingerprint(execution_input)
    run_snapshot = build_run_snapshot(
        fingerprint=fingerprint,
        payload=execution_input,
        provider=effective_provider,
        model=effective_model,
        config_version=config_version,
    )

    brief = job.product_brief if isinstance(job.product_brief, dict) else {}
    version = int(job.current_version or 1)
    try:
        target_node = next(
            (
                item
                for item in (await CanvasService(session).get_graph(jid)).get("nodes") or []
                if item.get("id") == body.node_id
            ),
            None,
        )
        has_output = bool(
            target_node
            and (
                target_node.get("outputUri")
                or target_node.get("remoteUrl")
                or target_node.get("artifactIds")
                or (
                    body.kind == "text"
                    and (target_node.get("content") or target_node.get("prompt"))
                )
            )
        )
        if (
            target_node
            and target_node.get("status") == "success"
            and has_output
            and target_node.get("inputFingerprint") == fingerprint
            and not body.force
        ):
            source_run = next(
                (
                    item
                    for item in target_node.get("runHistory") or []
                    if isinstance(item, dict)
                    and item.get("inputFingerprint") == fingerprint
                ),
                None,
            )
            source_run_id = str((source_run or {}).get("id") or "") or None
            await CanvasService(session).upsert_node(
                jid,
                {
                    "id": body.node_id,
                    "cacheHit": True,
                    "cacheSourceRunId": source_run_id,
                    "message": "输入未变化，已复用上次结果",
                },
            )
            return FreeNodeRunResponse(
                job_id=str(jid),
                node_id=body.node_id,
                kind=body.kind,
                ok=True,
                message="输入未变化，已复用上次结果",
                output={
                    "skipped": True,
                    "cache_hit": True,
                    "cache_source_run_id": source_run_id,
                    "snapshot": run_snapshot,
                    "node": target_node,
                },
                artifact_ids=list(target_node.get("artifactIds") or []),
            )
        if body.kind == "text":
            out = await run_text(
                job_id=str(jid),
                version=version,
                node_id=body.node_id,
                prompt=body.content if body.content is not None else body.prompt,
            )
        elif body.kind == "gen_image":
            out = await run_gen_image(
                job_id=str(jid),
                version=version,
                node_id=body.node_id,
                prompt=body.prompt,
                parent_uris=parent_uris,
                product_brief=brief,
                image_model=effective_model,
                image_provider=effective_provider,
                aspect_ratio=body.aspect_ratio,
                image_size=body.image_size,
                style_lock=effective_style_lock,
                camera_control=body.camera_control,
                variant_count=body.variant_count
                or int((target_node or {}).get("variantCount") or 1),
            )
        elif body.kind == "gen_video":
            out = await run_gen_video(
                job_id=str(jid),
                version=version,
                node_id=body.node_id,
                prompt=body.prompt,
                parent_uris=parent_uris,
                product_brief=brief,
                video_model=effective_model,
                video_provider=effective_provider,
                duration_sec=effective_duration,
                aspect_ratio=body.aspect_ratio,
                resolution=body.video_resolution,
                mode=body.video_mode,
                style_lock=effective_style_lock,
                camera_control=body.camera_control,
                variant_count=body.variant_count
                or int((target_node or {}).get("variantCount") or 1),
            )
        elif body.kind == "tts":
            out = await run_gen_tts(
                job_id=str(jid),
                version=version,
                node_id=body.node_id,
                prompt=body.prompt,
                provider=effective_provider,
                voice=effective_model,
            )
        else:
            raise HTTPException(
                status_code=400, detail=f"unsupported free node kind: {body.kind}"
            )
    except Exception as exc:  # noqa: BLE001
        log.exception("free_node_run_failed", job_id=job_id, node=body.node_id)
        await session.rollback()
        try:
            latest = await CanvasService(session).get_graph(jid)
            failed_node = next(
                (item for item in latest["nodes"] if item.get("id") == body.node_id),
                target_node or {},
            )
            history = append_run_history(
                failed_node.get("runHistory"),
                status="failed",
                input_fingerprint=fingerprint,
                provider=effective_provider,
                model=effective_model,
                config_version=config_version,
                message=str(exc),
                snapshot=run_snapshot,
            )
            await CanvasService(session).upsert_node(
                jid,
                {
                    "id": body.node_id,
                    "status": "failed",
                    "message": " ".join(str(exc).split())[:500],
                    "cacheHit": False,
                    "inputFingerprint": fingerprint,
                    "runHistory": history,
                },
            )
        except Exception:  # noqa: BLE001
            log.exception("free_node_failure_history_failed", job_id=job_id, node=body.node_id)
        raise HTTPException(status_code=502, detail=f"free node failed: {exc}") from exc

    # Persist artifacts
    artifact_ids: list[str] = []
    for art in out.get("artifacts") or []:
        row = Artifact(
            job_id=jid,
            artifact_type=art.get("artifact_type") or "cover",
            uri=art.get("uri") or "",
            version=version,
            variant_index=int(art.get("variant_index") or 0),
            meta=art.get("metadata") or {},
        )
        session.add(row)
        await session.flush()
        await register_artifact_asset(session, row, job)
        artifact_ids.append(str(row.id))

    # Store the node output and, for direct Agent actions, the conversation turn.
    output_variants = (
        out.get("variants") or out.get("images") or out.get("clips") or []
    )
    selected_variant_id = str(
        out.get("selected_variant_id")
        or (
            output_variants[0].get("id")
            if output_variants and isinstance(output_variants[0], dict)
            else ""
        )
        or ""
    )
    graph = await CanvasService(session).get_graph(jid)
    graph_node = next((n for n in graph["nodes"] if n.get("id") == body.node_id), None)
    if graph_node is not None:
        selected_variant = next(
            (
                v
                for v in output_variants
                if isinstance(v, dict)
                and str(v.get("id") or "") == selected_variant_id
            ),
            output_variants[0] if output_variants else {},
        )
        selected_output_uri = str(
            selected_variant.get("local_uri")
            or out.get("primary_video_uri")
            or ""
        )
        if body.kind == "tts" and isinstance(out.get("audio"), dict):
            selected_output_uri = str(out["audio"].get("local_uri") or "")
        selected_remote_url = str(selected_variant.get("remote_url") or "") or None
        preview_kind = (
            "video"
            if body.kind == "gen_video"
            else "image"
            if body.kind == "gen_image"
            else "audio"
            if body.kind == "tts"
            else None
        )
        persisted_variants = [
            {
                "id": str(v.get("id") or ""),
                "status": "success",
                "outputUri": v.get("local_uri"),
                "remoteUrl": v.get("remote_url"),
                "artifactId": artifact_ids[index] if index < len(artifact_ids) else None,
                "previewKind": (
                    "video"
                    if body.kind == "gen_video"
                    else "image"
                    if body.kind == "gen_image"
                    else "audio"
                    if body.kind == "tts"
                    else None
                ),
            }
            for index, v in enumerate(output_variants)
            if isinstance(v, dict) and v.get("id")
        ]
        history = append_run_history(
            graph_node.get("runHistory"),
            status="success",
            input_fingerprint=fingerprint,
            provider=effective_provider,
            model=effective_model,
            config_version=config_version,
            message=str(out.get("message") or ""),
            variants=persisted_variants,
            selected_variant_id=selected_variant_id or None,
            artifact_ids=artifact_ids,
            output_uri=selected_output_uri or None,
            remote_url=selected_remote_url,
            preview_kind=preview_kind,
            content=str(out.get("text") or "") or None,
            snapshot=run_snapshot,
        )
        node_patch: dict[str, Any] = {
            "id": body.node_id,
            "kind": body.kind,
            "status": "success",
            "message": str(out.get("message") or ""),
            "variantCount": body.variant_count
            or int((target_node or {}).get("variantCount") or 1),
            "variants": persisted_variants,
            "selectedVariantId": selected_variant_id or None,
            "artifactIds": artifact_ids,
            "outputUri": selected_output_uri or None,
            "remoteUrl": selected_remote_url,
            "previewKind": preview_kind,
            "inputFingerprint": fingerprint,
            "cacheHit": False,
            "cacheSourceRunId": None,
            "runHistory": history,
        }
        if body.kind == "text":
            node_patch["content"] = str(
                out.get("text") or body.content or body.prompt or ""
            )
        if selected_output_uri:
            # Provider URLs are short-lived signed links. Persist the durable
            # storage URI for previews and keep the remote URL separately.
            node_patch["previewUrl"] = selected_output_uri
        graph = await CanvasService(session).upsert_node(jid, node_patch)

    run_summary = {
        "kind": body.kind,
        "ok": True,
        "message": out.get("message"),
        "output": {k: v for k, v in out.items() if k != "artifacts"},
        "artifact_ids": artifact_ids,
    }
    agent_meta: dict[str, Any] = {}
    if body.agent_message:
        agent_meta = {
            "agent_action": body.kind,
            "agent_interaction": "direct",
            "agent_intent": "image_generation" if body.kind == "gen_image" else body.kind,
            "agent_goal": body.prompt,
            "agent_response": out.get("message") or "图片已生成",
            "agent_questions": [],
            "agent_question_options": [],
            "workflow_plan": None,
        }
    await CanvasService(session).record_run_summary(
        jid,
        node_id=body.node_id,
        summary=run_summary,
        agent_message=body.agent_message,
        assistant_message=str(out.get("message") or "图片已生成"),
        meta_patch=agent_meta,
        status=JobStatus.READY.value,
    )

    return FreeNodeRunResponse(
        job_id=str(jid),
        node_id=body.node_id,
        kind=body.kind,
        ok=True,
        message=str(out.get("message") or "ok"),
        output={k: v for k, v in out.items() if k != "artifacts"},
        artifact_ids=artifact_ids,
    )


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
    ]
    rows = list((await session.scalars(select(ProviderConfig))).all())
    configs = {
        (row.provider, row.capability): dict(row.config_json or {})
        for row in rows
        if row.enabled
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
    base_revision = int(raw_revision) if raw_revision is not None else None
    canvas = CanvasService(session)
    try:
        saved = await canvas.replace_graph(
            jid,
            list(graph.get("nodes") or []),
            list(graph.get("edges") or []),
            graph.get("styleLock") or graph.get("style_lock"),
            base_revision=base_revision,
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
    except CanvasGraphValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "canvas_graph_invalid", "errors": exc.errors},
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


@router.post("/{job_id}/free-graph/versions/{version}/restore")
async def restore_free_graph_version(
    job_id: str,
    version: int,
    session: Annotated[AsyncSession, Depends(session_dep)],
    user: Annotated[UserOut, Depends(current_user)],
) -> dict[str, Any]:
    """Restore a historical revision by copying it into a new head revision."""
    jid = _parse_job_id(job_id)
    await get_authorized_job(session, jid, user, write=True, with_details=False)
    try:
        graph = await CanvasService(session).restore_version(jid, version)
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
    await get_authorized_job(session, _parse_job_id(job_id), user, with_details=False)
    canvas = CanvasService(session)
    try:
        return FreeGraphResponse(**await canvas.get_graph(_parse_job_id(job_id)))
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
        graph = await canvas.upsert_node(
            jid, body.model_dump(exclude_none=True)
        )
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
            status_code=400,
            detail={"code": "canvas_graph_invalid", "errors": exc.errors},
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
