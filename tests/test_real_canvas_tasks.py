"""Opt-in PostgreSQL coverage for durable canvas task invariants."""

import os
import uuid

import pytest
from sqlalchemy import delete, select

from boombuble.db.base import get_engine, get_session_factory
from boombuble.db.models import OutboxEvent, Project, ProjectMember, User, VideoJob
from boombuble.orchestrator.canvas_tasks import CanvasTaskService
from boombuble.orchestrator.node_execution import NodeExecutionRequest

pytestmark = pytest.mark.asyncio


@pytest.mark.skipif(
    os.environ.get("RUN_REAL_SECURITY") != "1",
    reason="opt-in real PostgreSQL canvas task test",
)
async def test_real_canvas_task_idempotency_claim_cancel_and_retry():
    factory = get_session_factory()
    project_id = None
    task_ids: list[uuid.UUID] = []
    async with factory() as db:
        admin = await db.scalar(select(User).where(User.role == "admin").limit(1))
        if admin is None:
            pytest.skip("no admin user in configured database")
        project = Project(owner_user_id=admin.id, name=f"canvas-task-{uuid.uuid4().hex}")
        db.add(project)
        await db.flush()
        project_id = project.id
        db.add(
            ProjectMember(
                project_id=project.id,
                user_id=admin.id,
                role="owner",
                status="active",
            )
        )
        job = VideoJob(
            project_id=project.id,
            product_id=f"canvas-task-{uuid.uuid4().hex}",
            platform="general",
            style="general",
            duration_sec=20,
            variant_count=1,
            status="READY",
            current_version=1,
            product_brief={},
            meta={"work_mode": "free"},
        )
        db.add(job)
        await db.commit()
        request = NodeExecutionRequest(
            job_id=str(job.id), node_id="text", kind="text", content="正文"
        )
        service = CanvasTaskService(db)
        first = await service.enqueue_explicit(
            job.id,
            request,
            force=False,
            client_request_id="same-request",
            created_by_user_id=admin.id,
            source="manual",
        )
        replay = await service.enqueue_explicit(
            job.id,
            request,
            force=False,
            client_request_id="same-request",
            created_by_user_id=admin.id,
            source="manual",
        )
        assert replay.id == first.id
        task_ids.append(first.id)
        claimed = await service.claim(first.id, worker_id="real-test")
        assert claimed is not None and claimed.lease_token
        cancelled = await service.cancel(job.id, first.id)
        assert cancelled.status == "cancelled"
        assert cancelled.cancellation_mode == "logical"
        retried = await service.retry(
            job.id,
            first.id,
            client_request_id="retry-request",
            created_by_user_id=admin.id,
        )
        task_ids.append(retried.id)
        assert retried.retry_of_task_id == first.id

    try:
        pass
    finally:
        async with factory() as db:
            if task_ids:
                await db.execute(
                    delete(OutboxEvent).where(OutboxEvent.aggregate_id.in_(task_ids))
                )
            if project_id is not None:
                await db.execute(delete(Project).where(Project.id == project_id))
            await db.commit()
        await get_engine().dispose()
        get_engine.cache_clear()
        get_session_factory.cache_clear()
