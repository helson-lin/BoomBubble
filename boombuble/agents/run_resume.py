"""Background continuation of persisted Agent runs after canvas tasks finish."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update

from boombuble.agents.event_security import bounded_agent_payload, sanitize_agent_payload
from boombuble.agents.react_agent import ReactAgentRuntime
from boombuble.agents.run_lifecycle import (
    AgentRunEventState,
    build_agent_turn_job_meta,
    finalize_agent_run_turn,
    lock_agent_run_for_finalization,
    reconcile_agent_run_media_usage,
)
from boombuble.agents.skill_runtime import effective_cost_limits, parse_skill_manifest
from boombuble.agents.usage_persistence import AgentUsageAccumulator
from boombuble.assets import register_artifact_asset
from boombuble.config import get_settings
from boombuble.db.base import get_session_factory
from boombuble.db.models import (
    AgentEvent,
    AgentRun,
    Artifact,
    Conversation,
    Message,
    VideoJob,
)
from boombuble.logging_setup import get_logger
from boombuble.orchestrator.canvas import CanvasService
from boombuble.provider_config import refresh_provider_overrides
from boombuble.schemas.enums import JobStatus

log = get_logger(__name__)


def _validated_llm_provider_snapshot(run: AgentRun) -> dict[str, Any]:
    checkpoint = dict(run.checkpoint_json or {})
    snapshot = checkpoint.get("llm_provider_snapshot")
    if not isinstance(snapshot, dict) or not snapshot:
        raise RuntimeError("Agent 的 LLM Provider 快照缺失，请重新发送指令")
    if str(snapshot.get("capability") or "") != "llm":
        raise RuntimeError("Agent 的 LLM Provider 快照类型不匹配")
    source = str(snapshot.get("source") or "")
    if source not in {"database", "environment"}:
        raise RuntimeError("Agent 的 LLM Provider 快照来源无效")
    if source == "database" and not str(snapshot.get("config_id") or ""):
        raise RuntimeError("Agent 的 LLM Provider 快照缺少配置身份")
    if str(snapshot.get("name") or "") != str(run.provider or ""):
        raise RuntimeError("Agent 的 LLM Provider 快照身份不匹配")
    if (str(snapshot.get("model") or "") or None) != (str(run.model or "") or None):
        raise RuntimeError("Agent 的 LLM Provider 快照模型不匹配")
    if int(snapshot.get("config_version") or 0) != int(run.config_version or 0):
        raise RuntimeError("Agent 的 LLM Provider 快照版本不匹配")
    return dict(snapshot)


def _event_output(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("output") or event.get("result") or {}
    if not isinstance(raw, dict):
        raw = {"summary": str(raw)}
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


async def resume_agent_run_from_checkpoint(
    run_id: uuid.UUID,
    generation: int,
) -> dict[str, Any]:
    """Claim and continue one run iff its persisted generation still matches."""

    factory = get_session_factory()
    async with factory() as session:
        run = await session.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
        if (
            run is None
            or run.status != "resume_pending"
            or int(run.resume_generation or 0) != int(generation)
        ):
            return {"ok": True, "skipped": True}
        if run.job_id is None or run.conversation_id is None:
            run.status = "failed"
            run.error_message = "Agent 缺少可恢复的项目或会话关联"
            run.failure_stage = "resume.checkpoint"
            run.finished_at = datetime.now(UTC)
            await session.commit()
            return {"ok": False, "error": run.error_message}
        try:
            claimed_llm_provider_snapshot = _validated_llm_provider_snapshot(run)
        except RuntimeError as exc:
            run.status = "failed"
            run.error_message = str(exc)
            run.failure_stage = "resume.checkpoint"
            run.finished_at = datetime.now(UTC)
            await session.commit()
            return {"ok": False, "error": run.error_message}
        claimed_checkpoint = dict(run.checkpoint_json or {})
        job_id = run.job_id
        conversation_id = run.conversation_id
        project_id = run.project_id
        assistant_message_id = run.assistant_message_id
        claimed_assistant = (
            await session.get(Message, assistant_message_id)
            if assistant_message_id is not None
            else None
        )
        resume_trace = [
            item
            for item in (
                (claimed_assistant.meta or {}).get("trace", [])
                if claimed_assistant is not None and isinstance(claimed_assistant.meta, dict)
                else []
            )[-20:]
            if isinstance(item, dict)
        ]
        actor_user_id = run.created_by_user_id
        execution_mode = run.execution_mode
        claimed_skill_version = run.skill_version
        claimed_skill_snapshot = dict(run.skill_snapshot or {})
        await reconcile_agent_run_media_usage(session, run)
        usage_accumulator = AgentUsageAccumulator.from_run(run)
        prior_run_provider = run.provider
        prior_run_model = run.model
        prior_run_config_version = int(run.config_version or 0)
        run.status = "running"
        run.resume_requested_at = None
        run.last_event_at = datetime.now(UTC)
        await session.commit()

    async def locked_usage_values(session) -> dict[str, Any] | None:
        usage_run = await lock_agent_run_for_finalization(
            session,
            run_id,
            resume_generation=generation,
        )
        if usage_run is None:
            return None
        usage_accumulator.replace_media(
            await reconcile_agent_run_media_usage(session, usage_run)
        )
        return usage_accumulator.persistence_values(
            llm_provider=prior_run_provider,
            llm_model=prior_run_model,
            llm_config_version=prior_run_config_version,
        )

    try:
        async with factory() as session:
            await refresh_provider_overrides(session)
            run = await session.get(AgentRun, run_id)
            job = await session.get(VideoJob, job_id)
            conversation = await session.get(Conversation, conversation_id)
            if run is None or job is None or conversation is None:
                raise RuntimeError("Agent 恢复上下文不存在")
            if run.status != "running" or int(run.resume_generation or 0) != int(generation):
                return {"ok": True, "skipped": True}
            if (
                run.skill_version != claimed_skill_version
                or dict(run.skill_snapshot or {}) != claimed_skill_snapshot
            ):
                raise RuntimeError("Agent 恢复时 Creative Skill 快照已发生变化")
            if _validated_llm_provider_snapshot(run) != claimed_llm_provider_snapshot:
                raise RuntimeError("Agent 恢复时 LLM Provider 快照已发生变化")
            # Snapshot all run fields up front. Later canvas/provider queries
            # may commit and expire the AgentRun identity under expire_on_commit.
            prior_product_brief = dict(job.product_brief or {})
            prior_job_meta = dict(job.meta or {})
            prior_job_version = int(job.current_version or 1)
            prior_trace_id = str(job.trace_id or "")

            messages = list(
                (
                    await session.scalars(
                        select(Message)
                        .where(
                            Message.conversation_id == conversation_id,
                            Message.role.in_(["user", "assistant"]),
                            Message.status.in_(["completed", "failed", "cancelled"]),
                        )
                        .order_by(Message.sequence.desc())
                        .limit(20)
                    )
                ).all()
            )
            messages.reverse()
            history = [
                {"role": message.role, "content": message.content}
                for message in messages
                if message.content.strip()
            ]
            assistant = (
                await session.get(Message, assistant_message_id)
                if assistant_message_id is not None
                else None
            )
            previous_meta = dict(assistant.meta or {}) if assistant is not None else {}
            checkpoint = dict(run.checkpoint_json or {})
            graph = await CanvasService(session).get_graph(job_id)
            job_meta = {
                **prior_job_meta,
                "free_graph": graph,
                "agent_continuation": True,
                "agent_turn_scope": checkpoint.get("turn_scope") or {},
                "agent_pending_approval": checkpoint.get("pending_approval"),
                "agent_trace": previous_meta.get("trace") or [],
                "agent_question_options": previous_meta.get("question_options") or [],
            }
            settings = get_settings()
            skill_manifest = parse_skill_manifest(claimed_skill_snapshot)
            effective_media_runs, effective_confirmation = effective_cost_limits(
                server_max_media_runs=settings.react_max_media_runs,
                server_confirmation_cny=settings.react_cost_confirmation_cny,
                skill_manifest=skill_manifest,
            )
            llm_provider_configs = {
                (str(prior_run_provider), "llm"): dict(
                    claimed_llm_provider_snapshot.get("config") or {}
                )
            }
            # Seed ledger with prior usage so joint budgets continue correctly.
            runtime = ReactAgentRuntime(
                job_id=job_id,
                version=prior_job_version,
                trace_id=prior_trace_id,
                interpret_goal=True,
                product_brief=prior_product_brief,
                conversation=history,
                job_meta={
                    **job_meta,
                    "llm_provider": prior_run_provider,
                    "llm_model": prior_run_model,
                },
                session=session,
                max_steps=settings.react_max_steps,
                step_timeout_sec=settings.react_step_timeout_sec,
                max_media_runs=effective_media_runs,
                cost_mode=settings.react_cost_mode,
                cost_confirmation_cny=effective_confirmation,
                actor_user_id=actor_user_id,
                agent_run_id=run_id,
                expected_resume_generation=generation,
                task_wait_timeout_sec=settings.react_task_wait_timeout_sec,
                task_poll_interval_sec=settings.react_task_poll_interval_sec,
                execution_mode=execution_mode,
                approval_source_message_id=assistant_message_id,
                approval_project_id=project_id,
                approval_conversation_id=conversation_id,
                persistent_approvals=True,
                skill_snapshot=claimed_skill_snapshot,
                llm_config_version=prior_run_config_version,
                llm_provider_snapshot=claimed_llm_provider_snapshot,
                llm_provider_configs=llm_provider_configs,
                turn_assets=[
                    dict(item)
                    for item in (checkpoint.get("turn_scope") or {}).get("turn_assets") or []
                    if isinstance(item, dict)
                ],
            )
            usage_accumulator.seed_runtime(runtime)

            event_state = AgentRunEventState(
                turn_scope=dict(checkpoint.get("turn_scope") or {})
            )
            trace = resume_trace
            # Runtime usage events are cumulative snapshots.  Resume seeds the
            # Runtime with the already-persisted totals, so finalization must
            # overwrite with the latest snapshot instead of adding the prior
            # values a second time.
            max_event_sequence = await session.scalar(
                select(func.max(AgentEvent.sequence)).where(AgentEvent.agent_run_id == run_id)
            )
            event_sequence = int(max_event_sequence if max_event_sequence is not None else -1) + 1

            async for raw_event in runtime.run():
                event = dict(raw_event)
                artifacts = event.pop("_artifacts", [])
                artifact_ids: list[str] = []
                for artifact in artifacts:
                    row = Artifact(
                        job_id=job_id,
                        artifact_type=artifact.get("artifact_type") or "cover",
                        uri=artifact.get("uri") or "",
                        version=int(job.current_version or 1),
                        variant_index=int(artifact.get("variant_index") or 0),
                        meta=artifact.get("metadata") or {},
                    )
                    session.add(row)
                    await session.flush()
                    await register_artifact_asset(session, row, job)
                    artifact_ids.append(str(row.id))
                if artifact_ids:
                    event["artifact_ids"] = artifact_ids
                usage_accumulator.absorb_event(event)
                event_state.absorb(event)
                if event.get("type") in {"trace", "tool.call", "tool.result"}:
                    persisted = sanitize_agent_payload(event)
                    if isinstance(persisted, dict):
                        trace.append(persisted)
                    session.add(
                        AgentEvent(
                            agent_run_id=run_id,
                            event_type=str(event.get("type")),
                            tool_name=(str(event.get("tool") or event.get("name") or "") or None),
                            input_json=bounded_agent_payload(
                                event.get("input")
                                or event.get("args")
                                or event.get("arguments")
                                or {}
                            ),
                            output_json=_event_output(event),
                            sequence=event_sequence,
                        )
                    )
                    event_sequence += 1

            # Flush trace events before the shared Project→AgentRun finalizer.
            await session.commit()
            finalization = await finalize_agent_run_turn(
                session,
                run_id=run_id,
                project_id=project_id,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message_id,
                execution_mode=execution_mode,
                llm_provider_snapshot=claimed_llm_provider_snapshot,
                llm_provider=prior_run_provider,
                llm_model=prior_run_model,
                llm_config_version=prior_run_config_version,
                state=event_state,
                usage=usage_accumulator,
                trace=trace,
                resumed=True,
                resume_generation=generation,
            )
            if finalization is None:
                await session.rollback()
                return {"ok": True, "skipped": True, "reason": "run_fence_lost"}
            history.append({"role": "assistant", "content": event_state.final_message})
            await CanvasService(session).merge_job_meta(
                job_id,
                lambda current: build_agent_turn_job_meta(
                    current,
                    conversation_id=conversation_id,
                    state=event_state,
                    usage=usage_accumulator,
                    trace=trace,
                    history=history,
                ),
                status=JobStatus.READY.value,
            )
            return {
                "ok": finalization.run_status != "failed",
                "status": finalization.persisted_run_status,
            }
    except asyncio.CancelledError:
        # Keep the run recoverable, but do not lose usage already emitted by
        # the Runtime before a worker shutdown or cooperative cancellation.
        async with factory() as session:
            usage_values = await locked_usage_values(session)
            if usage_values is not None:
                await session.execute(
                    update(AgentRun)
                    .where(
                        AgentRun.id == run_id,
                        AgentRun.status == "running",
                        AgentRun.resume_generation == generation,
                    )
                    .values(
                        **usage_values,
                        last_event_at=datetime.now(UTC),
                    )
                )
                await session.commit()
            else:
                await session.rollback()
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception(
            "agent_resume_failed",
            run_id=str(run_id),
            generation=generation,
        )
        async with factory() as session:
            failed_at = datetime.now(UTC)
            public_error = "后台恢复 Agent 失败，请重新发送指令。"
            failure_state = AgentRunEventState(
                final_message=public_error,
                runtime_status="failed",
                turn_scope=dict(claimed_checkpoint.get("turn_scope") or {}),
                failure_stage="resume.worker",
            )
            failure = await finalize_agent_run_turn(
                session,
                run_id=run_id,
                project_id=project_id,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message_id,
                execution_mode=execution_mode,
                llm_provider_snapshot=claimed_llm_provider_snapshot,
                llm_provider=prior_run_provider,
                llm_model=prior_run_model,
                llm_config_version=prior_run_config_version,
                state=failure_state,
                usage=usage_accumulator,
                trace=resume_trace,
                resumed=True,
                resume_generation=generation,
                completed_at=failed_at,
                run_error_message=str(exc)[:2000],
            )
            if failure is None:
                await session.rollback()
                return {"ok": True, "skipped": True, "reason": "run_fence_lost"}
            await session.commit()
        return {"ok": False, "error": str(exc)[:2000]}
