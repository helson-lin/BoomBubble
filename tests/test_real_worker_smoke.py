"""Opt-in PostgreSQL + Redis + Arq Worker no-fee canvas smoke test."""

from __future__ import annotations

import os
import uuid
from urllib.parse import urlsplit

import httpx
import pytest
from arq import create_pool
from arq.connections import RedisSettings
from arq.worker import Worker
from sqlalchemy import delete, select

from boombuble import worker as worker_module
from boombuble.api.main import app
from boombuble.config import get_settings
from boombuble.db.base import get_engine, get_session_factory
from boombuble.db.models import JobTask, JobTaskAttempt, OutboxEvent, Project, User
from boombuble.security import hash_password

pytestmark = pytest.mark.asyncio


@pytest.mark.skipif(
    os.environ.get("RUN_REAL_INTEGRATION") != "1",
    reason="opt-in PostgreSQL + Redis + Arq Worker integration test",
)
async def test_real_api_outbox_worker_text_node_round_trip():
    """Exercise the public enqueue path and real worker without a paid provider."""

    settings = get_settings()
    database_name = urlsplit(settings.database_url).path.rstrip("/").rsplit("/", 1)[-1]
    redis_db = urlsplit(settings.redis_url).path.rstrip("/").rsplit("/", 1)[-1]
    if not database_name.endswith("_test") or redis_db != "15":
        pytest.fail("real integration requires an isolated *_test database and Redis DB 15")

    suffix = uuid.uuid4().hex[:12]
    username = f"worker-smoke-{suffix}"
    password = f"worker-smoke-password-{suffix}"
    factory = get_session_factory()
    user_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    job_id: str | None = None
    task_id: str | None = None
    arq_worker: Worker | None = None

    async with factory() as session:
        user = User(
            username=username,
            password_hash=hash_password(password),
            role="user",
            is_active=True,
        )
        session.add(user)
        await session.flush()
        user_id = user.id
        await session.commit()

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            timeout=30,
        ) as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"username": username, "password": password},
            )
            assert login.status_code == 200, login.text

            created = await client.post(
                "/api/v1/video-jobs",
                json={
                    "project_name": f"worker-smoke-{suffix}",
                    "work_mode": "free",
                    "variant_count": 1,
                },
            )
            assert created.status_code == 201, created.text
            job_id = created.json()["job_id"]
            project_id = uuid.UUID(created.json()["project_id"])

            saved = await client.put(
                f"/api/v1/video-jobs/{job_id}/free-graph",
                json={
                    "nodes": [
                        {
                            "id": "smoke-text",
                            "kind": "text",
                            "title": "无费用冒烟正文",
                            "content": "真实 Worker 已完成",
                            "prompt": "",
                        }
                    ],
                    "edges": [],
                },
            )
            assert saved.status_code == 200, saved.text
            saved_revision = int(saved.json()["revision"])

            queued = await client.post(
                f"/api/v1/video-jobs/{job_id}/canvas-tasks",
                json={
                    "node_ids": ["smoke-text"],
                    "scope": "selected",
                    "force": False,
                    "client_request_id": f"worker-smoke-{suffix}",
                },
            )
            assert queued.status_code == 202, queued.text
            task_id = queued.json()["tasks"][0]["id"]
            assert queued.json()["tasks"][0]["status"] == "pending"

            async with factory() as session:
                outbox = await session.scalar(
                    select(OutboxEvent).where(
                        OutboxEvent.aggregate_id == uuid.UUID(task_id)
                    )
                )
                assert outbox is not None
                assert outbox.status == "sent"

            redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
            arq_worker = Worker(
                functions=[worker_module.run_canvas_task],
                redis_pool=redis,
                burst=True,
                max_burst_jobs=1,
                max_jobs=1,
                poll_delay=0.01,
                job_timeout=30,
                keep_result=0,
                handle_signals=False,
            )
            await arq_worker.async_run()

            task_response = await client.get(
                f"/api/v1/video-jobs/{job_id}/canvas-tasks/{task_id}"
            )
            assert task_response.status_code == 200, task_response.text
            task_payload = task_response.json()
            assert task_payload["status"] == "success"
            assert task_payload["provider"] == "local"
            assert task_payload["model"] is None
            assert task_payload["cost_cny"] == 0.0
            assert task_payload["output"]["provider_invoked"] is False

            graph_response = await client.get(
                f"/api/v1/video-jobs/{job_id}/free-graph"
            )
            assert graph_response.status_code == 200, graph_response.text
            graph = graph_response.json()
            assert int(graph["revision"]) > saved_revision
            node = next(item for item in graph["nodes"] if item["id"] == "smoke-text")
            assert node["status"] == "success"
            assert node["content"] == "真实 Worker 已完成"

            async with factory() as session:
                task = await session.get(JobTask, uuid.UUID(task_id))
                attempt = await session.scalar(
                    select(JobTaskAttempt).where(
                        JobTaskAttempt.task_id == uuid.UUID(task_id)
                    )
                )
                assert task is not None and task.status == "success"
                assert attempt is not None and attempt.status == "success"

            deleted = await client.delete(f"/api/v1/video-jobs/{job_id}")
            assert deleted.status_code == 204, deleted.text
            project_id = None
    finally:
        if arq_worker is not None:
            await arq_worker.close()
        async with factory() as session:
            if project_id is not None:
                await session.execute(delete(Project).where(Project.id == project_id))
            if user_id is not None:
                await session.execute(delete(User).where(User.id == user_id))
            await session.commit()
        await get_engine().dispose()
        get_engine.cache_clear()
        get_session_factory.cache_clear()
