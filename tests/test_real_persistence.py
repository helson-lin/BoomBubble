"""Opt-in real PostgreSQL tests for task leases and transactional outbox."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select, update

from boombuble.db.base import get_engine, get_session_factory
from boombuble.db.models import (
    JobTask,
    JobTaskAttempt,
    OutboxEvent,
    Project,
    ProjectMember,
    User,
    VideoJob,
)
from boombuble.orchestrator.service import OrchestratorService
from boombuble.outbox import dispatch_pending_events, record_task_dispatch
from boombuble.schemas.enums import TaskName, TaskStatus

pytestmark = pytest.mark.asyncio


class _Redis:
    def __init__(self, *, fail: bool = False):
        self.fail = fail
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    async def enqueue_job(self, name: str, *args: object) -> None:
        self.calls.append((name, args))
        if self.fail:
            raise ConnectionError("redis unavailable")


@pytest.mark.skipif(
    os.environ.get("RUN_REAL_SECURITY") != "1",
    reason="opt-in real PostgreSQL persistence test",
)
async def test_real_task_lease_and_outbox_invariants():
    factory = get_session_factory()
    project_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None

    async with factory() as db:
        admin = await db.scalar(select(User).where(User.role == "admin").limit(1))
        if admin is None:
            pytest.skip("no admin user in the configured database")
        project = Project(owner_user_id=admin.id, name=f"lease-test-{uuid.uuid4().hex}")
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
            product_id=f"lease-test-{uuid.uuid4().hex}",
            platform="general",
            style="general",
            duration_sec=20,
            variant_count=1,
            status="CREATED",
            current_version=1,
            product_brief={},
            meta={"work_mode": "pipeline"},
        )
        db.add(job)
        await db.flush()
        job_id = job.id
        task = JobTask(
            job_id=job.id,
            task_name=TaskName.VALIDATE_PRODUCT.value,
            agent_name="test-agent",
            status=TaskStatus.PENDING.value,
            version=1,
            input_json={},
            output_json={},
        )
        db.add(task)
        await db.commit()

    try:
        async with factory() as db:
            first = await OrchestratorService(db).mark_task_running(
                job_id, TaskName.VALIDATE_PRODUCT, version=1
            )
            lease = first.lease_token
            assert lease
            with pytest.raises(ValueError, match="already claimed"):
                async with factory() as competing_db:
                    await OrchestratorService(competing_db).mark_task_running(
                        job_id, TaskName.VALIDATE_PRODUCT, version=1
                    )
            with pytest.raises(ValueError, match="lease lost"):
                await OrchestratorService(db).mark_task_success(
                    job_id,
                    TaskName.VALIDATE_PRODUCT,
                    output={"ok": True},
                    version=1,
                    lease_token="wrong-token",
                )
            await db.rollback()

        async with factory() as db:
            attempt = await db.scalar(
                select(JobTaskAttempt)
                .join(JobTask)
                .where(JobTask.job_id == job_id, JobTaskAttempt.status == "running")
            )
            assert attempt is not None
            await db.execute(
                update(JobTaskAttempt)
                .where(JobTaskAttempt.id == attempt.id)
                .values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
            await db.commit()

        async with factory() as db:
            event_one = await record_task_dispatch(
                db, job_id, TaskName.VALIDATE_PRODUCT.value, 1
            )
            event_two = await record_task_dispatch(
                db, job_id, TaskName.VALIDATE_PRODUCT.value, 1
            )
            assert event_one.id == event_two.id
            dedupe_key = event_one.dedupe_key
            await db.commit()
            count = await db.scalar(
                select(func.count(OutboxEvent.id)).where(OutboxEvent.dedupe_key == dedupe_key)
            )
            assert count == 1

            failed_redis = _Redis(fail=True)
            assert await dispatch_pending_events(db, failed_redis) == 0
            pending = await db.scalar(
                select(OutboxEvent).where(OutboxEvent.dedupe_key == dedupe_key)
            )
            assert pending is not None and pending.status == "pending"

            working = _Redis()
            assert await dispatch_pending_events(db, working) == 1
            sent = await db.scalar(select(OutboxEvent).where(OutboxEvent.dedupe_key == dedupe_key))
            assert sent is not None and sent.status == "sent"
            assert len(working.calls) == 1

            released = await OrchestratorService(db).release_expired_task(
                (await db.scalar(select(JobTask).where(JobTask.job_id == job_id))).id
            )
            assert released is True
            await record_task_dispatch(
                db,
                job_id,
                TaskName.VALIDATE_PRODUCT.value,
                1,
                redelivery=True,
            )
            await db.commit()
            requeued = await db.scalar(
                select(OutboxEvent).where(OutboxEvent.dedupe_key == dedupe_key)
            )
            assert requeued is not None and requeued.status == "pending"
    finally:
        async with factory() as db:
            if job_id is not None:
                await db.execute(delete(OutboxEvent).where(OutboxEvent.aggregate_id == job_id))
            if project_id is not None:
                await db.execute(delete(Project).where(Project.id == project_id))
            await db.commit()
        await get_engine().dispose()
        get_engine.cache_clear()
        get_session_factory.cache_clear()
