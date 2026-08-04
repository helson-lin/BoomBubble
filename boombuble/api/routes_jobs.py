"""Video job REST endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.api.deps import session_dep
from boombuble.config import get_settings
from boombuble.logging_setup import get_logger
from boombuble.orchestrator.dag import parallel_siblings
from boombuble.orchestrator.service import OrchestratorService
from boombuble.schemas.api import (
    AgentMessageRequest,
    ArtifactOut,
    CreateVideoJobRequest,
    CreateVideoJobResponse,
    FreeNodeRunRequest,
    FreeNodeRunResponse,
    JobArtifactsResponse,
    JobStatusResponse,
    ProjectListResponse,
    ProjectSummary,
    RerunJobRequest,
    TaskSummary,
)
from boombuble.schemas.enums import ArtifactType, JobStatus, TaskName, TaskStatus

log = get_logger(__name__)
router = APIRouter(prefix="/api/v1/video-jobs", tags=["video-jobs"])


def _project_cover(job) -> tuple[str | None, str | None, int]:
    """Return (cover_uri, cover_url, image_count) for dashboard cards."""
    brief = job.product_brief if isinstance(job.product_brief, dict) else {}
    assets = brief.get("assets") if isinstance(brief.get("assets"), dict) else {}
    images = list(assets.get("images") or [])
    image_count = len(images)
    cover_uri: str | None = None
    for img in images:
        if isinstance(img, str) and img.strip():
            cover_uri = img.strip()
            break
    # Prefer first image artifact (cover / generated) when product URL missing
    if not cover_uri and getattr(job, "artifacts", None):
        for art in job.artifacts:
            uri = art.uri or ""
            low = uri.lower()
            if art.artifact_type in ("cover",) or low.endswith(
                (".jpg", ".jpeg", ".png", ".webp", ".gif")
            ):
                cover_uri = uri
                break
    cover_url: str | None = None
    if cover_uri:
        if cover_uri.startswith("http://") or cover_uri.startswith("https://"):
            cover_url = cover_uri
        else:
            from urllib.parse import quote

            cover_url = f"/api/v1/media?uri={quote(cover_uri, safe='')}"
    return cover_uri, cover_url, image_count


def _project_summary(job) -> ProjectSummary:
    brief = job.product_brief if isinstance(job.product_brief, dict) else {}
    name = str(brief.get("product_name") or job.product_id or "未命名项目")
    cover_uri, cover_url, image_count = _project_cover(job)
    return ProjectSummary(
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


async def _enqueue_pipeline(job_id: uuid.UUID, tasks: list[str], version: int) -> None:
    """Enqueue worker tasks; if Redis is down, still return job (recoverable)."""
    try:
        redis = await create_pool(_redis_settings())
        try:
            for task_name in tasks:
                await redis.enqueue_job(
                    "run_pipeline_task",
                    str(job_id),
                    task_name,
                    version,
                )
        finally:
            await redis.close()
    except Exception as exc:  # noqa: BLE001
        log.warning("enqueue_failed", job_id=str(job_id), error=str(exc))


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
        job_id=str(job.id),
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
    limit: int = 50,
    offset: int = 0,
) -> ProjectListResponse:
    """List jobs as dashboard projects (name + cover)."""
    from sqlalchemy.orm import selectinload

    from boombuble.db.models import VideoJob
    from sqlalchemy import select

    orch = OrchestratorService(session)
    total = await orch.count_jobs()
    # Load with artifacts for cover fallback
    stmt = (
        select(VideoJob)
        .options(selectinload(VideoJob.artifacts))
        .order_by(VideoJob.updated_at.desc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 200)))
    )
    result = await session.execute(stmt)
    jobs = list(result.scalars().unique().all())
    return ProjectListResponse(
        projects=[_project_summary(j) for j in jobs],
        total=total,
    )


@router.post("", response_model=CreateVideoJobResponse, status_code=status.HTTP_201_CREATED)
async def create_video_job(
    body: CreateVideoJobRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
) -> CreateVideoJobResponse:
    orch = OrchestratorService(session)
    job = await orch.create_job(body)
    # Snapshot before further commits expire ORM attributes (async-safe).
    job_id = job.id
    version = job.current_version
    work_mode = (body.work_mode or "agent").strip().lower()
    if work_mode == "free":
        # Free canvas: no DAG enqueue
        return CreateVideoJobResponse(job_id=str(job_id), status=JobStatus.READY)
    starters = await orch.enqueue_start(job_id)
    await _enqueue_pipeline(job_id, [t.value for t in starters], version)
    return CreateVideoJobResponse(
        job_id=str(job_id),
        status=JobStatus.PLANNING if work_mode == "agent" else JobStatus.VALIDATING,
    )


@router.post("/{job_id}/agent-messages", response_model=JobStatusResponse)
async def send_agent_message(
    job_id: str,
    body: AgentMessageRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
) -> JobStatusResponse:
    """Continue a general Agent conversation and ask the Planner for a new turn."""

    orch = OrchestratorService(session)
    jid = _parse_job_id(job_id)
    existing = await orch.get_job(jid, with_details=False)
    if existing is None:
        raise HTTPException(status_code=404, detail="job not found")
    if (existing.meta or {}).get("work_mode") != "agent":
        raise HTTPException(status_code=400, detail="job is not an agent project")
    try:
        job, version = await orch.append_agent_message(jid, body.message)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    starters = await orch.enqueue_start(jid)
    await _enqueue_pipeline(jid, [task.value for task in starters], version)
    refreshed = await orch.get_job(jid)
    assert refreshed is not None
    return _job_status_response(refreshed)


@router.post("/{job_id}/free-nodes/run", response_model=FreeNodeRunResponse)
async def run_free_node(
    job_id: str,
    body: FreeNodeRunRequest,
    session: Annotated[AsyncSession, Depends(session_dep)],
) -> FreeNodeRunResponse:
    """Execute one free-canvas node (gen_image | gen_video), wiring parent media as inputs."""
    from uuid import UUID

    from boombuble.agents.free_node import run_gen_image, run_gen_video
    from boombuble.db.models import Artifact

    orch = OrchestratorService(session)
    jid = _parse_job_id(job_id)
    job = await orch.get_job(jid)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    meta = job.meta if isinstance(job.meta, dict) else {}
    if (meta.get("work_mode") or "pipeline") != "free":
        raise HTTPException(status_code=400, detail="job is not free-canvas mode")

    parent_uris = list(body.parent_uris or [])
    # Resolve artifact ids → uris
    for aid in body.parent_artifact_ids or []:
        try:
            au = UUID(str(aid))
        except ValueError:
            continue
        art = await session.get(Artifact, au)
        if art and art.job_id == jid and art.uri:
            parent_uris.append(art.uri)

    brief = job.product_brief if isinstance(job.product_brief, dict) else {}
    version = int(job.current_version or 1)
    try:
        if body.kind == "gen_image":
            out = await run_gen_image(
                job_id=str(jid),
                version=version,
                node_id=body.node_id,
                prompt=body.prompt,
                parent_uris=parent_uris,
                product_brief=brief,
                image_model=body.image_model or meta.get("image_model"),
                aspect_ratio=body.aspect_ratio,
                image_size=body.image_size,
            )
        else:
            out = await run_gen_video(
                job_id=str(jid),
                version=version,
                node_id=body.node_id,
                prompt=body.prompt,
                parent_uris=parent_uris,
                product_brief=brief,
                video_model=body.video_model or meta.get("video_model"),
                duration_sec=body.duration_sec or job.duration_sec,
                aspect_ratio=body.aspect_ratio,
            )
    except Exception as exc:  # noqa: BLE001
        log.exception("free_node_run_failed", job_id=job_id, node=body.node_id)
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
        artifact_ids.append(str(row.id))

    # Store last free node output on meta for UI
    free_nodes = dict(meta.get("free_nodes") or {})
    free_nodes[body.node_id] = {
        "kind": body.kind,
        "ok": True,
        "message": out.get("message"),
        "output": {k: v for k, v in out.items() if k != "artifacts"},
        "artifact_ids": artifact_ids,
    }
    job.meta = {**meta, "free_nodes": free_nodes, "work_mode": "free"}
    job.status = JobStatus.READY.value
    await session.commit()

    return FreeNodeRunResponse(
        job_id=str(jid),
        node_id=body.node_id,
        kind=body.kind,
        ok=True,
        message=str(out.get("message") or "ok"),
        output={k: v for k, v in out.items() if k != "artifacts"},
        artifact_ids=artifact_ids,
    )


@router.put("/{job_id}/free-graph")
async def save_free_graph(
    job_id: str,
    body: dict,
    session: Annotated[AsyncSession, Depends(session_dep)],
) -> dict:
    """Persist free-canvas node/edge layout on job.meta.free_graph."""
    orch = OrchestratorService(session)
    jid = _parse_job_id(job_id)
    job = await orch.get_job(jid)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    meta = dict(job.meta or {})
    if (meta.get("work_mode") or "pipeline") != "free":
        raise HTTPException(status_code=400, detail="job is not free-canvas mode")
    graph = body.get("graph") if isinstance(body.get("graph"), dict) else body
    meta["free_graph"] = {
        "nodes": graph.get("nodes") or [],
        "edges": graph.get("edges") or [],
    }
    job.meta = meta
    await session.commit()
    return {"ok": True, "job_id": str(jid)}


@router.get("/{job_id}", response_model=JobStatusResponse)
async def get_video_job(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
) -> JobStatusResponse:
    orch = OrchestratorService(session)
    job = await orch.get_job(_parse_job_id(job_id))
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return _job_status_response(job)


@router.get("/{job_id}/artifacts", response_model=JobArtifactsResponse)
async def get_job_artifacts(
    job_id: str,
    session: Annotated[AsyncSession, Depends(session_dep)],
) -> JobArtifactsResponse:
    orch = OrchestratorService(session)
    jid = _parse_job_id(job_id)
    job = await orch.get_job(jid)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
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
) -> JobStatusResponse:
    orch = OrchestratorService(session)
    jid = _parse_job_id(job_id)
    job = await orch.get_job(jid)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")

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
    await _enqueue_pipeline(jid, [t.value for t in to_run], version)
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
