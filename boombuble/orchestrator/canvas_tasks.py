"""Durable server-owned execution tasks for manual and Agent canvas work."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from boombuble.agents.run_lifecycle import (
    link_agent_run_task,
    schedule_agent_resumes_for_task,
)
from boombuble.assets import register_artifact_asset
from boombuble.config import get_settings
from boombuble.db.models import Artifact, JobTask, JobTaskAttempt, Project, VideoJob
from boombuble.media.visual_style import looks_like_character_reference
from boombuble.orchestrator.canvas import CanvasService
from boombuble.orchestrator.canvas_runtime import append_run_history
from boombuble.orchestrator.node_execution import NodeExecutionRequest, NodeExecutionResult
from boombuble.orchestrator.run_snapshot import build_run_snapshot
from boombuble.outbox import record_canvas_dispatch
from boombuble.schemas.enums import TaskStatus

CANVAS_TERMINAL = {
    TaskStatus.SUCCESS.value,
    TaskStatus.FAILED.value,
    TaskStatus.CANCELLED.value,
    TaskStatus.CACHED.value,
    TaskStatus.SKIPPED.value,
}
CANVAS_SUCCESS = {
    TaskStatus.SUCCESS.value,
    TaskStatus.CACHED.value,
    TaskStatus.SKIPPED.value,
}
CANVAS_LEASE_SECONDS = 120
NON_EXECUTABLE_CANVAS_KINDS = {"image_asset", "video_asset"}


def _utcnow() -> datetime:
    return datetime.now(UTC)


def canvas_task_out(task: JobTask) -> dict[str, Any]:
    attempts = sorted(task.__dict__.get("attempts", []) or [], key=lambda item: item.attempt_no)
    input_json = getattr(task, "input_json", {})
    snapshot = (input_json or {}).get("snapshot") if isinstance(input_json, dict) else None
    provider_snapshot = dict((snapshot or {}).get("provider") or {})
    output_json = dict(task.output_json or {})
    duration_ms = None
    if task.started_at and task.ended_at:
        duration_ms = max(0, int((task.ended_at - task.started_at).total_seconds() * 1000))
    return {
        "id": str(task.id),
        "source": task.source,
        "node_id": task.node_id or "",
        "kind": task.kind or "",
        "batch_id": str(task.batch_id) if task.batch_id else None,
        "batch_sequence": int(task.batch_sequence or 0),
        "run_scope": task.run_scope or "selected",
        "status": task.status,
        "progress": int(task.progress or 0),
        "stage": task.stage,
        "created_at": task.created_at,
        "started_at": task.started_at,
        "finished_at": task.ended_at,
        "cancel_requested_at": task.cancel_requested_at,
        "cancellation_mode": task.cancellation_mode,
        "cancellable": task.status in {TaskStatus.PENDING.value, TaskStatus.RUNNING.value},
        "retryable": bool(
            output_json.get(
                "retryable",
                task.status in {TaskStatus.FAILED.value, TaskStatus.CANCELLED.value},
            )
        ),
        "retry_of_task_id": str(task.retry_of_task_id) if task.retry_of_task_id else None,
        "error": task.error_message,
        "input_fingerprint": (snapshot or {}).get("input_fingerprint")
        or (input_json or {}).get("input_fingerprint"),
        "provider": provider_snapshot.get("name"),
        "model": provider_snapshot.get("model"),
        "config_version": int(provider_snapshot.get("config_version") or 0),
        "input_snapshot": dict(snapshot or {}),
        "duration_ms": duration_ms,
        "cost_cny": output_json.get("cost_cny"),
        "error_code": output_json.get("error_code"),
        "error_category": output_json.get("error_category"),
        "user_message": output_json.get("user_message"),
        "provider_request_id": output_json.get("provider_request_id"),
        "output": output_json,
        "attempts": [
            {
                "attempt_no": attempt.attempt_no,
                "status": attempt.status,
                "worker_id": attempt.worker_id,
                "started_at": attempt.started_at,
                "finished_at": attempt.finished_at,
                "error": attempt.error_message,
            }
            for attempt in attempts
        ],
    }


class CanvasTaskService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _locked_job(self, job_id: uuid.UUID) -> VideoJob:
        project_id = await self.session.scalar(
            select(VideoJob.project_id).where(VideoJob.id == job_id)
        )
        if project_id is None:
            raise LookupError("job not found")
        await self.session.execute(
            select(Project.id).where(Project.id == project_id).with_for_update()
        )
        job = await self.session.scalar(
            select(VideoJob).where(VideoJob.id == job_id).with_for_update()
        )
        if job is None:
            raise LookupError("job not found")
        if ((job.meta or {}).get("work_mode") or "pipeline") not in {"free", "agent"}:
            raise ValueError("job is not canvas mode")
        return job

    async def list(self, job_id: uuid.UUID) -> list[JobTask]:
        return list(
            (
                await self.session.scalars(
                    select(JobTask)
                    .where(JobTask.job_id == job_id, JobTask.source.in_(["manual", "agent"]))
                    .options(selectinload(JobTask.attempts))
                    .order_by(JobTask.queued_at.desc(), JobTask.batch_sequence)
                )
            ).all()
        )

    async def restore_result(self, job_id: uuid.UUID, task_id: uuid.UUID) -> dict[str, Any]:
        """Restore a terminal task's durable node result without invoking a provider."""

        task = await self.get(job_id, task_id, lock=True)
        if task.status not in {TaskStatus.SUCCESS.value, TaskStatus.CACHED.value}:
            raise ValueError("canvas task has no restorable result")
        stored_patch = dict((task.output_json or {}).get("node_patch") or {})
        if not stored_patch or str(stored_patch.get("id") or "") != str(task.node_id or ""):
            raise ValueError("canvas task result is unavailable")
        canvas = CanvasService(self.session)
        graph = await canvas.get_graph(job_id)
        current = next(
            (
                node
                for node in graph.get("nodes") or []
                if str(node.get("id") or "") == str(task.node_id or "")
            ),
            None,
        )
        if current is None:
            raise LookupError("canvas node not found")
        runtime_fields = {
            "status",
            "message",
            "artifactIds",
            "previewUrl",
            "previewKind",
            "outputUri",
            "remoteUrl",
            "variants",
            "selectedVariantId",
            "content",
            "inputFingerprint",
            "provider",
            "model",
            "configVersion",
        }
        patch = {key: value for key, value in stored_patch.items() if key in runtime_fields}
        history_by_id: dict[str, dict[str, Any]] = {}
        for record in [
            *list(current.get("runHistory") or []),
            *list(stored_patch.get("runHistory") or []),
        ]:
            if isinstance(record, dict) and record.get("id"):
                history_by_id.setdefault(str(record["id"]), record)
        patch.update(
            {
                "id": str(task.node_id),
                "kind": str(task.kind),
                "status": TaskStatus.SUCCESS.value,
                "cacheHit": False,
                "restoredFromTaskId": str(task.id),
                "message": "已恢复历史结果",
                "runHistory": list(history_by_id.values()),
            }
        )
        await canvas.upsert_node(job_id, patch, reason="history_restore")
        await self.session.commit()
        return patch

    async def rerun_from_history(
        self,
        job_id: uuid.UUID,
        task_id: uuid.UUID,
        *,
        client_request_id: str,
        created_by_user_id: uuid.UUID | None,
    ) -> JobTask:
        """Create a new immutable task from an old execution snapshot."""

        original = await self.get(job_id, task_id, lock=True)
        existing = await self.session.scalar(
            select(JobTask).where(
                JobTask.job_id == job_id,
                JobTask.client_request_id == client_request_id,
                JobTask.batch_sequence == 0,
            )
        )
        if existing is not None:
            return existing
        request_data = {
            key: value
            for key, value in dict(original.input_json or {}).items()
            if key not in {"force", "snapshot", "input_fingerprint"}
        }
        request = NodeExecutionRequest.model_validate(request_data)
        job = await self._locked_job(job_id)
        _batch, tasks = await self.enqueue_requests(
            job,
            [request],
            scope="history",
            force=True,
            client_request_id=client_request_id,
            created_by_user_id=created_by_user_id,
            source=original.source,
            retry_of_task_id=original.id,
        )
        return tasks[0]

    async def get(self, job_id: uuid.UUID, task_id: uuid.UUID, *, lock: bool = False) -> JobTask:
        stmt = (
            select(JobTask)
            .where(
                JobTask.id == task_id,
                JobTask.job_id == job_id,
                JobTask.source.in_(["manual", "agent"]),
            )
            .options(selectinload(JobTask.attempts))
        )
        if lock:
            stmt = stmt.with_for_update()
        task = await self.session.scalar(stmt)
        if task is None:
            raise LookupError("canvas task not found")
        return task

    @staticmethod
    def request_from_node(
        *, job: VideoJob, graph: dict[str, Any], node: dict[str, Any]
    ) -> NodeExecutionRequest:
        node_id = str(node.get("id") or "")
        kind = str(node.get("kind") or "text")
        if kind in NON_EXECUTABLE_CANVAS_KINDS:
            raise ValueError("素材节点仅作为输入或输出，不能直接运行")
        incoming_edges = [
            edge for edge in graph.get("edges") or [] if str(edge.get("to") or "") == node_id
        ]
        parents = {str(edge.get("from") or "") for edge in incoming_edges}
        parent_uris: list[str] = []
        parent_artifact_ids: list[str] = []
        parent_texts: list[str] = []
        input_media: list[dict[str, Any]] = []
        for candidate in graph.get("nodes") or []:
            if str(candidate.get("id") or "") not in parents:
                continue
            selected_variant = next(
                (
                    variant
                    for variant in candidate.get("variants") or []
                    if str(variant.get("id") or "") == str(candidate.get("selectedVariantId") or "")
                ),
                None,
            )
            uri = (
                (selected_variant or {}).get("outputUri")
                or (selected_variant or {}).get("remoteUrl")
                or candidate.get("outputUri")
                or candidate.get("remoteUrl")
            )
            if uri and str(uri) not in parent_uris:
                parent_uris.append(str(uri))
            if uri:
                edge = next(
                    (
                        item
                        for item in incoming_edges
                        if str(item.get("from") or "") == str(candidate.get("id") or "")
                    ),
                    {},
                )
                input_media.append(
                    {
                        "uri": str(uri),
                        "port": str(edge.get("toPort") or edge.get("to_port") or "input"),
                        "kind": str(candidate.get("kind") or ""),
                        "node_id": str(candidate.get("id") or ""),
                    }
                )
            artifact_id = (selected_variant or {}).get("artifactId")
            if artifact_id:
                parent_artifact_ids.append(str(artifact_id))
            else:
                parent_artifact_ids.extend(
                    str(item) for item in candidate.get("artifactIds") or [] if item
                )
            content = candidate.get("content")
            if content:
                parent_texts.append(str(content))
        for uri in node.get("referenceUris") or []:
            if uri and str(uri) not in parent_uris:
                parent_uris.append(str(uri))
        prompt = str(node.get("prompt") or "")
        if not prompt and parent_texts and kind != "text":
            prompt = parent_texts[0]
        meta = dict(job.meta or {})
        character_parent_count = sum(
            1
            for candidate in graph.get("nodes") or []
            if str(candidate.get("id") or "") in parents
            and candidate.get("kind") == "gen_image"
            and (
                candidate.get("referenceRole") == "character"
                or looks_like_character_reference(candidate.get("title"), candidate.get("prompt"))
            )
        )
        video_mode = node.get("videoMode")
        if (
            kind == "gen_video"
            and character_parent_count >= 2
            and video_mode
            in {
                None,
                "",
                "first_frame",
            }
        ):
            video_mode = "reference"
        operation_config = dict(node.get("operationConfig") or {})
        if kind == "timeline" and node.get("aspectRatio"):
            operation_config["aspect_ratio"] = str(node["aspectRatio"])
        for source_key, target_key in (
            ("bgmVolume", "bgm_volume"),
            ("burnSubtitles", "burn_subtitles"),
            ("targetDurationSec", "target_duration_sec"),
            ("scaleFactor", "scale_factor"),
            ("expandPixels", "expand_pixels"),
            ("fillMode", "fill_mode"),
            ("backgroundThreshold", "background_threshold"),
            ("repairRadius", "repair_radius"),
        ):
            if node.get(source_key) is not None:
                operation_config[target_key] = node[source_key]
        clip_order = [str(item) for item in operation_config.get("clip_order") or []]
        if clip_order:
            position = {node_id: index for index, node_id in enumerate(clip_order)}
            original = {id(item): index for index, item in enumerate(input_media)}
            input_media.sort(
                key=lambda item: (
                    0 if item.get("port") == "video" else 1,
                    position.get(str(item.get("node_id") or ""), len(position)),
                    original[id(item)],
                )
            )
        return NodeExecutionRequest(
            job_id=str(job.id),
            version=int(job.current_version or 1),
            node_id=node_id,
            kind=kind,
            prompt=prompt,
            content=(str(node.get("content") or prompt) if kind in {"text", "subtitle"} else None),
            parent_uris=parent_uris,
            parent_artifact_ids=sorted(set(parent_artifact_ids)),
            reference_uris=sorted({str(uri) for uri in node.get("referenceUris") or [] if uri}),
            input_media=input_media,
            operation_config=operation_config,
            product_brief=dict(job.product_brief or {}),
            model=node.get("model")
            or (
                meta.get("image_model")
                if kind == "gen_image"
                else meta.get("video_model")
                if kind == "gen_video"
                else None
            ),
            provider=(
                node.get("provider")
                if kind
                in {"tts", "remove_background", "outpaint", "upscale", "inpaint"}
                else node.get("modelProvider")
            ),
            voice=node.get("voice"),
            duration_sec=node.get("durationSec"),
            aspect_ratio=node.get("aspectRatio"),
            image_size=node.get("imageSize"),
            video_resolution=node.get("videoResolution"),
            video_mode=video_mode,
            style_lock=node.get("styleLock") or graph.get("styleLock"),
            required_reference_count=character_parent_count,
            camera_control=node.get("cameraControl"),
            variant_count=int(node.get("variantCount") or 1),
        )

    async def enqueue_nodes(
        self,
        job_id: uuid.UUID,
        node_ids: list[str],
        *,
        scope: str,
        force: bool,
        client_request_id: str,
        created_by_user_id: uuid.UUID | None,
        source: str = "manual",
    ) -> tuple[uuid.UUID, list[JobTask]]:
        job = await self._locked_job(job_id)
        existing = list(
            (
                await self.session.scalars(
                    select(JobTask)
                    .where(
                        JobTask.job_id == job_id,
                        JobTask.client_request_id == client_request_id,
                    )
                    .options(selectinload(JobTask.attempts))
                    .order_by(JobTask.batch_sequence)
                )
            ).all()
        )
        if existing:
            return existing[0].batch_id, existing
        graph = await CanvasService(self.session).get_graph(job_id)
        by_id = {str(node.get("id") or ""): node for node in graph.get("nodes") or []}
        missing = [node_id for node_id in node_ids if node_id not in by_id]
        if missing:
            raise ValueError(f"canvas nodes not found: {', '.join(missing)}")
        source_nodes = [
            node_id
            for node_id in node_ids
            if str(by_id[node_id].get("kind") or "") in NON_EXECUTABLE_CANVAS_KINDS
        ]
        if source_nodes:
            raise ValueError(
                "素材节点仅作为输入或输出，不能直接运行："
                + ", ".join(source_nodes)
            )
        requests = [
            self.request_from_node(job=job, graph=graph, node=by_id[node_id])
            for node_id in node_ids
        ]
        return await self.enqueue_requests(
            job,
            requests,
            scope=scope,
            force=force,
            client_request_id=client_request_id,
            created_by_user_id=created_by_user_id,
            source=source,
        )

    async def enqueue_explicit(
        self,
        job_id: uuid.UUID,
        request: NodeExecutionRequest,
        *,
        force: bool,
        client_request_id: str,
        created_by_user_id: uuid.UUID | None,
        source: str,
        agent_run_id: uuid.UUID | None = None,
    ) -> JobTask:
        job = await self._locked_job(job_id)
        existing = await self.session.scalar(
            select(JobTask).where(
                JobTask.job_id == job_id,
                JobTask.client_request_id == client_request_id,
                JobTask.batch_sequence == 0,
            )
        )
        if existing is not None:
            return existing
        _batch, tasks = await self.enqueue_requests(
            job,
            [request],
            scope="selected",
            force=force,
            client_request_id=client_request_id,
            created_by_user_id=created_by_user_id,
            source=source,
            agent_run_id=agent_run_id,
        )
        return tasks[0]

    async def enqueue_requests(
        self,
        job: VideoJob,
        requests: list[NodeExecutionRequest],
        *,
        scope: str,
        force: bool,
        client_request_id: str,
        created_by_user_id: uuid.UUID | None,
        source: str,
        retry_of_task_id: uuid.UUID | None = None,
        agent_run_id: uuid.UUID | None = None,
    ) -> tuple[uuid.UUID, list[JobTask]]:
        batch_id = uuid.uuid4()
        tasks: list[JobTask] = []
        now = _utcnow()
        reusable_by_fingerprint: dict[str, JobTask] = {}
        if not force:
            candidates = list(
                (
                    await self.session.scalars(
                        select(JobTask)
                        .where(
                            JobTask.job_id == job.id,
                            JobTask.source.in_(["manual", "agent"]),
                            JobTask.status.in_(
                                [
                                    TaskStatus.PENDING.value,
                                    TaskStatus.RUNNING.value,
                                    TaskStatus.SUCCESS.value,
                                    TaskStatus.CACHED.value,
                                ]
                            ),
                        )
                        .order_by(JobTask.queued_at.desc())
                    )
                ).all()
            )
            for candidate in candidates:
                fingerprint = str((candidate.input_json or {}).get("input_fingerprint") or "")
                if fingerprint and candidate.node_id:
                    reusable_by_fingerprint.setdefault(
                        f"{candidate.node_id}:{fingerprint}", candidate
                    )
        for sequence, request in enumerate(requests):
            task_id = uuid.uuid4()
            input_json = request.model_dump(mode="json")
            input_json["force"] = force
            snapshot = build_run_snapshot(request, force=force)
            input_json["snapshot"] = snapshot
            input_json["input_fingerprint"] = snapshot["input_fingerprint"]
            reusable = reusable_by_fingerprint.get(
                f"{request.node_id}:{snapshot['input_fingerprint']}"
            )
            if reusable is not None:
                tasks.append(reusable)
                continue
            task = JobTask(
                id=task_id,
                job_id=job.id,
                task_name=f"canvas:{task_id}",
                agent_name="canvas_worker",
                source=source,
                node_id=request.node_id,
                kind=request.kind,
                batch_id=batch_id,
                batch_sequence=sequence,
                run_scope=scope,
                client_request_id=client_request_id,
                created_by_user_id=created_by_user_id,
                agent_run_id=agent_run_id,
                retry_of_task_id=retry_of_task_id,
                status=TaskStatus.PENDING.value,
                version=1,
                input_json=input_json,
                progress=0,
                stage="queued",
                queued_at=now,
            )
            self.session.add(task)
            await record_canvas_dispatch(self.session, task_id)
            tasks.append(task)
        for task in {item.id: item for item in tasks}.values():
            await link_agent_run_task(
                self.session,
                run_id=agent_run_id,
                task=task,
            )
        await self.session.commit()
        for task in tasks:
            await self.session.refresh(task)
        return batch_id, tasks

    async def claim(self, task_id: uuid.UUID, worker_id: str | None = None) -> JobTask | None:
        task = await self.session.scalar(
            select(JobTask).where(JobTask.id == task_id).with_for_update()
        )
        if task is None or task.source not in {"manual", "agent"}:
            return None
        if task.status != TaskStatus.PENDING.value or task.cancel_requested_at is not None:
            return None
        if task.batch_id and task.batch_sequence:
            prior = await self.session.scalar(
                select(JobTask).where(
                    JobTask.batch_id == task.batch_id,
                    JobTask.batch_sequence == task.batch_sequence - 1,
                )
            )
            if prior is None or prior.status not in CANVAS_SUCCESS:
                return None
        job = await self.session.get(VideoJob, task.job_id)
        if task.batch_id and task.batch_sequence:
            graph = await CanvasService(self.session).get_graph(task.job_id)
            node = next(
                (
                    item
                    for item in graph.get("nodes") or []
                    if str(item.get("id") or "") == task.node_id
                ),
                None,
            )
            if node is None:
                return None
            force = bool((task.input_json or {}).get("force"))
            task.input_json = {
                **self.request_from_node(job=job, graph=graph, node=node).model_dump(mode="json"),
                "force": force,
            }
        await self.session.execute(
            select(Project.id).where(Project.id == job.project_id).with_for_update()
        )
        running = int(
            await self.session.scalar(
                select(func.count(JobTask.id))
                .join(VideoJob, VideoJob.id == JobTask.job_id)
                .where(
                    VideoJob.project_id == job.project_id,
                    JobTask.source.in_(["manual", "agent"]),
                    JobTask.status == TaskStatus.RUNNING.value,
                )
            )
            or 0
        )
        if running >= get_settings().canvas_project_concurrency:
            return None
        attempt_no = (
            int(
                await self.session.scalar(
                    select(func.coalesce(func.max(JobTaskAttempt.attempt_no), 0)).where(
                        JobTaskAttempt.task_id == task.id
                    )
                )
                or 0
            )
            + 1
        )
        token = uuid.uuid4().hex
        now = _utcnow()
        task.status = TaskStatus.RUNNING.value
        task.lease_token = token
        task.started_at = now
        task.stage = "running"
        task.progress = max(1, int(task.progress or 0))
        task.error_message = None
        self.session.add(
            JobTaskAttempt(
                task_id=task.id,
                attempt_no=attempt_no,
                worker_id=worker_id,
                status="running",
                started_at=now,
                heartbeat_at=now,
                lease_expires_at=now + timedelta(seconds=CANVAS_LEASE_SECONDS),
            )
        )
        await self.session.commit()
        await self.session.refresh(task)
        return task

    async def heartbeat(self, task_id: uuid.UUID, lease_token: str) -> bool:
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
            .where(JobTaskAttempt.task_id == task_id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is None:
            return False
        now = _utcnow()
        attempt.heartbeat_at = now
        attempt.lease_expires_at = now + timedelta(seconds=CANVAS_LEASE_SECONDS)
        await self.session.commit()
        return True

    async def _skip_downstream(self, task: JobTask, reason: str) -> None:
        if task.batch_id is None:
            return
        now = _utcnow()
        await self.session.execute(
            update(JobTask)
            .where(
                JobTask.batch_id == task.batch_id,
                JobTask.batch_sequence > int(task.batch_sequence or 0),
                JobTask.status == TaskStatus.PENDING.value,
            )
            .values(
                status=TaskStatus.SKIPPED.value,
                stage="skipped",
                error_message=reason[:2000],
                ended_at=now,
            )
        )

    async def cancel(self, job_id: uuid.UUID, task_id: uuid.UUID) -> JobTask:
        task = await self.get(job_id, task_id, lock=True)
        if task.status in CANVAS_TERMINAL:
            return task
        now = _utcnow()
        task.cancel_requested_at = task.cancel_requested_at or now
        task.cancellation_mode = "logical"
        task.status = TaskStatus.CANCELLED.value
        task.stage = "cancelled"
        task.ended_at = now
        task.lease_token = None
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(JobTaskAttempt.task_id == task.id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is not None:
            attempt.status = "cancelled"
            attempt.finished_at = now
            attempt.lease_expires_at = None
        await self._skip_downstream(task, "blocked by cancelled batch task")
        resume_task_id = task.id if task.source == "agent" else None
        await record_canvas_dispatch(self.session, task.id, control="cancel")
        await self.session.commit()
        if resume_task_id is not None:
            await schedule_agent_resumes_for_task(self.session, resume_task_id)
            await self.session.commit()
        # API adapters serialize the returned row immediately. AsyncSession
        # expires attributes on commit, so refresh explicitly instead of
        # triggering an implicit async load from synchronous attribute access.
        await self.session.refresh(task)
        return task

    async def retry(
        self,
        job_id: uuid.UUID,
        task_id: uuid.UUID,
        *,
        client_request_id: str,
        created_by_user_id: uuid.UUID | None,
    ) -> JobTask:
        original = await self.get(job_id, task_id, lock=True)
        existing = await self.session.scalar(
            select(JobTask).where(
                JobTask.job_id == job_id,
                JobTask.client_request_id == client_request_id,
                JobTask.batch_sequence == 0,
            )
        )
        if existing is not None:
            return existing
        if original.status not in {TaskStatus.FAILED.value, TaskStatus.CANCELLED.value}:
            raise ValueError("canvas task is not retryable")
        new_id = uuid.uuid4()
        task = JobTask(
            id=new_id,
            job_id=job_id,
            task_name=f"canvas:{new_id}",
            agent_name="canvas_worker",
            source=original.source,
            node_id=original.node_id,
            kind=original.kind,
            batch_id=uuid.uuid4(),
            batch_sequence=0,
            run_scope=original.run_scope,
            client_request_id=client_request_id,
            created_by_user_id=created_by_user_id,
            retry_of_task_id=original.id,
            status=TaskStatus.PENDING.value,
            version=1,
            input_json=dict(original.input_json or {}),
            progress=0,
            stage="queued",
            queued_at=_utcnow(),
        )
        self.session.add(task)
        await record_canvas_dispatch(self.session, new_id)
        await self.session.commit()
        await self.session.refresh(task)
        return task

    async def complete(
        self, task_id: uuid.UUID, lease_token: str, result: NodeExecutionResult
    ) -> bool:
        task = await self.session.scalar(
            select(JobTask).where(JobTask.id == task_id).with_for_update()
        )
        if (
            task is None
            or task.status != TaskStatus.RUNNING.value
            or task.lease_token != lease_token
            or task.cancel_requested_at is not None
        ):
            await self.session.rollback()
            return False
        job = await self.session.get(VideoJob, task.job_id)
        artifact_ids: list[str] = []
        for index, artifact in enumerate(result.artifacts):
            row = Artifact(
                job_id=task.job_id,
                task_id=task.id,
                dedupe_key=f"canvas:{task.id}:{index}",
                artifact_type=artifact.get("artifact_type") or "cover",
                uri=artifact.get("uri") or "",
                version=int(job.current_version or 1),
                variant_index=int(artifact.get("variant_index") or index),
                meta=artifact.get("metadata") or {},
            )
            self.session.add(row)
            await self.session.flush()
            await register_artifact_asset(self.session, row, job)
            artifact_ids.append(str(row.id))
        patch = result.patch_with_artifacts(artifact_ids)
        snapshot = task.input_json.get("snapshot") if isinstance(task.input_json, dict) else None
        if isinstance(snapshot, dict):
            provider_snapshot = dict(snapshot.get("provider") or {})
            patch.update(
                {
                    "inputFingerprint": snapshot.get("input_fingerprint"),
                    "provider": provider_snapshot.get("name"),
                    "model": provider_snapshot.get("model"),
                    "configVersion": int(provider_snapshot.get("config_version") or 0),
                    "cacheHit": False,
                }
            )
            current_graph = await CanvasService(self.session).get_graph(task.job_id)
            current_node = next(
                (
                    node
                    for node in current_graph.get("nodes") or []
                    if str(node.get("id") or "") == str(task.node_id or "")
                ),
                {},
            )
            patch["runHistory"] = append_run_history(
                current_node.get("runHistory"),
                status=TaskStatus.SUCCESS.value,
                input_fingerprint=str(snapshot.get("input_fingerprint") or ""),
                provider=provider_snapshot.get("name"),
                model=provider_snapshot.get("model"),
                config_version=int(provider_snapshot.get("config_version") or 0),
                message=str(result.output.get("message") or ""),
                variants=patch.get("variants"),
                selected_variant_id=patch.get("selectedVariantId"),
                artifact_ids=artifact_ids,
                output_uri=patch.get("outputUri"),
                remote_url=patch.get("remoteUrl"),
                preview_kind=patch.get("previewKind"),
                content=patch.get("content"),
                task_id=str(task.id),
                duration_ms=(
                    max(0, int((_utcnow() - task.started_at).total_seconds() * 1000))
                    if task.started_at
                    else None
                ),
                cost_cny=result.output.get("cost_cny"),
                snapshot=snapshot,
            )
        task.status = TaskStatus.SUCCESS.value
        task.output_json = {**result.output, "artifact_ids": artifact_ids, "node_patch": patch}
        task.progress = 100
        task.stage = "completed"
        task.ended_at = _utcnow()
        token = task.lease_token
        task.lease_token = None
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(JobTaskAttempt.task_id == task.id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is not None:
            attempt.status = "success"
            attempt.finished_at = _utcnow()
            attempt.lease_expires_at = None
        if task.batch_id is not None:
            next_task = await self.session.scalar(
                select(JobTask).where(
                    JobTask.batch_id == task.batch_id,
                    JobTask.batch_sequence == int(task.batch_sequence or 0) + 1,
                    JobTask.status == TaskStatus.PENDING.value,
                )
            )
            if next_task is not None:
                await record_canvas_dispatch(self.session, next_task.id, redelivery=True)
        resume_task_id = task.id if task.source == "agent" else None
        # CanvasService commits the task, artifacts and immutable graph revision
        # together in this same session. A cancelled/stale lease returned above
        # never reaches this mutation boundary.
        await CanvasService(self.session).upsert_node(
            task.job_id,
            patch,
            reason="generation_result",
        )
        # An identical graph patch is deliberately deduplicated by CanvasService
        # and may not commit. Task/attempt/artifact/outbox state still must.
        await self.session.commit()
        if resume_task_id is not None:
            await schedule_agent_resumes_for_task(self.session, resume_task_id)
            await self.session.commit()
        return token == lease_token

    async def fail(
        self,
        task_id: uuid.UUID,
        lease_token: str,
        error: str,
        *,
        diagnostics: dict[str, Any] | None = None,
    ) -> bool:
        task = await self.session.scalar(
            select(JobTask).where(JobTask.id == task_id).with_for_update()
        )
        if (
            task is None
            or task.status != TaskStatus.RUNNING.value
            or task.lease_token != lease_token
        ):
            await self.session.rollback()
            return False
        now = _utcnow()
        safe_diagnostics = dict(diagnostics or {})
        if safe_diagnostics.get("provider_task_id"):
            task.provider_task_id = str(safe_diagnostics["provider_task_id"])
        task.output_json = {
            **dict(task.output_json or {}),
            **{
                key: safe_diagnostics.get(key)
                for key in (
                    "error_code",
                    "error_category",
                    "retryable",
                    "auto_retry",
                    "user_message",
                    "provider_request_id",
                    "provider_task_id",
                )
                if safe_diagnostics.get(key) is not None
            },
        }
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(JobTaskAttempt.task_id == task.id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if (
            safe_diagnostics.get("auto_retry") is True
            and attempt is not None
            and attempt.attempt_no < get_settings().canvas_task_max_attempts
        ):
            attempt.status = "failed"
            attempt.error_message = error[:2000]
            attempt.finished_at = now
            attempt.lease_expires_at = None
            task.status = TaskStatus.PENDING.value
            task.retry_count = int(task.retry_count or 0) + 1
            task.error_message = error[:2000]
            task.progress = 0
            task.stage = "retry_wait"
            task.started_at = None
            task.lease_token = None
            delay = min(30, 2 ** min(task.retry_count, 5))
            await record_canvas_dispatch(
                self.session,
                task.id,
                redelivery=True,
                delay_seconds=delay,
            )
            await self.session.commit()
            return True
        task.status = TaskStatus.FAILED.value
        task.error_message = error[:2000]
        task.stage = "failed"
        task.ended_at = now
        task.lease_token = None
        if attempt is not None:
            attempt.status = "failed"
            attempt.error_message = error[:2000]
            attempt.finished_at = now
            attempt.lease_expires_at = None
        await self._skip_downstream(task, "blocked by failed batch task")
        resume_task_id = task.id if task.source == "agent" else None
        await self.session.commit()
        if resume_task_id is not None:
            await schedule_agent_resumes_for_task(self.session, resume_task_id)
            await self.session.commit()
        return True

    async def recover_expired(self, task_id: uuid.UUID) -> str | None:
        task = await self.session.scalar(
            select(JobTask).where(JobTask.id == task_id).with_for_update()
        )
        if task is None or task.status != TaskStatus.RUNNING.value:
            return None
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(JobTaskAttempt.task_id == task.id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is None or not attempt.lease_expires_at or attempt.lease_expires_at > _utcnow():
            return None
        attempt.status = "expired"
        attempt.finished_at = _utcnow()
        attempt.lease_expires_at = None
        task.lease_token = None
        if attempt.attempt_no >= get_settings().canvas_task_max_attempts:
            task.status = TaskStatus.FAILED.value
            task.stage = "failed"
            task.error_message = "worker_lost"
            task.output_json = {**dict(task.output_json or {}), "error_code": "worker_lost"}
            task.ended_at = _utcnow()
            await self._skip_downstream(task, "blocked by worker_lost batch task")
            resume_task_id = task.id if task.source == "agent" else None
            await self.session.commit()
            if resume_task_id is not None:
                await schedule_agent_resumes_for_task(self.session, resume_task_id)
                await self.session.commit()
            return "failed"
        task.status = TaskStatus.PENDING.value
        task.stage = "queued"
        task.started_at = None
        task.error_message = "worker lease expired; requeued"
        await record_canvas_dispatch(self.session, task.id, redelivery=True)
        await self.session.commit()
        return "pending"
