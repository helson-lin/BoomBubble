"""Opt-in PostgreSQL/ASGI authorization smoke test.

Run with ``RUN_REAL_SECURITY=1 pytest -q tests/test_real_security.py`` while
the repository's local PostgreSQL and Redis services are available. The test
uses one event loop and one ASGI client so asyncpg connections are not shared
across TestClient loops.
"""

from __future__ import annotations

import os
import uuid

import httpx
import pytest
from sqlalchemy import delete, select
from starlette.responses import Response

from boombuble.api import routes_media
from boombuble.api.main import app
from boombuble.config import get_settings
from boombuble.db.base import get_engine, get_session_factory
from boombuble.db.models import Asset, Project, ProjectMember, User, VideoJob
from boombuble.security import hash_password

pytestmark = pytest.mark.asyncio


@pytest.mark.skipif(
    os.environ.get("RUN_REAL_SECURITY") != "1",
    reason="opt-in real PostgreSQL security smoke test",
)
async def test_real_project_and_uri_authorization():
    suffix = uuid.uuid4().hex[:12]
    settings = get_settings()
    factory = get_session_factory()
    user_ids: list[uuid.UUID] = []
    project_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    project_asset_uri = f"security://{suffix}/project-image.png"

    async with factory() as db:
        admin = await db.scalar(select(User).where(User.role == "admin").limit(1))
        if admin is None:
            pytest.skip("no admin user in the configured database")
        viewer = User(
            username=f"security-viewer-{suffix}",
            password_hash=hash_password("viewer-password"),
            role="user",
            is_active=True,
        )
        outsider = User(
            username=f"security-outsider-{suffix}",
            password_hash=hash_password("outsider-password"),
            role="user",
            is_active=True,
        )
        db.add_all([viewer, outsider])
        await db.flush()
        user_ids = [viewer.id, outsider.id]
        project = Project(
            owner_user_id=admin.id,
            name=f"security-{suffix}",
            status="active",
        )
        db.add(project)
        await db.flush()
        project_id = project.id
        db.add(
            ProjectMember(
                project_id=project.id,
                user_id=viewer.id,
                role="viewer",
                status="active",
            )
        )
        job = VideoJob(
            project_id=project.id,
            product_id=f"security-product-{suffix}",
            platform="general",
            style="general",
            duration_sec=20,
            variant_count=1,
            status="READY",
            current_version=1,
            product_brief={"product_name": "security"},
            meta={"work_mode": "free"},
        )
        db.add(job)
        await db.flush()
        job_id = job.id
        db.add(
            Asset(
                owner_user_id=admin.id,
                project_id=project.id,
                source="upload",
                kind="image",
                name="security asset",
                uri=f"security://{suffix}/image.png",
                storage_backend="local",
            )
        )
        db.add(
            Asset(
                owner_user_id=admin.id,
                project_id=project.id,
                source="upload",
                kind="image",
                name="security project asset",
                uri=project_asset_uri,
                storage_backend="local",
            )
        )
        await db.commit()

    async def login(client: httpx.AsyncClient, username: str, password: str) -> None:
        response = await client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password},
        )
        assert response.status_code == 200, response.text

    transport = httpx.ASGITransport(app=app)

    async def fake_serve_uri(
        _uri: str,
        *,
        as_download: bool = False,
        download_name: str | None = None,
    ) -> Response:
        del as_download, download_name
        return Response(content=b"security-fixture", media_type="image/png")

    original_serve_uri = routes_media._serve_uri
    routes_media._serve_uri = fake_serve_uri
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await login(client, settings.auth_username, settings.auth_password)
            assert (await client.get(f"/api/v1/video-jobs/{job_id}")).status_code == 200
            assets_response = await client.get("/api/v1/assets", params={"limit": 150})
            assert assets_response.status_code == 200
            security_asset = next(
                item
                for item in assets_response.json()["assets"]
                if item["uri"] == f"security://{suffix}/image.png"
            )
            assert security_asset["source"] == "upload"
            assert (
                await client.get(
                    "/api/v1/media",
                    params={"uri": f"security://{suffix}/image.png"},
                )
            ).status_code == 200
            assert (
                await client.delete(f"/api/v1/assets/{security_asset['id']}")
            ).status_code == 204
            assets_after_delete = await client.get("/api/v1/assets", params={"limit": 150})
            assert assets_after_delete.status_code == 200
            assert all(
                item["uri"] != f"security://{suffix}/image.png"
                for item in assets_after_delete.json()["assets"]
            )
            assert (
                await client.get(
                    "/api/v1/media",
                    params={"uri": f"security://{suffix}/image.png"},
                )
            ).status_code == 404

            viewer_client = httpx.AsyncClient(transport=transport, base_url="http://testserver")
            outsider_client = httpx.AsyncClient(transport=transport, base_url="http://testserver")
            await login(viewer_client, f"security-viewer-{suffix}", "viewer-password")
            await login(outsider_client, f"security-outsider-{suffix}", "outsider-password")
            assert (await viewer_client.get(f"/api/v1/video-jobs/{job_id}")).status_code == 200
            viewer_graph = await viewer_client.get(
                f"/api/v1/video-jobs/{job_id}/free-graph"
            )
            assert viewer_graph.status_code == 200
            assert viewer_graph.json()["access_role"] == "viewer"
            assert viewer_graph.json()["can_write"] is False
            assert (
                await viewer_client.put(
                    f"/api/v1/video-jobs/{job_id}/free-graph",
                    json={"nodes": [], "edges": []},
                )
            ).status_code == 404
            assert (await outsider_client.get(f"/api/v1/video-jobs/{job_id}")).status_code == 404
            assert (
                await viewer_client.get(
                    "/api/v1/media",
                    params={"uri": f"security://{suffix}/image.png"},
                )
            ).status_code == 404
            assert (
                await outsider_client.get(
                    "/api/v1/media",
                    params={"uri": f"security://{suffix}/image.png"},
                )
            ).status_code == 404
            await viewer_client.aclose()
            await outsider_client.aclose()
            assert (await client.delete(f"/api/v1/video-jobs/{job_id}")).status_code == 204
            assert (await client.get(f"/api/v1/video-jobs/{job_id}")).status_code == 404
            assets_after_project_delete = await client.get("/api/v1/assets", params={"limit": 150})
            assert assets_after_project_delete.status_code == 200
            assert all(
                item["uri"] != project_asset_uri
                for item in assets_after_project_delete.json()["assets"]
            )
    finally:
        routes_media._serve_uri = original_serve_uri
        async with factory() as db:
            await db.execute(delete(Asset).where(Asset.uri == f"security://{suffix}/image.png"))
            await db.execute(delete(Asset).where(Asset.uri == project_asset_uri))
            if project_id is not None:
                await db.execute(delete(Project).where(Project.id == project_id))
            if user_ids:
                await db.execute(delete(User).where(User.id.in_(user_ids)))
            await db.commit()
        await get_engine().dispose()
        get_engine.cache_clear()
        get_session_factory.cache_clear()
