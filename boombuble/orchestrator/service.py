"""Orchestrator: create jobs, seed DAG tasks, advance state machine."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from boombuble.db.models import (
    Artifact,
    Conversation,
    JobTask,
    JobTaskAttempt,
    Message,
    Project,
    ProjectMember,
    ProjectRun,
    VideoJob,
)
from boombuble.logging_setup import get_logger
from boombuble.orchestrator.dag import (
    TASK_TO_STATUS,
    agent_for_task,
    all_task_names,
    first_tasks,
    parallel_siblings,
    step_index_for,
)
from boombuble.schemas.api import CreateVideoJobRequest
from boombuble.schemas.enums import JobStatus, TaskName, TaskStatus
from boombuble.schemas.planning import (
    PLANNABLE_TASKS,
    VIDEO_INTENTS,
    default_general_workflow_plan,
    default_workflow_plan,
    normalize_workflow_plan,
)
from boombuble.schemas.product import ProductBrief

log = get_logger(__name__)
STALE_RUNNING_SECONDS = 120


def _utcnow() -> datetime:
    return datetime.now(UTC)


class OrchestratorService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_job(
        self,
        req: CreateVideoJobRequest,
        *,
        owner_user_id: uuid.UUID | None = None,
        actor_role: str = "user",
    ) -> VideoJob:
        product = (
            req.product.model_copy(deep=True)
            if req.product is not None
            else ProductBrief(
                product_id=f"agent_{uuid.uuid4().hex[:12]}",
                product_name="",
                platform="general",
                style="general",
                duration_sec=req.duration_sec or 20,
            )
        )
        if req.duration_sec is not None:
            product.duration_sec = req.duration_sec
        if req.style is not None:
            product.style = req.style
        if req.template_id:
            product.template_id = req.template_id
        if req.hook_type:
            product.hook_type = req.hook_type
        if req.image_model:
            product.image_model = req.image_model
        if req.video_model:
            product.video_model = req.video_model
        if req.platform:
            product.platform = req.platform
        elif req.product is None:
            product.platform = "general"

        from boombuble.config import get_settings
        from boombuble.pipeline_options import resolve_image_model, resolve_video_model
        from boombuble.provider_config import provider_runtime_snapshot
        from boombuble.templates import resolve_hook_type, resolve_template_id

        # Normalize template onto brief so all agents share one source of truth
        brief_dict = product.model_dump(mode="json")
        tid = resolve_template_id(brief_dict)
        htype = resolve_hook_type(brief_dict)
        product.template_id = tid
        product.hook_type = htype
        # Keep style in sync for older readers
        if not product.style or product.style == "ugc":
            product.style = tid
        img_model = resolve_image_model(product_brief=brief_dict)
        vid_model = resolve_video_model(product_brief=brief_dict)
        product.image_model = img_model
        product.video_model = vid_model
        work_mode = (req.work_mode or "agent").strip().lower()
        if work_mode not in ("agent", "pipeline", "free"):
            work_mode = "agent"

        extra = dict(product.extra or {})
        extra["template_id"] = tid
        extra["hook_type"] = htype
        extra["image_model"] = img_model
        extra["video_model"] = vid_model
        extra["work_mode"] = work_mode
        extra["agent_action"] = req.agent_action
        extra["agent_runtime"] = req.agent_runtime
        messages = []
        if req.agent_message and req.agent_message.strip():
            message = req.agent_message.strip()
            extra["agent_message"] = message
            messages = [{"role": "user", "content": message}]
        extra["agent_messages"] = messages
        product.extra = extra

        settings = get_settings()
        tts_enabled = (
            req.tts_enabled if req.tts_enabled is not None else settings.tts_enabled
        )
        # Agent jobs begin with planning; legacy free canvas remains an idle
        # workspace and fixed pipeline jobs retain the old behavior.
        initial_status = (
            JobStatus.READY.value
            if work_mode == "free" or req.agent_action or req.agent_runtime == "react"
            else JobStatus.CREATED.value
        )
        job_platform = product.platform or "general"
        project: Project | None = None
        project_created = False
        if req.project_id:
            try:
                project_id = uuid.UUID(req.project_id)
            except ValueError as exc:
                raise ValueError("invalid project_id") from exc
            project = await self.session.get(Project, project_id)
            if project is None:
                raise ValueError("project not found")
            if (
                owner_user_id is not None
                and actor_role != "admin"
                and project.owner_user_id != owner_user_id
            ):
                membership = await self.session.scalar(
                    select(ProjectMember).where(
                        ProjectMember.project_id == project.id,
                        ProjectMember.user_id == owner_user_id,
                        ProjectMember.status == "active",
                        ProjectMember.role.in_(("owner", "admin", "editor", "operator")),
                    )
                )
                if membership is None:
                    raise ValueError("project does not belong to current user")
        else:
            project = Project(
                id=uuid.uuid4(),
                owner_user_id=owner_user_id,
                name=(req.project_name or product.product_name or "未命名项目").strip()
                or "未命名项目",
                status="active",
            )
            project_created = True
            self.session.add(project)
            await self.session.flush()

        run = ProjectRun(
            project_id=project.id,
            triggered_by_user_id=owner_user_id,
            run_type=work_mode,
            status=initial_status.lower(),
            input_snapshot=product.model_dump(mode="json"),
            config_snapshot={
                "variant_count": req.variant_count,
                "tts_enabled": bool(tts_enabled),
                "image_model": img_model,
                "video_model": vid_model,
                "llm_provider": req.llm_provider,
                "llm_model": req.llm_model,
                "work_mode": work_mode,
                "providers": provider_runtime_snapshot(),
            },
        )
        self.session.add(run)
        await self.session.flush()
        if owner_user_id is not None and (
            project_created or project.owner_user_id == owner_user_id
        ):
            membership = await self.session.scalar(
                select(ProjectMember).where(
                    ProjectMember.project_id == project.id,
                    ProjectMember.user_id == owner_user_id,
                )
            )
            if membership is None:
                self.session.add(
                    ProjectMember(
                        project_id=project.id,
                        user_id=owner_user_id,
                        role="owner",
                        status="active",
                        joined_at=_utcnow(),
                    )
                )
        conversation = await self.session.scalar(
            select(Conversation).where(Conversation.project_id == project.id).limit(1)
        )
        if conversation is None:
            self.session.add(Conversation(project_id=project.id))
            await self.session.flush()

        job = VideoJob(
            id=uuid.uuid4(),
            project_id=project.id,
            run_id=run.id,
            product_id=product.product_id,
            platform=job_platform,
            style=product.style,
            duration_sec=product.duration_sec,
            variant_count=req.variant_count,
            status=initial_status,
            priority=req.priority,
            current_version=1,
            product_brief=product.model_dump(mode="json"),
            trace_id=str(uuid.uuid4()),
            meta={
                "variant_count": req.variant_count,
                "tts_enabled": bool(tts_enabled),
                "template_id": tid,
                "hook_type": htype,
                "image_model": img_model,
                "video_model": vid_model,
                "llm_provider": req.llm_provider,
                "llm_model": req.llm_model,
                "work_mode": work_mode,
                "agent_message": req.agent_message.strip() if req.agent_message else "",
                "agent_messages": messages,
                "agent_action": req.agent_action,
                "agent_runtime": req.agent_runtime,
                "agent_interaction": "direct" if req.agent_action else None,
                "agent_intent": "image_generation" if req.agent_action == "gen_image" else None,
                "workflow_plan": None,
                "free_graph": {"nodes": [], "edges": []} if work_mode == "free" else None,
                "pipeline": {
                    "tts_enabled": bool(tts_enabled),
                    "tts_optional": True,
                    "template_id": tid,
                    "hook_type": htype,
                    "image_model": img_model,
                    "video_model": vid_model,
                    "work_mode": work_mode,
                },
            },
        )
        self.session.add(job)
        await self.session.flush()
        job_id = job.id  # capture before commit expires attrs

        # Legacy fixed pipeline only: seed the full DAG as pending tasks.
        if work_mode == "pipeline":
            for name in all_task_names():
                self.session.add(
                    JobTask(
                        job_id=job_id,
                        task_name=name.value,
                        agent_name=agent_for_task(name),
                        status=TaskStatus.PENDING.value,
                        version=1,
                        input_json={},
                        output_json={},
                    )
                )
        elif (
            work_mode == "agent"
            and not req.agent_action
            and req.agent_runtime == "planner"
        ):
            self.session.add(
                JobTask(
                    job_id=job_id,
                    task_name=TaskName.PLAN_WORKFLOW.value,
                    agent_name=agent_for_task(TaskName.PLAN_WORKFLOW),
                    status=TaskStatus.PENDING.value,
                    version=1,
                    input_json={},
                    output_json={},
                )
            )
        await self.session.commit()
        reloaded = await self.get_job(job_id, with_details=False)
        assert reloaded is not None
        log.info(
            "job_created",
            job_id=str(job_id),
            product_id=reloaded.product_id,
            trace_id=reloaded.trace_id,
            work_mode=work_mode,
        )
        return reloaded

    async def append_agent_message(
        self, job_id: uuid.UUID, message: str
    ) -> tuple[VideoJob, int]:
        """Start a new Planner turn while preserving the conversation history."""

        job = await self.get_job(job_id, with_details=False)
        if job is None:
            raise ValueError(f"job not found: {job_id}")
        content = message.strip()
        if not content:
            raise ValueError("agent message cannot be empty")

        meta = dict(job.meta or {})
        history = list(meta.get("agent_messages") or [])
        history.append({"role": "user", "content": content})
        history = history[-20:]
        conversation = await self.session.scalar(
            select(Conversation).where(Conversation.project_id == job.project_id).limit(1)
        )
        if conversation is None:
            conversation = Conversation(project_id=job.project_id)
            self.session.add(conversation)
            await self.session.flush()
        sequence = int(
            await self.session.scalar(
                select(func.coalesce(func.max(Message.sequence), -1)).where(
                    Message.conversation_id == conversation.id
                )
            )
            or -1
        ) + 1
        self.session.add(
            Message(
                conversation_id=conversation.id,
                role="user",
                content=content,
                sequence=sequence,
                status="completed",
                completed_at=_utcnow(),
            )
        )
        combined = "\n".join(
            str(item.get("content") or "")
            for item in history
            if isinstance(item, dict) and item.get("content")
        )
        brief = dict(job.product_brief or {})
        extra = dict(brief.get("extra") or {})
        extra["agent_message"] = combined
        extra["agent_messages"] = history
        job.product_brief = {**brief, "extra": extra}
        job.current_version += 1
        version = job.current_version
        job.status = JobStatus.CREATED.value
        job.error_message = None
        job.meta = {
            **meta,
            "agent_message": combined,
            "agent_messages": history,
            "workflow_plan": None,
            "agent_questions": [],
            "agent_question_options": [],
            "agent_goal": "",
        }
        self.session.add(
            JobTask(
                job_id=job.id,
                task_name=TaskName.PLAN_WORKFLOW.value,
                agent_name=agent_for_task(TaskName.PLAN_WORKFLOW),
                status=TaskStatus.PENDING.value,
                version=version,
                input_json={},
                output_json={},
            )
        )
        await self.session.commit()
        reloaded = await self.get_job(job_id, with_details=False)
        assert reloaded is not None
        return reloaded, version

    async def get_job(self, job_id: uuid.UUID, *, with_details: bool = True) -> VideoJob | None:
        stmt = select(VideoJob).where(VideoJob.id == job_id)
        if with_details:
            stmt = stmt.options(
                selectinload(VideoJob.tasks),
                selectinload(VideoJob.artifacts),
            )
        stmt = stmt.options(selectinload(VideoJob.project))
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_artifacts(self, job_id: uuid.UUID) -> list[Artifact]:
        stmt = select(Artifact).where(Artifact.job_id == job_id).order_by(Artifact.created_at)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_jobs(self, *, limit: int = 50, offset: int = 0) -> list[VideoJob]:
        stmt = (
            select(VideoJob)
            .order_by(VideoJob.updated_at.desc())
            .offset(max(0, offset))
            .limit(max(1, min(limit, 200)))
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def count_jobs(self) -> int:
        from sqlalchemy import func as sa_func

        result = await self.session.execute(select(sa_func.count()).select_from(VideoJob))
        return int(result.scalar_one() or 0)

    async def enqueue_start(self, job_id: uuid.UUID) -> list[TaskName]:
        """Move job out of CREATED and return first runnable tasks."""
        job = await self.get_job(job_id)
        if job is None:
            raise ValueError(f"job not found: {job_id}")
        if job.status != JobStatus.CREATED.value:
            return []

        if (job.meta or {}).get("work_mode") == "agent":
            starters = [TaskName.PLAN_WORKFLOW]
        else:
            starters = first_tasks()
        job.status = TASK_TO_STATUS[starters[0]].value
        job.updated_at = _utcnow()
        await self.session.commit()
        return starters

    async def mark_task_running(
        self, job_id: uuid.UUID, task_name: TaskName, version: int | None = None
    ) -> JobTask:
        task_stmt = (
            select(JobTask)
            .where(
                JobTask.job_id == job_id,
                JobTask.task_name == task_name.value,
            )
            .with_for_update()
        )
        if version is not None:
            task_stmt = task_stmt.where(JobTask.version == version)
        else:
            task_stmt = task_stmt.order_by(JobTask.version.desc())
        task = (await self.session.execute(task_stmt)).scalars().first()
        if task is None:
            raise ValueError(f"task not found: {job_id} {task_name}")
        if task.status == TaskStatus.SUCCESS.value:
            return task
        if task.status == TaskStatus.RUNNING.value:
            raise ValueError(f"task already claimed: {job_id} {task_name} v{task.version}")
        if task.status not in (TaskStatus.PENDING.value, TaskStatus.FAILED.value):
            raise ValueError(f"task is not runnable: {job_id} {task_name} {task.status}")
        token = uuid.uuid4().hex
        attempt_no = int(
            await self.session.scalar(
                select(func.coalesce(func.max(JobTaskAttempt.attempt_no), 0)).where(
                    JobTaskAttempt.task_id == task.id
                )
            )
            or 0
        ) + 1
        task.status = TaskStatus.RUNNING.value
        task.started_at = _utcnow()
        task.error_message = None
        task.lease_token = token
        self.session.add(
            JobTaskAttempt(
                task_id=task.id,
                attempt_no=attempt_no,
                status="running",
                lease_expires_at=_utcnow() + timedelta(seconds=STALE_RUNNING_SECONDS),
                heartbeat_at=_utcnow(),
            )
        )
        # Avoid selectinload of all tasks (stales sibling rows in identity map).
        job = await self.get_job(job_id, with_details=False)
        if job:
            job.status = TASK_TO_STATUS[task_name].value
            job.updated_at = _utcnow()
        await self.session.commit()
        await self.session.refresh(task)
        return task

    @staticmethod
    def _assert_lease(task: JobTask, lease_token: str | None) -> None:
        if not task.lease_token or not lease_token or task.lease_token != lease_token:
            raise ValueError(f"task lease lost: {task.id}")

    async def _finish_attempt(
        self,
        task: JobTask,
        *,
        status: str,
        error: str | None = None,
    ) -> None:
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(
                JobTaskAttempt.task_id == task.id,
                JobTaskAttempt.status == "running",
            )
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is not None:
            attempt.status = status
            attempt.finished_at = _utcnow()
            attempt.heartbeat_at = _utcnow()
            attempt.lease_expires_at = None
            attempt.error_message = error

    async def heartbeat_task(
        self,
        task_id: uuid.UUID,
        lease_token: str,
        *,
        lease_seconds: int = STALE_RUNNING_SECONDS,
    ) -> bool:
        """Extend a worker lease only while the same worker still owns it."""

        task = await self.session.scalar(
            select(JobTask).where(
                JobTask.id == task_id,
                JobTask.status == TaskStatus.RUNNING.value,
                JobTask.lease_token == lease_token,
            )
        )
        if task is None:
            return False
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(
                JobTaskAttempt.task_id == task.id,
                JobTaskAttempt.status == "running",
            )
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is None:
            return False
        now = _utcnow()
        attempt.heartbeat_at = now
        attempt.lease_expires_at = now + timedelta(seconds=lease_seconds)
        await self.session.commit()
        return True

    async def release_expired_task(self, task_id: uuid.UUID) -> bool:
        """Return an expired running task to pending for safe redelivery."""

        task = await self.session.scalar(
            select(JobTask).where(JobTask.id == task_id).with_for_update()
        )
        if task is None or task.status != TaskStatus.RUNNING.value:
            return False
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(
                JobTaskAttempt.task_id == task.id,
                JobTaskAttempt.status == "running",
            )
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        now = _utcnow()
        expired = (
            attempt is not None
            and attempt.lease_expires_at is not None
            and attempt.lease_expires_at <= now
        ) or (
            attempt is None
            and task.started_at is not None
            and task.started_at < now - timedelta(seconds=STALE_RUNNING_SECONDS)
        )
        if not expired:
            return False
        await self._finish_attempt(task, status="expired", error="worker lease expired")
        task.status = TaskStatus.PENDING.value
        task.lease_token = None
        task.error_message = "worker lease expired; requeued"
        task.started_at = None
        return True

    async def mark_task_success(
        self,
        job_id: uuid.UUID,
        task_name: TaskName,
        output: dict[str, Any] | None = None,
        version: int | None = None,
        lease_token: str | None = None,
    ) -> list[TaskName]:
        """Mark task success; return next tasks to enqueue (empty if waiting on siblings).

        Locks the job row so parallel sibling completions cannot both miss advancement.
        """
        from boombuble.orchestrator.dag import DAG_STEPS, expand_step

        # Serialize parallel completions on the same job
        lock_stmt = select(VideoJob).where(VideoJob.id == job_id).with_for_update()
        locked = (await self.session.execute(lock_stmt)).scalar_one_or_none()
        if locked is None:
            raise ValueError(f"job not found: {job_id}")

        task = await self._get_task(job_id, task_name, version)
        self._assert_lease(task, lease_token)
        task.status = TaskStatus.SUCCESS.value
        task.lease_token = None
        task.ended_at = _utcnow()
        task.output_json = output or {}
        await self._finish_attempt(task, status="success")
        await self.session.flush()

        if task_name == TaskName.PLAN_WORKFLOW:
            tts_enabled = bool((locked.meta or {}).get("tts_enabled"))
            variant_count = int((locked.meta or {}).get("variant_count") or 1)
            try:
                plan = normalize_workflow_plan(
                    (output or {}).get("plan") or {},
                    tts_enabled=tts_enabled,
                    variant_count=variant_count,
                )
            except Exception:  # noqa: BLE001
                proposed = (output or {}).get("plan") or {}
                if isinstance(proposed, dict) and proposed.get("intent_type") in VIDEO_INTENTS:
                    plan = default_workflow_plan(
                        tts_enabled=tts_enabled,
                        variant_count=variant_count,
                    )
                else:
                    plan = default_general_workflow_plan(
                        str((locked.meta or {}).get("agent_message") or "")[:160]
                    )
            plan_json = plan.model_dump(mode="json")
            locked.meta = {
                **(locked.meta or {}),
                "workflow_plan": plan_json,
                "planner": (output or {}).get("planner") or "llm",
                "agent_intent": plan.intent_type,
                "agent_interaction": plan.interaction_mode,
                "agent_goal": plan.goal_summary,
                "agent_questions": plan.clarifying_questions,
                "agent_question_options": plan.clarifying_options,
                "agent_needs_input": plan.needs_input,
                "agent_response": (output or {}).get("message") or "",
            }
            if plan.needs_input:
                locked.status = JobStatus.PLANNING.value
                locked.updated_at = _utcnow()
                await self.session.commit()
                return []

            executable = {task.value for task in PLANNABLE_TASKS}
            for node in plan.nodes:
                if node.task_name not in executable:
                    continue
                self.session.add(
                    JobTask(
                        job_id=job_id,
                        task_name=node.task_name,
                        agent_name=agent_for_task(TaskName(node.task_name)),
                        status=TaskStatus.PENDING.value,
                        version=task.version,
                        input_json={"depends_on": node.depends_on},
                        output_json={},
                    )
                )
            await self.session.flush()
            return await self._advance_planned_job(locked, job_id, task.version)

        if (locked.meta or {}).get("workflow_plan"):
            return await self._advance_planned_job(locked, job_id, task.version)

        siblings = parallel_siblings(task_name)
        if not await self._all_success(job_id, siblings, task.version):
            await self.session.commit()
            return []

        idx = step_index_for(task_name)
        if idx + 1 >= len(DAG_STEPS):
            locked.status = JobStatus.READY.value
            locked.updated_at = _utcnow()
            await self.session.commit()
            return []

        nxt = expand_step(DAG_STEPS[idx + 1])
        # Reflect next stage status immediately when leaving a parallel group
        locked.status = TASK_TO_STATUS[nxt[0]].value
        locked.updated_at = _utcnow()
        await self.session.commit()
        return nxt

    async def _advance_planned_job(
        self, job: VideoJob, job_id: uuid.UUID, version: int
    ) -> list[TaskName]:
        """Return planned nodes whose dependencies are now satisfied."""

        from sqlalchemy import select

        stmt = (
            select(JobTask)
            .where(JobTask.job_id == job_id, JobTask.version == version)
            .execution_options(populate_existing=True)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        by_name = {row.task_name: row for row in rows}
        plan = (job.meta or {}).get("workflow_plan") or {}
        nodes = plan.get("nodes") if isinstance(plan, dict) else None
        nodes = nodes if isinstance(nodes, list) else []

        ready: list[TaskName] = []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            name = str(node.get("task_name") or "")
            row = by_name.get(name)
            if row is None or row.status != TaskStatus.PENDING.value:
                continue
            deps = [str(dep) for dep in (node.get("depends_on") or [])]
            # Dependencies without a JobTask (concept steps / expanded drama
            # breakdown nodes) are treated as satisfied — they carry data but
            # have no worker, so they must not block the executable chain.
            if all(
                (not by_name.get(dep))
                or by_name[dep].status == TaskStatus.SUCCESS.value
                for dep in deps
            ):
                ready.append(TaskName(name))

        pending_or_running = [
            row
            for row in rows
            if row.status in (TaskStatus.PENDING.value, TaskStatus.RUNNING.value)
        ]
        if not pending_or_running:
            has_plannable_task = any(
                row.task_name in {task.value for task in PLANNABLE_TASKS} for row in rows
            )
            job.status = (
                JobStatus.PLANNED.value
                if not has_plannable_task
                else JobStatus.READY.value
            )
            job.updated_at = _utcnow()
            await self.session.commit()
            return []

        if ready:
            job.status = TASK_TO_STATUS[ready[0]].value
        job.updated_at = _utcnow()
        await self.session.commit()
        return ready

    async def mark_task_failed(
        self,
        job_id: uuid.UUID,
        task_name: TaskName,
        error: str,
        *,
        retryable: bool = True,
        version: int | None = None,
        lease_token: str | None = None,
    ) -> None:
        task = await self._get_task(job_id, task_name, version)
        self._assert_lease(task, lease_token)
        task.status = TaskStatus.FAILED.value
        task.lease_token = None
        task.ended_at = _utcnow()
        task.error_message = error
        task.retry_count = (task.retry_count or 0) + 1
        await self._finish_attempt(task, status="failed", error=error)

        job = await self.get_job(job_id)
        if job:
            job.status = (
                JobStatus.FAILED_RETRYABLE.value
                if retryable
                else JobStatus.FAILED_MANUAL_REVIEW.value
            )
            job.error_message = error
            job.updated_at = _utcnow()
        await self.session.commit()
        log.error(
            "task_failed",
            job_id=str(job_id),
            task=task_name.value,
            error=error,
            retryable=retryable,
        )

    async def prepare_rerun(
        self,
        job_id: uuid.UUID,
        *,
        script: dict[str, Any] | None = None,
        from_status: JobStatus | None = None,
        note: str | None = None,
        image_prompt: str | None = None,
        image_prompts: dict[str, str] | None = None,
        video_prompt: str | None = None,
        video_prompts: dict[str, str] | None = None,
    ) -> VideoJob:
        """Bump version, reset downstream tasks, optionally inject edited script/prompts."""
        job = await self.get_job(job_id)
        if job is None:
            raise ValueError(f"job not found: {job_id}")

        new_version = job.current_version + 1
        job.current_version = new_version
        job.error_message = None
        meta = {
            **(job.meta or {}),
            "rerun_note": note,
            "rerun_from": from_status.value if from_status else None,
        }
        # Prompt overrides consumed by process_assets / compose_video
        if image_prompt is not None:
            meta["image_prompt"] = image_prompt
        if image_prompts:
            meta["image_prompts"] = image_prompts
        if video_prompt is not None:
            meta["video_prompt"] = video_prompt
        if video_prompts:
            meta["video_prompts"] = video_prompts
        # Clear stale overrides when not provided on this rerun
        if image_prompt is None and not image_prompts:
            meta.pop("image_prompt", None)
            meta.pop("image_prompts", None)
        if video_prompt is None and not video_prompts:
            meta.pop("video_prompt", None)
            meta.pop("video_prompts", None)
        job.meta = meta

        # Which tasks to re-seed as pending
        restart_names = self._tasks_from_status(
            from_status or JobStatus.SCRIPTING,
            job_meta=job.meta or {},
        )
        for name in all_task_names():
            if name not in restart_names:
                continue
            self.session.add(
                JobTask(
                    job_id=job.id,
                    task_name=name.value,
                    agent_name=agent_for_task(name),
                    status=TaskStatus.PENDING.value,
                    version=new_version,
                    input_json=(
                        {"injected_script": script}
                        if script and name == TaskName.GENERATE_SCRIPT
                        else {}
                    ),
                    output_json={},
                )
            )

        if script:
            job.meta = {**(job.meta or {}), "injected_script": script}

        # Set status to first restarted stage
        first = restart_names[0]
        job.status = TASK_TO_STATUS[first].value
        job.updated_at = _utcnow()
        new_version = job.current_version
        await self.session.commit()
        reloaded = await self.get_job(job_id, with_details=False)
        assert reloaded is not None
        return reloaded

    def _tasks_from_status(
        self, status: JobStatus, *, job_meta: dict[str, Any] | None = None
    ) -> list[TaskName]:
        """Return task names from a logical stage onward."""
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
        start = mapping.get(status, TaskName.GENERATE_SCRIPT)

        # Agent jobs keep their validated plan in metadata. Re-run only the
        # planned capabilities from the requested logical stage onward; do not
        # silently reintroduce optional legacy nodes.
        plan = (job_meta or {}).get("workflow_plan")
        if isinstance(plan, dict) and isinstance(plan.get("nodes"), list):
            planned_names = [
                TaskName(str(node["task_name"]))
                for node in plan["nodes"]
                if isinstance(node, dict) and node.get("task_name")
            ]
            canonical = {name: i for i, name in enumerate(all_task_names())}
            start_index = canonical.get(start, 0)
            return [
                name
                for name in planned_names
                if canonical.get(name, start_index) >= start_index
            ]

        start_idx = step_index_for(start)
        from boombuble.orchestrator.dag import DAG_STEPS, expand_step

        names: list[TaskName] = []
        for step in DAG_STEPS[start_idx:]:
            names.extend(expand_step(step))
        return names

    async def _get_task(
        self, job_id: uuid.UUID, task_name: TaskName, version: int | None
    ) -> JobTask:
        stmt = (
            select(JobTask)
            .where(
                JobTask.job_id == job_id,
                JobTask.task_name == task_name.value,
            )
            .execution_options(populate_existing=True)
        )
        if version is not None:
            stmt = stmt.where(JobTask.version == version)
        else:
            stmt = stmt.order_by(JobTask.version.desc())
        result = await self.session.execute(stmt)
        task = result.scalars().first()
        if task is None:
            raise ValueError(f"task not found: {job_id} {task_name}")
        return task

    async def _all_success(
        self, job_id: uuid.UUID, names: list[TaskName], version: int
    ) -> bool:
        # Single query avoids N+1 and forces DB-fresh status for siblings.
        name_values = [n.value for n in names]
        stmt = (
            select(JobTask)
            .where(
                JobTask.job_id == job_id,
                JobTask.task_name.in_(name_values),
                JobTask.version == version,
            )
            .execution_options(populate_existing=True)
        )
        result = await self.session.execute(stmt)
        tasks = list(result.scalars().all())
        if len(tasks) < len(names):
            return False
        return all(t.status == TaskStatus.SUCCESS.value for t in tasks)
