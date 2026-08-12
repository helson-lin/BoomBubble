"""Opt-in PostgreSQL coverage for durable canvas task invariants."""

import os
import uuid

import pytest
from sqlalchemy import delete, func, select

from boombuble.db.base import get_engine, get_session_factory
from boombuble.db.models import (
    AgentRun,
    CanvasTaskFence,
    Conversation,
    Message,
    OutboxEvent,
    Project,
    ProjectMember,
    User,
    VideoJob,
)
from boombuble.orchestrator.canvas import CanvasService
from boombuble.orchestrator.canvas_tasks import CanvasTaskService
from boombuble.orchestrator.node_execution import NodeExecutionRequest, execute_node

pytestmark = pytest.mark.asyncio


@pytest.mark.skipif(
    os.environ.get("RUN_REAL_SECURITY") != "1",
    reason="opt-in real PostgreSQL canvas task test",
)
async def test_real_canvas_task_idempotency_claim_cancel_and_retry():
    factory = get_session_factory()
    project_id = None
    task_ids: list[uuid.UUID] = []
    try:
        async with factory() as db:
            admin = await db.scalar(select(User).where(User.role == "admin").limit(1))
            if admin is None:
                pytest.skip("no admin user in configured database")
            admin_id = admin.id
            project = Project(
                owner_user_id=admin_id,
                name=f"canvas-task-{uuid.uuid4().hex}",
            )
            db.add(project)
            await db.flush()
            project_id = project.id
            db.add(
                ProjectMember(
                    project_id=project_id,
                    user_id=admin_id,
                    role="owner",
                    status="active",
                )
            )
            job = VideoJob(
                project_id=project_id,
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
            await db.flush()
            job_id = job.id
            await db.commit()
            # Durable execution validates the requested scope against the
            # authoritative canvas. Create the manual node exactly as the API
            # does before enqueueing it; an empty graph is not an executable
            # text node.
            await CanvasService(db).upsert_node(
                job_id,
                {
                    "id": "text",
                    "kind": "text",
                    "title": "正文",
                    "content": "正文",
                    "prompt": "",
                },
                created_by_user_id=admin_id,
            )
            request = NodeExecutionRequest(
                job_id=str(job_id), node_id="text", kind="text", content="正文"
            )
            service = CanvasTaskService(db)
            first = await service.enqueue_explicit(
                job_id,
                request,
                force=False,
                client_request_id="same-request",
                created_by_user_id=admin_id,
                source="manual",
            )
            first_id = first.id
            replay = await service.enqueue_explicit(
                job_id,
                request,
                force=False,
                client_request_id="same-request",
                created_by_user_id=admin_id,
                source="manual",
            )
            assert replay.id == first_id
            task_ids.append(first_id)
            claimed = await service.claim(first_id, worker_id="real-test")
            assert claimed is not None and claimed.lease_token
            cancelled = await service.cancel(job_id, first_id)
            assert cancelled.status == "cancelled"
            assert cancelled.cancellation_mode == "logical"
            assert (cancelled.input_json.get("orchestration") or {}).get("run_fenced") is True
            assert (
                await db.scalar(
                    select(func.count(CanvasTaskFence.task_id)).where(
                        CanvasTaskFence.task_id == first_id
                    )
                )
                == 0
            )
            retried = await service.retry(
                job_id,
                first_id,
                client_request_id="retry-request",
                created_by_user_id=admin_id,
            )
            task_ids.append(retried.id)
            assert retried.retry_of_task_id == first_id

            # Exercise the real worker contract for an empty manual project.
            # Text needs no Provider credentials, and no Agent conversation,
            # message, or run is created as a hidden prerequisite.
            claimed_retry = await service.claim(retried.id, worker_id="real-test")
            assert claimed_retry is not None, (
                retried.status,
                retried.stage,
                retried.error_message,
            )
            assert claimed_retry.lease_token
            result = await execute_node(request)
            assert await service.complete(
                retried.id,
                claimed_retry.lease_token,
                result,
            )
            graph = await CanvasService(db).get_graph(job_id)
            node = next(item for item in graph["nodes"] if item["id"] == "text")
            assert node["status"] == "success"
            assert node["content"] == "正文"
            assert (
                await db.scalar(
                    select(func.count(Conversation.id)).where(
                        Conversation.project_id == project_id
                    )
                )
                == 0
            )
            assert (
                await db.scalar(
                    select(func.count(AgentRun.id)).where(AgentRun.project_id == project_id)
                )
                == 0
            )
            assert (
                await db.scalar(
                    select(func.count(Message.id))
                    .join(Conversation, Conversation.id == Message.conversation_id)
                    .where(Conversation.project_id == project_id)
                )
                == 0
            )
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
