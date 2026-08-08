"""Durable server-owned execution tasks for manual and Agent canvas work."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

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


def _utcnow() -> datetime:
    return datetime.now(UTC)


def canvas_task_out(task: JobTask) -> dict[str, Any]:
    attempts = sorted(task.__dict__.get("attempts", []) or [], key=lambda item: item.attempt_no)
    input_json = getattr(task, "input_json", {})
    snapshot = (input_json or {}).get("snapshot") if isinstance(input_json, dict) else None
    provider_snapshot = dict((snapshot or {}).get("provider") or {})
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
        "retryable": task.status in {TaskStatus.FAILED.value, TaskStatus.CANCELLED.value},
        "retry_of_task_id": str(task.retry_of_task_id) if task.retry_of_task_id else None,
        "error": task.error_message,
        "input_fingerprint": (snapshot or {}).get("input_fingerprint")
        or (input_json or {}).get("input_fingerprint"),
        "provider": provider_snapshot.get("name"),
        "model": provider_snapshot.get("model"),
        "config_version": int(provider_snapshot.get("config_version") or 0),
        "output": dict(task.output_json or {}),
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
        job = await self.session.scalar(
            select(VideoJob).where(VideoJob.id == job_id).with_for_update()
        )
        if job is None:
            raise LookupError("job not found")
        await self.session.execute(
            select(Project.id).where(Project.id == job.project_id).with_for_update()
        )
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
        parents = {
            str(edge.get("from") or "")
            for edge in graph.get("edges") or []
            if str(edge.get("to") or "") == node_id
        }
        parent_uris: list[str] = []
        parent_artifact_ids: list[str] = []
        parent_texts: list[str] = []
        for candidate in graph.get("nodes") or []:
            if str(candidate.get("id") or "") not in parents:
                continue
            uri = candidate.get("outputUri") or candidate.get("remoteUrl")
            if uri and str(uri) not in parent_uris:
                parent_uris.append(str(uri))
            selected_variant = next(
                (
                    variant
                    for variant in candidate.get("variants") or []
                    if str(variant.get("id") or "")
                    == str(candidate.get("selectedVariantId") or "")
                ),
                None,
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
        kind = str(node.get("kind") or "text")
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
                or looks_like_character_reference(
                    candidate.get("title"), candidate.get("prompt")
                )
            )
        )
        video_mode = node.get("videoMode")
        if kind == "gen_video" and character_parent_count >= 2 and video_mode in {
            None,
            "",
            "first_frame",
        }:
            video_mode = "reference"
        return NodeExecutionRequest(
            job_id=str(job.id),
            version=int(job.current_version or 1),
            node_id=node_id,
            kind=kind,
            prompt=prompt,
            content=str(node.get("content") or prompt) if kind == "text" else None,
            parent_uris=parent_uris,
            parent_artifact_ids=sorted(set(parent_artifact_ids)),
            reference_uris=sorted({str(uri) for uri in node.get("referenceUris") or [] if uri}),
            product_brief=dict(job.product_brief or {}),
            model=node.get("model")
            or meta.get("image_model" if kind == "gen_image" else "video_model"),
            provider=node.get("provider") if kind == "tts" else node.get("modelProvider"),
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
    ) -> tuple[uuid.UUID, list[JobTask]]:
        batch_id = uuid.uuid4()
        tasks: list[JobTask] = []
        now = _utcnow()
        cached_by_fingerprint: dict[str, JobTask] = {}
        if not force:
            candidates = list(
                (
                    await self.session.scalars(
                        select(JobTask)
                        .where(
                            JobTask.job_id == job.id,
                            JobTask.source.in_(["manual", "agent"]),
                            JobTask.status.in_(
                                [TaskStatus.SUCCESS.value, TaskStatus.CACHED.value]
                            ),
                        )
                        .order_by(JobTask.ended_at.desc())
                    )
                ).all()
            )
            for candidate in candidates:
                fingerprint = str((candidate.input_json or {}).get("input_fingerprint") or "")
                if fingerprint and candidate.node_id:
                    cached_by_fingerprint[f"{candidate.node_id}:{fingerprint}"] = candidate
        for sequence, request in enumerate(requests):
            task_id = uuid.uuid4()
            input_json = request.model_dump(mode="json")
            input_json["force"] = force
            snapshot = build_run_snapshot(request, force=force)
            input_json["snapshot"] = snapshot
            input_json["input_fingerprint"] = snapshot["input_fingerprint"]
            cached = cached_by_fingerprint.get(
                f"{request.node_id}:{snapshot['input_fingerprint']}"
            )
            if cached is not None:
                tasks.append(cached)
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
        attempt_no = int(
            await self.session.scalar(
                select(func.coalesce(func.max(JobTaskAttempt.attempt_no), 0)).where(
                    JobTaskAttempt.task_id == task.id
                )
            )
            or 0
        ) + 1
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
        await record_canvas_dispatch(self.session, task.id, control="cancel")
        await self.session.commit()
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
            select(JobTask)
            .where(JobTask.id == task_id)
            .with_for_update()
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
        # CanvasService commits the task, artifacts and immutable graph revision
        # together in this same session. A cancelled/stale lease returned above
        # never reaches this mutation boundary.
        await CanvasService(self.session).upsert_node(task.job_id, patch)
        # An identical graph patch is deliberately deduplicated by CanvasService
        # and may not commit. Task/attempt/artifact/outbox state still must.
        await self.session.commit()
        return token == lease_token

    async def fail(self, task_id: uuid.UUID, lease_token: str, error: str) -> bool:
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
        task.status = TaskStatus.FAILED.value
        task.error_message = error[:2000]
        task.stage = "failed"
        task.ended_at = now
        task.lease_token = None
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(JobTaskAttempt.task_id == task.id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is not None:
            attempt.status = "failed"
            attempt.error_message = error[:2000]
            attempt.finished_at = now
            attempt.lease_expires_at = None
        await self._skip_downstream(task, "blocked by failed batch task")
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
            await self.session.commit()
            return "failed"
        task.status = TaskStatus.PENDING.value
        task.stage = "queued"
        task.started_at = None
        task.error_message = "worker lease expired; requeued"
        await record_canvas_dispatch(self.session, task.id, redelivery=True)
        await self.session.commit()
        return "pending"
