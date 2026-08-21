"""Arq worker — runs pipeline tasks and advances the orchestrator."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import or_, select, update

from boombuble.agents.base import AgentContext
from boombuble.agents.registry import build_agent_registry
from boombuble.agents.run_lifecycle import (
    recover_stale_agent_resumes,
    schedule_ready_agent_resumes,
)
from boombuble.agents.run_resume import resume_agent_run_from_checkpoint
from boombuble.api.authorization import ensure_uris_access
from boombuble.assets import register_artifact_asset
from boombuble.config import get_settings
from boombuble.db.base import get_session_factory
from boombuble.db.models import AgentRun, Artifact, JobTask, JobTaskAttempt, User, VideoJob
from boombuble.logging_setup import configure_logging, get_logger
from boombuble.orchestrator.canvas_tasks import (
    CanvasTaskService,
    validate_professional_input_provenance,
)
from boombuble.orchestrator.error_diagnostics import classify_canvas_error
from boombuble.orchestrator.node_execution import (
    NodeExecutionRequest,
    cancel_node,
    execute_node,
    query_node_result,
)
from boombuble.orchestrator.service import OrchestratorService
from boombuble.outbox import (
    dispatch_pending_events,
    record_canvas_dispatch,
    record_task_dispatch,
    record_task_dispatches,
)
from boombuble.provider_config import provider_runtime_snapshot, refresh_provider_overrides
from boombuble.schemas.enums import TaskName, TaskStatus

log = get_logger(__name__)
_AGENTS = build_agent_registry()


def _redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(get_settings().redis_url)


async def _canvas_heartbeat_loop(
    task_id: uuid.UUID, lease_token: str, stop: asyncio.Event, *, interval_seconds: int = 30
) -> None:
    factory = get_session_factory()
    while True:
        if stop.is_set():
            return
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
            return
        except TimeoutError:
            pass
        try:
            async with factory() as session:
                if not await CanvasTaskService(session).heartbeat(task_id, lease_token):
                    return
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            # A transient heartbeat database failure is observable but must
            # not discard a provider result. Completion still checks the lease
            # atomically and rejects stale ownership.
            log.exception("canvas_task_heartbeat_failed", task_id=str(task_id))
            if stop.is_set():
                return


async def run_canvas_task(ctx: dict[str, Any], task_id: str) -> dict[str, Any]:
    """Claim and execute one durable canvas task exactly once per lease."""

    configure_logging()
    tid = uuid.UUID(task_id)
    factory = get_session_factory()
    async with factory() as session:
        await refresh_provider_overrides(session)
        task = await CanvasTaskService(session).claim(
            tid, worker_id=str(ctx.get("worker_id") or "")
        )
        if task is None:
            pending = await session.get(JobTask, tid)
            if pending is not None and pending.status == TaskStatus.PENDING.value:
                await record_canvas_dispatch(
                    session,
                    tid,
                    redelivery=True,
                    delay_seconds=(
                        2
                        if pending.stage
                        in {
                            "waiting_batch",
                            "waiting_capacity",
                            "waiting_reuse",
                            "waiting_node",
                        }
                        else 0
                    ),
                )
                await session.commit()
            return {"ok": True, "skipped": True}
        request = NodeExecutionRequest.model_validate(task.input_json)
        snapshot = task.input_json.get("snapshot") if isinstance(task.input_json, dict) else None
        if isinstance(snapshot, dict):
            provider_snapshot = dict(snapshot.get("provider") or {})
            request = request.model_copy(
                update={
                    "input_fingerprint": snapshot.get("input_fingerprint"),
                    "provider": request.provider or provider_snapshot.get("name"),
                    "model": request.model or provider_snapshot.get("model"),
                    "provider_config_version": int(provider_snapshot.get("config_version") or 0),
                    "provider_config_snapshot": provider_snapshot,
                }
            )
        lease_token = str(task.lease_token)
        created_by_user_id = getattr(task, "created_by_user_id", None)
        task_source = str(getattr(task, "source", "") or "")
        if task_source in {"manual", "agent"} and created_by_user_id is None:
            await CanvasTaskService(session).fail(
                tid,
                lease_token,
                "执行者身份已失效",
                diagnostics={
                    "error_code": "task_actor_missing",
                    "error_category": "authorization",
                    "retryable": False,
                    "user_message": "任务创建者已不存在，无法重新验证素材访问权。",
                    "provider_invoked": False,
                    "cost_cny": 0.0,
                },
            )
            return {"ok": False, "error": "task_actor_missing"}
        if created_by_user_id is not None:
            actor = await session.get(User, created_by_user_id)
            if actor is None:
                await CanvasTaskService(session).fail(
                    tid,
                    lease_token,
                    "执行者身份已失效",
                    diagnostics={
                        "error_code": "task_actor_missing",
                        "error_category": "authorization",
                        "retryable": False,
                        "user_message": "任务创建者已不存在，无法重新验证素材访问权。",
                        "provider_invoked": False,
                        "cost_cny": 0.0,
                    },
                )
                return {"ok": False, "error": "task_actor_missing"}
            input_media_uris = [
                str(item.get("uri") or "")
                for item in request.input_media
                if isinstance(item, dict) and item.get("uri")
            ]
            execution_uris = [
                *request.parent_uris,
                *request.reference_uris,
                *input_media_uris,
            ]
            try:
                await ensure_uris_access(
                    session,
                    execution_uris,
                    actor,
                )
            except Exception as access_error:  # noqa: BLE001
                await CanvasTaskService(session).fail(
                    tid,
                    lease_token,
                    "执行时媒体授权已失效",
                    diagnostics={
                        "error_code": "media_access_revoked",
                        "error_category": "authorization",
                        "retryable": False,
                        "user_message": "引用媒体已删除或当前用户不再具有访问权。",
                        "provider_invoked": False,
                        "cost_cny": 0.0,
                    },
                )
                return {
                    "ok": False,
                    "error": "media_access_revoked",
                    "detail": str(access_error)[:200],
                }
        try:
            await validate_professional_input_provenance(session, request)
        except ValueError as provenance_error:
            await CanvasTaskService(session).fail(
                tid,
                lease_token,
                "专业节点输入产物无法验证",
                diagnostics={
                    "error_code": "professional_input_provenance_invalid",
                    "error_category": "validation",
                    "retryable": False,
                    "user_message": str(provenance_error)[:500],
                    "provider_invoked": False,
                    "cost_cny": 0.0,
                },
            )
            return {
                "ok": False,
                "error": "professional_input_provenance_invalid",
            }

    stop = asyncio.Event()
    heartbeat = asyncio.create_task(_canvas_heartbeat_loop(tid, lease_token, stop))
    try:
        result = await execute_node(request)
    except Exception as exc:  # noqa: BLE001
        diagnostics = classify_canvas_error(exc)
        safe_error = str(diagnostics["technical_message"])
        provider_task_id = str(diagnostics.get("provider_task_id") or "")
        if diagnostics.get("error_category") == "timeout" and provider_task_id:
            try:
                reconciled = await query_node_result(request, provider_task_id)
            except Exception as query_exc:  # noqa: BLE001
                log.warning(
                    "canvas_provider_reconcile_failed",
                    task_id=str(tid),
                    error=classify_canvas_error(query_exc)["technical_message"],
                )
            else:
                if reconciled is not None:
                    async with factory() as session:
                        committed = await CanvasTaskService(session).complete(
                            tid, lease_token, reconciled
                        )
                    return {"ok": committed, "reconciled": True, "stale": not committed}
        async with factory() as session:
            await CanvasTaskService(session).fail(
                tid,
                lease_token,
                safe_error,
                diagnostics=diagnostics,
            )
        return {
            "ok": False,
            "error": safe_error,
            "error_code": diagnostics["error_code"],
            "retryable": diagnostics["retryable"],
        }
    finally:
        stop.set()
        await heartbeat

    async with factory() as session:
        committed = await CanvasTaskService(session).complete(tid, lease_token, result)
    return {"ok": committed, "stale": not committed}


async def cancel_canvas_task(ctx: dict[str, Any], task_id: str) -> dict[str, Any]:
    """Attempt physical provider cancellation only from the worker process."""

    del ctx
    tid = uuid.UUID(task_id)
    factory = get_session_factory()
    async with factory() as session:
        await refresh_provider_overrides(session)
        task = await session.get(JobTask, tid)
        if task is None or task.status != TaskStatus.CANCELLED.value:
            return {"ok": True, "skipped": True}
        acknowledged = False
        if task.provider_task_id:
            request = NodeExecutionRequest.model_validate(task.input_json)
            snapshot = (
                task.input_json.get("snapshot") if isinstance(task.input_json, dict) else None
            )
            if isinstance(snapshot, dict):
                request = request.model_copy(
                    update={"provider_config_snapshot": dict(snapshot.get("provider") or {})}
                )
            acknowledged = await cancel_node(request, task.provider_task_id)
        if acknowledged:
            task.cancellation_mode = "physical"
            await session.commit()
        return {"ok": True, "mode": "physical" if acknowledged else "logical"}


async def resume_agent_run(ctx: dict[str, Any], run_id: str, generation: int) -> dict[str, Any]:
    """Continue one persisted Agent run after its task dependencies finish."""

    del ctx
    configure_logging()
    rid = uuid.UUID(run_id)
    stop = asyncio.Event()
    heartbeat = asyncio.create_task(_agent_resume_heartbeat(rid, int(generation), stop))
    try:
        return await resume_agent_run_from_checkpoint(rid, int(generation))
    finally:
        stop.set()
        await heartbeat


async def _load_prior_outputs(session, job_id: uuid.UUID, version: int) -> dict[str, Any]:
    """Load successful task outputs for this version, falling back to older versions.

    Partial reruns only re-seed tasks from a stage onward on a new version, so
    upstream successes (script / storyboard / assets) live on prior versions.
    Prefer the newest success per task_name at or below `version`.
    """
    stmt = (
        select(JobTask)
        .where(
            JobTask.job_id == job_id,
            JobTask.version <= version,
            JobTask.status == TaskStatus.SUCCESS.value,
        )
        .order_by(JobTask.version.desc())
    )
    result = await session.execute(stmt)
    prior: dict[str, Any] = {}
    for task in result.scalars().all():
        # First hit is highest version due to order_by desc
        if task.task_name not in prior:
            output = dict(task.output_json or {})
            output.setdefault("_source_version", task.version)
            prior[task.task_name] = output
    return prior


def _build_input_data(tname: TaskName, prior: dict[str, Any]) -> dict[str, Any]:
    """Map prior outputs into a flat input bag for the current agent."""
    data: dict[str, Any] = {"prior_outputs": prior}

    # Preferred script source: compliance approved, else generate_script
    compliance = prior.get(TaskName.COMPLIANCE_REVIEW.value) or {}
    script_out = prior.get(TaskName.GENERATE_SCRIPT.value) or {}
    if compliance.get("script_package"):
        data["script_package"] = compliance["script_package"]
        data["approved_script"] = compliance.get("approved_script") or compliance["script_package"]
    elif script_out.get("script_package"):
        data["script_package"] = script_out["script_package"]

    storyboard = prior.get(TaskName.GENERATE_STORYBOARD.value) or {}
    if storyboard.get("storyboard"):
        data["storyboard"] = storyboard["storyboard"]

    assets = prior.get(TaskName.PROCESS_ASSETS.value) or {}
    if assets.get("images"):
        data["images"] = assets["images"]
    if assets.get("assets_manifest"):
        data["assets_manifest"] = assets["assets_manifest"]

    voice = prior.get(TaskName.SYNTHESIZE_VOICE.value) or {}
    if voice.get("audio_uri"):
        data["audio_uri"] = voice["audio_uri"]
        data["voice"] = voice

    return data


async def _expand_drama_plan(session, job_id: uuid.UUID, output: dict[str, Any]) -> None:
    """Insert breakdown sub-nodes (scene breakdowns + prop breakdown) between
    breakdown_script and generate_storyboard so the canvas shows the expanded
    drama orchestration. Sub-nodes are concept steps: no worker, just data —
    the orchestrator treats their dependencies as satisfied."""

    job = await session.get(VideoJob, job_id)
    if job is None:
        return
    meta = dict(job.meta or {})
    plan = meta.get("workflow_plan")
    if not isinstance(plan, dict) or not isinstance(plan.get("nodes"), list):
        return
    nodes = list(plan["nodes"])
    idx = next(
        (
            i
            for i, n in enumerate(nodes)
            if isinstance(n, dict) and n.get("task_name") == TaskName.BREAKDOWN_SCRIPT.value
        ),
        None,
    )
    if idx is None:
        return

    inserted: list[dict[str, Any]] = []
    for sc in output.get("scene_nodes") or []:
        nid = str(sc.get("node_id") or TaskName.SCENE_BREAKDOWN.value)
        inserted.append(
            {
                "task_name": nid,
                "depends_on": [TaskName.BREAKDOWN_SCRIPT.value],
                "reason": f"场景拆解 · {sc.get('title') or ''}",
            }
        )
    props = output.get("props") or []
    if props:
        inserted.append(
            {
                "task_name": TaskName.PROP_BREAKDOWN.value,
                "depends_on": [TaskName.BREAKDOWN_SCRIPT.value],
                "reason": f"道具拆解 · {len(props)} 项",
            }
        )
    if not inserted:
        return

    insert_at = idx + 1
    nodes[insert_at:insert_at] = inserted
    last = inserted[-1]["task_name"]
    for n in nodes:
        if isinstance(n, dict) and n.get("task_name") == TaskName.GENERATE_STORYBOARD.value:
            deps = [d for d in (n.get("depends_on") or []) if d != TaskName.BREAKDOWN_SCRIPT.value]
            deps.append(last)
            n["depends_on"] = deps
    plan["nodes"] = nodes
    meta["workflow_plan"] = plan
    job.meta = meta
    await session.commit()


async def run_pipeline_task(
    ctx: dict[str, Any],
    job_id: str,
    task_name: str,
    version: int,
) -> dict[str, Any]:
    """Arq job entry — ctx is the arq context dict (includes redis)."""
    configure_logging()
    jid = uuid.UUID(job_id)
    tname = TaskName(task_name)
    factory = get_session_factory()

    async with factory() as session:
        await refresh_provider_overrides(session)
        orch = OrchestratorService(session)
        job = await orch.get_job(jid, with_details=False)
        if job is None:
            log.error("job_missing", job_id=job_id)
            return {"ok": False, "error": "job not found"}

        product_brief = dict(job.product_brief or {})
        job_meta = dict(job.meta or {})
        trace_id = job.trace_id

        prior = await _load_prior_outputs(session, jid, version)
        input_data = _build_input_data(tname, prior)
        # Pipeline flags (TTS optional, Seedance audio, …)
        from boombuble.pipeline_options import resolve_tts_enabled

        input_data["tts_enabled"] = resolve_tts_enabled(
            job_meta=job_meta, product_brief=product_brief
        )
        input_data["job_meta"] = job_meta
        input_data["variant_count"] = int(job_meta.get("variant_count") or 1)
        if job_meta.get("agent_message"):
            input_data["agent_message"] = str(job_meta["agent_message"])
        if job_meta.get("agent_messages"):
            input_data["agent_messages"] = list(job_meta["agent_messages"])
        # Per-job media models (process_assets / compose_video)
        if job_meta.get("image_model") or product_brief.get("image_model"):
            input_data["image_model"] = job_meta.get("image_model") or product_brief.get(
                "image_model"
            )
        if job_meta.get("video_model") or product_brief.get("video_model"):
            input_data["video_model"] = job_meta.get("video_model") or product_brief.get(
                "video_model"
            )
        # Human prompt overrides from rerun UI
        for key in (
            "image_prompt",
            "image_prompts",
            "video_prompt",
            "video_prompts",
        ):
            if job_meta.get(key) is not None:
                input_data[key] = job_meta[key]

        try:
            claimed_task = await orch.mark_task_running(jid, tname, version=version)
        except ValueError as exc:
            # Arq may deliver a duplicate message after a connection retry.
            # A logical task is claimed once in the database, so never run the
            # provider again when another worker owns the lease.
            log.info("task_claim_skipped", job_id=job_id, task=task_name, reason=str(exc))
            return {"ok": True, "skipped": True, "reason": str(exc)}
        if claimed_task.status == TaskStatus.SUCCESS.value:
            return {"ok": True, "skipped": True, "reason": "already_success"}
        input_data["provider_config_snapshot"] = provider_runtime_snapshot()
        claimed_task.input_json = input_data
        await session.commit()
        lease_token = claimed_task.lease_token
        agent = _AGENTS.get(tname)
        if agent is None:
            await orch.mark_task_failed(
                jid,
                tname,
                f"unknown task {task_name}",
                retryable=False,
                version=version,
                lease_token=lease_token,
            )
            return {"ok": False, "error": "unknown task"}
        agent_ctx = AgentContext(
            job_id=jid,
            task_name=task_name,
            version=version,
            product_brief=product_brief,
            input_data=input_data,
            trace_id=trace_id,
        )
        heartbeat_stop = asyncio.Event()
        heartbeat_worker = asyncio.create_task(
            _heartbeat_loop(claimed_task.id, lease_token, heartbeat_stop)
        )
        try:
            result = await agent.run(agent_ctx)
        except Exception as exc:  # noqa: BLE001
            log.exception("agent_crash", job_id=job_id, task=task_name)
            await orch.mark_task_failed(
                jid,
                tname,
                f"agent exception: {exc}",
                retryable=True,
                version=version,
                lease_token=lease_token,
            )
            return {"ok": False, "error": str(exc)}
        finally:
            heartbeat_stop.set()
            heartbeat_worker.cancel()
            try:
                await heartbeat_worker
            except asyncio.CancelledError:
                pass

        if not result.success:
            await orch.mark_task_failed(
                jid,
                tname,
                result.error or "agent failed",
                retryable=result.retryable,
                version=version,
                lease_token=lease_token,
            )
            return {"ok": False, "error": result.error}

        try:
            # One batched dedupe lookup + one flush for the whole artifact set
            # instead of two round-trips per artifact.
            dedupe_keys = {
                (
                    f"pipeline:{jid}:{tname.value}:{version}:"
                    f"{art.get('variant_index', 0)}:{art['uri']}"
                )
                for art in result.artifacts
            }
            existing_keys = set(
                (
                    await session.scalars(
                        select(Artifact.dedupe_key).where(
                            Artifact.dedupe_key.in_(dedupe_keys)
                        )
                    )
                ).all()
            )
            new_rows: list[Artifact] = []
            for art in result.artifacts:
                dedupe_key = (
                    f"pipeline:{jid}:{tname.value}:{version}:"
                    f"{art.get('variant_index', 0)}:{art['uri']}"
                )
                if dedupe_key in existing_keys:
                    continue
                row = Artifact(
                    job_id=jid,
                    task_id=claimed_task.id,
                    dedupe_key=dedupe_key,
                    artifact_type=art["artifact_type"],
                    uri=art["uri"],
                    version=version,
                    variant_index=art.get("variant_index", 0),
                    meta=art.get("metadata") or {},
                )
                session.add(row)
                new_rows.append(row)
            if new_rows:
                await session.flush()
            for row in new_rows:
                await register_artifact_asset(session, row, job)
            await session.commit()

            # Drama orchestration: expand the breakdown into scene/prop sub-nodes
            # on the canvas right after 剧本拆解 succeeds.
            if tname == TaskName.BREAKDOWN_SCRIPT and (result.output or {}).get("scene_nodes"):
                await _expand_drama_plan(session, jid, result.output)

            next_tasks = await orch.mark_task_success(
                jid,
                tname,
                output=result.output,
                version=version,
                lease_token=lease_token,
            )
            await record_task_dispatches(session, jid, [task.value for task in next_tasks], version)
            await session.commit()
        except Exception as exc:  # noqa: BLE001
            # A failure after the agent produced output (artifact commit or
            # orchestrator advance) must never leave the task stuck in
            # "running": roll back and mark it retryable so arq retries or the
            # operator can rerun the job instead of a permanently dangling row.
            log.exception(
                "mark_success_crash",
                job_id=job_id,
                task=task_name,
                version=version,
            )
            try:
                await session.rollback()
                await orch.mark_task_failed(
                    jid,
                    tname,
                    f"orchestrator advance failed: {exc}",
                    retryable=True,
                    version=version,
                    lease_token=lease_token,
                )
            except Exception:  # noqa: BLE001
                log.exception(
                    "mark_failed_crash",
                    job_id=job_id,
                    task=task_name,
                    version=version,
                )
                await session.rollback()
            return {"ok": False, "error": str(exc)}

        redis = ctx.get("redis")
        if redis is not None and next_tasks:
            await dispatch_pending_events(session, redis, limit=len(next_tasks))

        log.info(
            "task_done",
            job_id=job_id,
            task=task_name,
            agent=agent.name,
            next=[t.value for t in next_tasks],
        )
        return {"ok": True, "next": [t.value for t in next_tasks]}


# A task whose lease has expired on worker startup is a crashed worker's
# leftover: arq never re-delivers in-progress jobs, so without this the DB row
# would stay ``running`` forever and the canvas would wedge on its input
# placeholder. Healthy long-running media jobs extend this lease by heartbeat.
STALE_RUNNING_SECONDS = 120
STALE_AGENT_RESUME_SECONDS = 180


async def _agent_resume_heartbeat(
    run_id: uuid.UUID,
    generation: int,
    stop: asyncio.Event,
    *,
    interval_seconds: int = 30,
) -> None:
    """Keep a claimed Agent resume generation recoverable after worker loss."""

    factory = get_session_factory()
    while True:
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
            return
        except TimeoutError:
            pass
        try:
            async with factory() as session:
                result = await session.execute(
                    update(AgentRun)
                    .where(
                        AgentRun.id == run_id,
                        AgentRun.status == "running",
                        AgentRun.resume_generation == generation,
                    )
                    .values(last_event_at=datetime.now(UTC))
                )
                await session.commit()
                if not result.rowcount:
                    return
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception(
                "agent_resume_heartbeat_failed",
                run_id=str(run_id),
                generation=generation,
            )


async def _heartbeat_loop(
    task_id: uuid.UUID,
    lease_token: str,
    stop: asyncio.Event,
    *,
    interval_seconds: int = 30,
) -> None:
    """Keep a provider call alive without sharing the worker's DB session."""

    factory = get_session_factory()
    while True:
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
            return
        except TimeoutError:
            pass
        try:
            async with factory() as heartbeat_session:
                alive = await OrchestratorService(heartbeat_session).heartbeat_task(
                    task_id, lease_token
                )
            if not alive:
                log.warning("task_heartbeat_lost", task_id=str(task_id))
                return
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            # A transient heartbeat failure must be visible, but should not
            # cancel the provider call. Recovery still has the lease timeout as
            # a safe fallback if the worker actually died.
            log.exception("task_heartbeat_failed", task_id=str(task_id))


async def _recover_stale_tasks(ctx: dict[str, Any]) -> None:
    """Re-enqueue tasks left dangling in ``running`` by a crashed worker."""
    threshold = datetime.now(UTC) - timedelta(seconds=STALE_RUNNING_SECONDS)
    factory = get_session_factory()
    async with factory() as session:
        now = datetime.now(UTC)
        stmt = (
            select(JobTask)
            .outerjoin(
                JobTaskAttempt,
                (JobTaskAttempt.task_id == JobTask.id) & (JobTaskAttempt.status == "running"),
            )
            .where(
                JobTask.status == TaskStatus.RUNNING.value,
                JobTask.source == "pipeline",
                or_(
                    JobTaskAttempt.lease_expires_at <= now,
                    JobTaskAttempt.id.is_(None) & (JobTask.started_at < threshold),
                ),
            )
            .order_by(JobTask.started_at)
        )
        stale = (await session.execute(stmt)).scalars().all()
        canvas_stale_ids = list(
            (
                await session.scalars(
                    select(JobTask.id)
                    .join(
                        JobTaskAttempt,
                        (JobTaskAttempt.task_id == JobTask.id)
                        & (JobTaskAttempt.status == "running"),
                    )
                    .where(
                        JobTask.source.in_(["manual", "agent"]),
                        JobTask.status == TaskStatus.RUNNING.value,
                        JobTaskAttempt.lease_expires_at <= now,
                    )
                )
            ).all()
        )

    for task in stale:
        log.warning(
            "recover_stale_task",
            job_id=str(task.job_id),
            task=task.task_name,
            version=task.version,
            started_at=str(task.started_at),
        )
        try:
            async with factory() as release_session:
                orch = OrchestratorService(release_session)
                released = await orch.release_expired_task(task.id)
                if released:
                    await record_task_dispatch(
                        release_session,
                        task.job_id,
                        task.task_name,
                        task.version,
                        redelivery=True,
                    )
                    await release_session.commit()
            if not released:
                continue
        except Exception:  # noqa: BLE001
            log.exception("recover_enqueue_failed", job_id=str(task.job_id))

    for canvas_task_id in canvas_stale_ids:
        try:
            async with factory() as recovery_session:
                await CanvasTaskService(recovery_session).recover_expired(canvas_task_id)
        except Exception:  # noqa: BLE001
            log.exception("canvas_task_recovery_failed", task_id=str(canvas_task_id))

    try:
        async with factory() as recovery_session:
            scheduled = await schedule_ready_agent_resumes(recovery_session)
            recovered = await recover_stale_agent_resumes(
                recovery_session,
                stale_before=datetime.now(UTC) - timedelta(seconds=STALE_AGENT_RESUME_SECONDS),
            )
            await recovery_session.commit()
            if scheduled or recovered:
                log.warning(
                    "agent_resume_recovered",
                    scheduled=len(scheduled),
                    stale=len(recovered),
                )
    except Exception:  # noqa: BLE001
        log.exception("agent_resume_recovery_failed")

    redis = ctx.get("redis")
    if redis is not None:
        async with factory() as dispatch_session:
            await dispatch_pending_events(dispatch_session, redis)


async def _dispatch_outbox(ctx: dict[str, Any]) -> None:
    redis = ctx.get("redis")
    if redis is None:
        return
    factory = get_session_factory()
    async with factory() as session:
        delivered = await dispatch_pending_events(session, redis)
        if delivered:
            log.info("outbox_dispatched", count=delivered)


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging()
    settings = get_settings()
    base, key, model = settings.resolved_llm()
    log.info(
        "worker_start",
        llm_provider=settings.llm_provider,
        llm_base_url=base,
        llm_model=model or "(unset)",
        llm_has_key=bool(key),
        tts_enabled=settings.tts_enabled,
        tts_provider=settings.tts_provider,
        tts_voice_type=settings.tencent_tts_voice_type
        if settings.tts_provider == "tencent"
        else None,
        tts_has_key=bool(settings.tencent_secret_id and settings.tencent_secret_key)
        if settings.tts_provider == "tencent"
        else None,
        agents=[t.value for t in _AGENTS],
    )
    await _recover_stale_tasks(ctx)
    await _dispatch_outbox(ctx)


async def shutdown(ctx: dict[str, Any]) -> None:
    log.info("worker_stop")


class WorkerSettings:
    functions = [
        run_pipeline_task,
        run_canvas_task,
        cancel_canvas_task,
        resume_agent_run,
    ]
    on_startup = startup
    on_shutdown = shutdown
    # Poll transactional dispatch intents while the worker is alive. The
    # polling job is deliberately separate from provider tasks so an outbox
    # retry never depends on a model task being available.
    cron_jobs = [
        cron(_dispatch_outbox, second={0, 10, 20, 30, 40, 50}, run_at_startup=True),
        cron(_recover_stale_tasks, second={5, 35}),
    ]
    redis_settings = _redis_settings()
    # Seedance 2.0 mini often needs 2–4+ minutes per clip
    job_timeout = 1200


def run() -> None:
    import sys

    from arq.cli import cli

    sys.argv = ["arq", "boombuble.worker.WorkerSettings"]
    cli()


if __name__ == "__main__":
    run()
