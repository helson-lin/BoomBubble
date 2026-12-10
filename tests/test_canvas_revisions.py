import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from boombuble.orchestrator.canvas import (
    MAX_GRAPH_REVISIONS,
    CanvasBaseRevisionRequired,
    CanvasService,
    _graph_digest,
    _retained_graph_ids,
)


class _Session:
    pass


class _NormalizedSession(AsyncSession):
    def __init__(self):
        self.commits = 0

    async def commit(self):
        self.commits += 1


def _row(version: int, *, status: str = "success"):
    return SimpleNamespace(
        version=version,
        style_lock="写实",
        reason="autosave",
        created_by_user_id=None,
        created_at=SimpleNamespace(isoformat=lambda: "2026-08-07T00:00:00+00:00"),
        nodes=[
            SimpleNamespace(
                config_json={
                    "id": "node-b",
                    "kind": "text",
                    "content": "B",
                    "status": status,
                    "message": "运行中…" if status == "running" else "ok",
                }
            ),
            SimpleNamespace(
                config_json={"id": "node-a", "kind": "text", "content": "A"}
            ),
        ],
        edges=[
            SimpleNamespace(client_id="edge", from_node_id="node-a", to_node_id="node-b")
        ],
    )


def test_graph_digest_is_independent_of_node_and_edge_order():
    first = {
        "nodes": [{"id": "b"}, {"id": "a"}],
        "edges": [{"id": "e2", "from": "b", "to": "a"}, {"id": "e1", "from": "a", "to": "b"}],
    }
    second = {
        "nodes": list(reversed(first["nodes"])),
        "edges": list(reversed(first["edges"])),
    }
    assert _graph_digest(first) == _graph_digest(second)


def test_immutable_version_read_normalizes_transient_running_state():
    graph = CanvasService._graph_from_row(_row(4, status="running"), historical=True)
    running = next(node for node in graph["nodes"] if node["id"] == "node-b")
    assert graph["revision"] == 4
    assert running["status"] == "idle"
    assert "message" not in running


async def test_normalized_project_head_is_shared_by_every_job(monkeypatch):
    project_id = uuid.uuid4()
    jobs = {
        uuid.uuid4(): SimpleNamespace(
            id=None,
            project_id=project_id,
            meta={"work_mode": "free", "free_graph": {"nodes": [{"id": "legacy-a"}]}},
        ),
        uuid.uuid4(): SimpleNamespace(
            id=None,
            project_id=project_id,
            meta={"work_mode": "agent", "free_graph": {"nodes": [{"id": "legacy-b"}]}},
        ),
    }
    for job_id, job in jobs.items():
        job.id = job_id
    service = CanvasService(_Session())

    async def load(job_id, **_kwargs):
        return jobs[job_id]

    async def head(_job):
        return _row(7)

    async def revision(_job):
        return 7

    monkeypatch.setattr(service, "_load_job", load)
    monkeypatch.setattr(service, "_normalized_head", head)
    monkeypatch.setattr(service, "_project_revision", revision)

    first = await service.get_graph(next(iter(jobs)))
    second = await service.get_graph(next(reversed(jobs)))
    assert first["nodes"] == second["nodes"]
    assert first["edges"] == second["edges"]
    assert first["revision"] == second["revision"] == 7


async def test_drifted_compatibility_mirror_cannot_change_authoritative_head(monkeypatch):
    project_id = uuid.uuid4()
    job_id = uuid.uuid4()
    job = SimpleNamespace(
        id=job_id,
        project_id=project_id,
        meta={
            "work_mode": "agent",
            "free_graph": {
                "nodes": [
                    {
                        "id": "forged",
                        "kind": "gen_video",
                        "status": "success",
                    }
                ],
                "edges": [],
            },
            "free_graph_revision": 999,
        },
    )
    service = CanvasService(_Session())

    async def load(_job_id, **_kwargs):
        return job

    async def head(_job):
        return _row(7)

    async def revision(_job):
        return 7

    monkeypatch.setattr(service, "_load_job", load)
    monkeypatch.setattr(service, "_normalized_head", head)
    monkeypatch.setattr(service, "_project_revision", revision)

    graph = await service.get_graph(job_id)

    assert graph["revision"] == 7
    assert {node["id"] for node in graph["nodes"]} == {"node-a", "node-b"}
    assert "forged" not in {node["id"] for node in graph["nodes"]}


async def test_job_meta_updates_cannot_replace_canvas_compatibility_mirror(monkeypatch):
    job_id = uuid.uuid4()
    original_graph = {"nodes": [{"id": "authoritative-mirror"}], "edges": []}
    job = SimpleNamespace(
        id=job_id,
        project_id=uuid.uuid4(),
        meta={
            "work_mode": "agent",
            "free_graph": original_graph,
            "free_graph_revision": 4,
            "agent_response": "before",
        },
        current_version=1,
        status="READY",
    )
    session = _NormalizedSession()
    service = CanvasService(session)

    async def load(_job_id, **_kwargs):
        return job

    monkeypatch.setattr(service, "_load_job", load)

    updated, version = await service.merge_job_meta(
        job_id,
        lambda current: {
            **current,
            "agent_response": "after",
            "free_graph": {"nodes": [{"id": "forged"}], "edges": []},
            "free_graph_revision": 999,
        },
    )

    assert updated["agent_response"] == "after"
    assert updated["free_graph"] == original_graph
    assert updated["free_graph_revision"] == 4
    assert version == 1
    assert session.commits == 1


async def test_first_save_bootstraps_once_and_second_job_requires_a_base_revision():
    project_id = uuid.uuid4()
    jobs = {
        uuid.uuid4(): SimpleNamespace(
            project_id=project_id,
            meta={"work_mode": "free", "free_graph": {"nodes": [], "edges": []}},
        ),
        uuid.uuid4(): SimpleNamespace(
            project_id=project_id,
            meta={"work_mode": "agent", "free_graph": {"nodes": [], "edges": []}},
        ),
    }
    state = SimpleNamespace(head=None, persisted=[], locked=[])

    class LockedProjectCanvas(CanvasService):
        async def _load_job(self, job_id, *, for_update=False):
            state.locked.append((job_id, for_update))
            return jobs[job_id]

        async def _normalized_head(self, _job):
            return state.head

        async def _project_revision(self, job):
            if state.head is not None:
                return state.head.version
            return int(job.meta.get("free_graph_revision") or 1)

        async def _persist_normalized_graph(
            self,
            _job,
            nodes,
            edges,
            style_lock,
            *,
            revision,
            reason="edit",
            created_by_user_id=None,
            protected_versions=None,
        ):
            del created_by_user_id, protected_versions
            state.persisted.append((revision, reason))
            state.head = SimpleNamespace(
                version=revision,
                style_lock=style_lock,
                nodes=[SimpleNamespace(config_json=dict(node)) for node in nodes],
                edges=[
                    SimpleNamespace(
                        client_id=edge["id"],
                        from_node_id=edge["from"],
                        to_node_id=edge["to"],
                    )
                    for edge in edges
                ],
            )

    service = LockedProjectCanvas(_NormalizedSession())
    job_a, job_b = jobs
    saved = await service.replace_graph(
        job_a,
        [{"id": "shared", "kind": "text", "content": "from A"}],
        [],
    )
    assert saved["revision"] == 2
    assert state.persisted == [(1, "bootstrap"), (2, "edit")]
    authoritative = await service.get_graph(job_b)
    assert authoritative["revision"] == 2
    assert authoritative["nodes"][0]["content"] == "from A"
    before = _graph_digest(authoritative)

    with pytest.raises(CanvasBaseRevisionRequired):
        await service.replace_graph(
            job_b,
            [{"id": "stale", "kind": "text", "content": "from B"}],
            [],
        )

    after = await service.get_graph(job_a)
    assert after["revision"] == 2
    assert _graph_digest(after) == before
    assert state.persisted == [(1, "bootstrap"), (2, "edit")]
    assert (job_a, True) in state.locked and (job_b, True) in state.locked


def test_retention_preserves_restore_source_and_previous_head_within_thirty():
    rows = [SimpleNamespace(id=f"graph-{version}", version=version) for version in range(32, 0, -1)]
    keep_ids = _retained_graph_ids(rows, {32, 1})

    assert len(keep_ids) == MAX_GRAPH_REVISIONS
    assert "graph-32" in keep_ids
    assert "graph-31" in keep_ids
    assert "graph-1" in keep_ids
    assert "graph-2" not in keep_ids
