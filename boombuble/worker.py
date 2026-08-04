"""Arq worker — runs pipeline tasks and advances the orchestrator."""

from __future__ import annotations

import uuid
from typing import Any

from arq.connections import RedisSettings
from sqlalchemy import select

from boombuble.agents.base import AgentContext
from boombuble.agents.registry import build_agent_registry
from boombuble.config import get_settings
from boombuble.db.base import get_session_factory
from boombuble.db.models import Artifact, JobTask
from boombuble.logging_setup import configure_logging, get_logger
from boombuble.orchestrator.service import OrchestratorService
from boombuble.schemas.enums import TaskName, TaskStatus

log = get_logger(__name__)
_AGENTS = build_agent_registry()


def _redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(get_settings().redis_url)


async def _load_prior_outputs(
    session, job_id: uuid.UUID, version: int
) -> dict[str, Any]:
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
            prior[task.task_name] = task.output_json or {}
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
        orch = OrchestratorService(session)
        job = await orch.get_job(jid, with_details=False)
        if job is None:
            log.error("job_missing", job_id=job_id)
            return {"ok": False, "error": "job not found"}

        product_brief = dict(job.product_brief or {})
        job_meta = dict(job.meta or {})
        trace_id = job.trace_id

        agent = _AGENTS.get(tname)
        if agent is None:
            await orch.mark_task_failed(jid, tname, f"unknown task {task_name}", retryable=False)
            return {"ok": False, "error": "unknown task"}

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
            input_data["image_model"] = (
                job_meta.get("image_model") or product_brief.get("image_model")
            )
        if job_meta.get("video_model") or product_brief.get("video_model"):
            input_data["video_model"] = (
                job_meta.get("video_model") or product_brief.get("video_model")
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

        await orch.mark_task_running(jid, tname, version=version)
        agent_ctx = AgentContext(
            job_id=jid,
            task_name=task_name,
            version=version,
            product_brief=product_brief,
            input_data=input_data,
            trace_id=trace_id,
        )
        try:
            result = await agent.run(agent_ctx)
        except Exception as exc:  # noqa: BLE001
            log.exception("agent_crash", job_id=job_id, task=task_name)
            await orch.mark_task_failed(
                jid, tname, f"agent exception: {exc}", retryable=True, version=version
            )
            return {"ok": False, "error": str(exc)}

        if not result.success:
            await orch.mark_task_failed(
                jid,
                tname,
                result.error or "agent failed",
                retryable=result.retryable,
                version=version,
            )
            return {"ok": False, "error": result.error}

        for art in result.artifacts:
            session.add(
                Artifact(
                    job_id=jid,
                    artifact_type=art["artifact_type"],
                    uri=art["uri"],
                    version=version,
                    variant_index=art.get("variant_index", 0),
                    meta=art.get("metadata") or {},
                )
            )
        await session.commit()

        next_tasks = await orch.mark_task_success(
            jid, tname, output=result.output, version=version
        )

        redis = ctx.get("redis")
        if redis is not None and next_tasks:
            for nxt in next_tasks:
                await redis.enqueue_job(
                    "run_pipeline_task",
                    job_id,
                    nxt.value,
                    version,
                )

        log.info(
            "task_done",
            job_id=job_id,
            task=task_name,
            agent=agent.name,
            next=[t.value for t in next_tasks],
        )
        return {"ok": True, "next": [t.value for t in next_tasks]}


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


async def shutdown(ctx: dict[str, Any]) -> None:
    log.info("worker_stop")


class WorkerSettings:
    functions = [run_pipeline_task]
    on_startup = startup
    on_shutdown = shutdown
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
