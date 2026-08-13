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
    build_agent_checkpoint,
    lock_agent_run_for_finalization,
    reconcile_agent_run_media_usage,
    runtime_status_to_run_status,
    schedule_agent_resumes_for_task,
)
from boombuble.agents.skill_runtime import effective_cost_limits, parse_skill_manifest
from boombuble.agents.usage_persistence import AgentUsageAccumulator
from boombuble.assets import register_artifact_asset
from boombuble.config import get_settings
from boombuble.db.base import get_session_factory
from boombuble.db.models import (
    AgentApproval,
    AgentEvent,
    AgentRun,
    Artifact,
    Conversation,
    Message,
    Project,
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
        job_id = run.job_id
        conversation_id = run.conversation_id
        project_id = run.project_id
        assistant_message_id = run.assistant_message_id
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
            )
            usage_accumulator.seed_runtime(runtime)

            final_message = ""
            final_status = "failed"
            wait_reason: str | None = None
            pending_approval: dict[str, Any] | None = None
            question_options: list[str] = []
            turn_scope: dict[str, Any] = dict(checkpoint.get("turn_scope") or {})
            trace = [
                item for item in (previous_meta.get("trace") or [])[-20:] if isinstance(item, dict)
            ]
            # Runtime usage events are cumulative snapshots.  Resume seeds the
            # Runtime with the already-persisted totals, so finalization must
            # overwrite with the latest snapshot instead of adding the prior
            # values a second time.
            failure_stage: str | None = None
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
                if isinstance(event.get("turn_scope"), dict):
                    turn_scope = dict(event["turn_scope"])
                if event.get("failure_stage"):
                    failure_stage = str(event["failure_stage"])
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
                if event.get("type") == "message.done":
                    final_message = str(event.get("message") or "")
                elif event.get("type") == "question":
                    if not final_message:
                        final_message = str(event.get("message") or "")
                    question_options = [str(item) for item in event.get("options") or []]
                    pending_approval = (
                        dict(event.get("approval") or {})
                        if isinstance(event.get("approval"), dict)
                        else None
                    )
                elif event.get("type") == "done":
                    final_status = str(event.get("status") or "failed")
                    wait_reason = str(event.get("wait_reason") or "") or None

            # Flush trace events before taking locks in the same canonical
            # order as new-turn and release APIs: Project, then AgentRun.
            await session.commit()
            await session.execute(
                select(Project.id).where(Project.id == project_id).with_for_update()
            )
            completed_at = datetime.now(UTC)
            run_status = runtime_status_to_run_status(final_status, wait_reason)
            next_checkpoint = build_agent_checkpoint(
                execution_mode=execution_mode,
                wait_reason=wait_reason,
                turn_scope=turn_scope,
                pending_approval=pending_approval,
                llm_provider_snapshot=claimed_llm_provider_snapshot,
            )
            usage_values = await locked_usage_values(session)
            if usage_values is None:
                await session.rollback()
                return {"ok": True, "skipped": True, "reason": "run_fence_lost"}
            if pending_approval and assistant_message_id is not None:
                approval_id = str(pending_approval.get("id") or "")
                if approval_id and await session.get(AgentApproval, approval_id) is None:
                    session.add(
                        AgentApproval(
                            id=approval_id,
                            project_id=project_id,
                            conversation_id=conversation_id,
                            issued_by_run_id=run_id,
                            source_message_id=assistant_message_id,
                            operation=str(pending_approval.get("operation") or ""),
                            target=str(pending_approval.get("target") or ""),
                            canvas_revision=int(pending_approval.get("revision") or 0),
                            max_cost_cny=pending_approval.get("max_cost_cny"),
                            fingerprint=str(pending_approval.get("fingerprint") or ""),
                            expires_at=datetime.fromtimestamp(
                                int(pending_approval.get("expires_at") or 0), tz=UTC
                            ),
                        )
                    )
            if assistant_message_id is not None:
                await session.execute(
                    update(Message)
                    .where(Message.id == assistant_message_id)
                    .values(
                        content=final_message,
                        status="failed" if run_status == "failed" else "completed",
                        completed_at=completed_at,
                        meta={
                            "question_options": question_options,
                            "pending_approval": pending_approval,
                            "trace": trace[-40:],
                            "continuation": run_status in {"waiting_task", "limit_reached"},
                            "turn_scope": turn_scope,
                            "resumed": True,
                        },
                    )
                )
            await session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(updated_at=completed_at)
            )
            run_update = await session.execute(
                update(AgentRun)
                .where(
                    AgentRun.id == run_id,
                    AgentRun.status == "running",
                    AgentRun.resume_generation == generation,
                )
                .values(
                    status=run_status,
                    wait_reason=wait_reason,
                    checkpoint_json=next_checkpoint,
                    last_event_at=completed_at,
                    finished_at=None if run_status == "waiting_task" else completed_at,
                    **usage_values,
                    failure_stage=failure_stage,
                    error_message=final_message if run_status == "failed" else None,
                )
            )
            if not run_update.rowcount:
                await session.rollback()
                return {"ok": True, "skipped": True, "reason": "run_fence_lost"}
            persisted_run_status = run_status
            if run_status == "waiting_task":
                for raw_task_id in next_checkpoint["turn_scope"]["task_ids"]:
                    try:
                        scheduled = await schedule_agent_resumes_for_task(
                            session, uuid.UUID(raw_task_id)
                        )
                    except ValueError:
                        continue
                    if any(scheduled_run_id == run_id for scheduled_run_id, _ in scheduled):
                        persisted_run_status = "resume_pending"

            def finish_turn(current: dict[str, Any]) -> dict[str, Any]:
                return {
                    **current,
                    "agent_runtime": "react",
                    "agent_session_id": str(conversation_id),
                    "agent_response": final_message,
                    "agent_questions": [final_message] if question_options else [],
                    "agent_question_options": question_options,
                    "agent_trace": trace[-40:],
                    "agent_continuation": run_status == "waiting_task",
                    "agent_usage": {
                        "input_tokens": usage_accumulator.input_tokens,
                        "output_tokens": usage_accumulator.output_tokens,
                    },
                    "agent_failure_stage": failure_stage,
                }

            await CanvasService(session).merge_job_meta(
                job_id,
                finish_turn,
                status=JobStatus.READY.value,
            )
            return {
                "ok": run_status != "failed",
                "status": persisted_run_status,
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
            await session.execute(
                select(Project.id).where(Project.id == project_id).with_for_update()
            )
            usage_values = await locked_usage_values(session)
            if usage_values is None:
                await session.rollback()
                return {"ok": True, "skipped": True, "reason": "run_fence_lost"}
            failed_run = await session.execute(
                update(AgentRun)
                .where(
                    AgentRun.id == run_id,
                    AgentRun.status == "running",
                    AgentRun.resume_generation == generation,
                )
                .values(
                    status="failed",
                    failure_stage="resume.worker",
                    error_message=str(exc)[:2000],
                    finished_at=failed_at,
                    last_event_at=failed_at,
                    **usage_values,
                )
            )
            if failed_run.rowcount and assistant_message_id is not None:
                await session.execute(
                    update(Message)
                    .where(Message.id == assistant_message_id)
                    .values(
                        status="failed",
                        content="后台恢复 Agent 失败，请重新发送指令。",
                        completed_at=failed_at,
                    )
                )
            await session.commit()
        return {"ok": False, "error": str(exc)[:2000]}
