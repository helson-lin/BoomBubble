import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from boombuble.api import routes_jobs
from boombuble.orchestrator.canvas import CanvasBaseRevisionRequired, CanvasRevisionConflict
from boombuble.orchestrator.canvas_ports import CanvasGraphValidationError


class _Canvas:
    def __init__(self):
        self.replace_graph = AsyncMock(return_value={"revision": 3})
        self.get_version = AsyncMock(
            return_value={"nodes": [{"id": "n"}], "edges": [], "revision": 2}
        )
        self.restore_version = AsyncMock(
            return_value={"nodes": [{"id": "n"}], "edges": [], "revision": 4}
        )
        self.get_graph = AsyncMock(
            return_value={
                "job_id": str(uuid.uuid4()),
                "nodes": [],
                "edges": [],
                "revision": 2,
            }
        )


def _user(role="owner"):
    return SimpleNamespace(id=str(uuid.uuid4()), role=role)


async def test_viewer_graph_response_declares_read_only_access(monkeypatch):
    canvas = _Canvas()
    project = SimpleNamespace(id=uuid.uuid4(), owner_user_id=uuid.uuid4())
    job = SimpleNamespace(project=project)
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock(return_value=job))
    monkeypatch.setattr(
        routes_jobs,
        "get_project_access_role",
        AsyncMock(return_value="viewer"),
    )

    result = await routes_jobs.get_free_graph(
        str(uuid.uuid4()), object(), _user("viewer")
    )

    assert result.access_role == "viewer"
    assert result.can_write is False


async def test_save_requires_base_revision_after_bootstrap(monkeypatch):
    canvas = _Canvas()
    canvas.replace_graph.side_effect = CanvasBaseRevisionRequired()
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock())
    with pytest.raises(HTTPException) as caught:
        await routes_jobs.save_free_graph(
            str(uuid.uuid4()), {"graph": {"nodes": [], "edges": []}}, object(), _user()
        )
    assert caught.value.status_code == 422
    assert caught.value.detail == {"code": "canvas_base_revision_required"}
    canvas.replace_graph.assert_awaited_once()


async def test_stale_save_returns_structured_conflict_without_agent_state(monkeypatch):
    canvas = _Canvas()
    canvas.replace_graph.side_effect = CanvasRevisionConflict(2, 3)
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)
    authorize = AsyncMock()
    monkeypatch.setattr(routes_jobs, "get_authorized_job", authorize)
    with pytest.raises(HTTPException) as caught:
        await routes_jobs.save_free_graph(
            str(uuid.uuid4()),
            {"graph": {"nodes": [{"id": "local"}], "edges": []}, "base_revision": 2},
            object(),
            _user(),
        )
    assert caught.value.status_code == 409
    assert caught.value.detail == {
        "code": "canvas_revision_conflict",
        "expected": 2,
        "current": 3,
    }
    assert authorize.await_args.kwargs["write"] is True


async def test_invalid_edge_save_returns_structured_port_error(monkeypatch):
    canvas = _Canvas()
    canvas.replace_graph.side_effect = CanvasGraphValidationError(
        "incompatible_ports", "输出 audio 不能连接到输入 first_frame", edges=["e1"]
    )
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock())
    with pytest.raises(HTTPException) as caught:
        await routes_jobs.save_free_graph(
            str(uuid.uuid4()),
            {
                "graph": {
                    "nodes": [
                        {"id": "a", "kind": "tts"},
                        {"id": "b", "kind": "gen_video"},
                    ],
                    "edges": [{"id": "e1", "from": "a", "to": "b"}],
                },
                "base_revision": 1,
            },
            object(),
            _user("editor"),
        )
    assert caught.value.status_code == 422
    assert caught.value.detail == {
        "code": "incompatible_ports",
        "message": "输出 audio 不能连接到输入 first_frame",
        "edge_ids": ["e1"],
    }


async def test_version_read_is_immutable_and_read_authorized(monkeypatch):
    canvas = _Canvas()
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)
    authorize = AsyncMock()
    monkeypatch.setattr(routes_jobs, "get_authorized_job", authorize)
    result = await routes_jobs.get_free_graph_version(
        str(uuid.uuid4()), 2, object(), _user("viewer")
    )
    assert result["revision"] == 2
    assert authorize.await_args.kwargs.get("write") is not True
    canvas.restore_version.assert_not_awaited()


async def test_restore_requires_current_base_and_returns_structured_conflict(monkeypatch):
    canvas = _Canvas()
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)
    authorize = AsyncMock()
    monkeypatch.setattr(routes_jobs, "get_authorized_job", authorize)
    job_id = str(uuid.uuid4())
    with pytest.raises(HTTPException) as missing:
        await routes_jobs.restore_free_graph_version(job_id, 2, {}, object(), _user())
    assert missing.value.status_code == 422

    canvas.restore_version.side_effect = CanvasRevisionConflict(2, 3)
    with pytest.raises(HTTPException) as stale:
        await routes_jobs.restore_free_graph_version(
            job_id, 2, {"base_revision": 2}, object(), _user()
        )
    assert stale.value.status_code == 409
    assert stale.value.detail["current"] == 3
    assert authorize.await_args.kwargs["write"] is True


@pytest.mark.parametrize("raw_revision", ["not-a-revision", 0, -1, True, 1.5])
@pytest.mark.parametrize("operation", ["save", "restore"])
async def test_malformed_base_revision_returns_structured_422(
    monkeypatch, raw_revision, operation
):
    canvas = _Canvas()
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)
    monkeypatch.setattr(routes_jobs, "get_authorized_job", AsyncMock())
    job_id = str(uuid.uuid4())

    with pytest.raises(HTTPException) as caught:
        if operation == "save":
            await routes_jobs.save_free_graph(
                job_id,
                {
                    "graph": {"nodes": [], "edges": []},
                    "base_revision": raw_revision,
                },
                object(),
                _user(),
            )
        else:
            await routes_jobs.restore_free_graph_version(
                job_id,
                2,
                {"base_revision": raw_revision},
                object(),
                _user(),
            )

    assert caught.value.status_code == 422
    assert caught.value.detail == {"code": "canvas_base_revision_invalid"}
    canvas.replace_graph.assert_not_awaited()
    canvas.restore_version.assert_not_awaited()


@pytest.mark.parametrize(
    ("role", "write_allowed"),
    [("owner", True), ("admin", True), ("editor", True), ("operator", True), ("viewer", False)],
)
async def test_revision_routes_keep_read_write_permission_split(monkeypatch, role, write_allowed):
    canvas = _Canvas()
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)

    async def authorize(_session, _job_id, user, *, write=False, **_kwargs):
        if write and user.role == "viewer":
            raise HTTPException(status_code=404, detail="job not found")

    monkeypatch.setattr(routes_jobs, "get_authorized_job", authorize)
    user = _user(role)
    job_id = str(uuid.uuid4())
    read = await routes_jobs.get_free_graph_version(job_id, 2, object(), user)
    assert read["revision"] == 2
    if write_allowed:
        restored = await routes_jobs.restore_free_graph_version(
            job_id, 2, {"base_revision": 3}, object(), user
        )
        assert restored["revision"] == 4
    else:
        with pytest.raises(HTTPException) as denied:
            await routes_jobs.restore_free_graph_version(
                job_id, 2, {"base_revision": 3}, object(), user
            )
        assert denied.value.status_code == 404


@pytest.mark.parametrize("operation", ["read", "save", "restore"])
async def test_cross_project_revision_routes_hide_the_project(monkeypatch, operation):
    canvas = _Canvas()
    monkeypatch.setattr(routes_jobs, "CanvasService", lambda _session: canvas)

    async def deny(*_args, **_kwargs):
        raise HTTPException(status_code=404, detail="job not found")

    monkeypatch.setattr(routes_jobs, "get_authorized_job", deny)
    job_id = str(uuid.uuid4())
    with pytest.raises(HTTPException) as caught:
        if operation == "read":
            await routes_jobs.get_free_graph_version(job_id, 2, object(), _user("viewer"))
        elif operation == "save":
            await routes_jobs.save_free_graph(
                job_id,
                {"graph": {"nodes": [], "edges": []}, "base_revision": 2},
                object(),
                _user("editor"),
            )
        else:
            await routes_jobs.restore_free_graph_version(
                job_id, 2, {"base_revision": 2}, object(), _user("editor")
            )
    assert caught.value.status_code == 404
    canvas.replace_graph.assert_not_awaited()
    canvas.get_version.assert_not_awaited()
    canvas.restore_version.assert_not_awaited()
