"""Canvas orchestration service unit tests (node/edge CRUD on job.meta.free_graph)."""

import uuid
from types import SimpleNamespace

import pytest

from boombuble.orchestrator.canvas import CanvasService


class _FakeResult:
    def __init__(self, row):
        self._row = row

    def scalar_one_or_none(self):
        return self._row


class _FakeSession:
    def __init__(self, job):
        self._job = job
        self.commits = 0

    async def execute(self, *_args, **_kwargs):
        return _FakeResult(self._job)

    async def commit(self):
        self.commits += 1


def _make_job(work_mode: str = "agent"):
    return SimpleNamespace(id=uuid.uuid4(), meta={"work_mode": work_mode})


async def test_upsert_node_adds_new_node():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    graph = await svc.upsert_node(
        job.id, {"kind": "gen_image", "prompt": "雨夜街头", "x": 12, "y": 30}
    )
    assert len(graph["nodes"]) == 1
    node = graph["nodes"][0]
    assert node["id"].startswith("fn_")
    assert node["kind"] == "gen_image"
    assert node["prompt"] == "雨夜街头"
    assert node["title"] == "生图"  # default title per kind
    assert node["x"] == 12.0


async def test_upsert_node_merges_existing_fields():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    first = await svc.upsert_node(job.id, {"kind": "gen_image", "prompt": "p1"})
    node_id = first["nodes"][0]["id"]
    second = await svc.upsert_node(job.id, {"id": node_id, "prompt": "p2"})
    node = second["nodes"][0]
    # patch merges over the existing node — kind must be preserved
    assert node["kind"] == "gen_image"
    assert node["prompt"] == "p2"
    assert len(second["nodes"]) == 1


async def test_status_patch_preserves_layout_and_prompt():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    first = await svc.upsert_node(
        job.id,
        {"kind": "gen_image", "prompt": "keep me", "x": 120, "y": 80},
    )
    node_id = first["nodes"][0]["id"]
    second = await svc.upsert_node(job.id, {"id": node_id, "status": "success"})

    node = second["nodes"][0]
    assert node["prompt"] == "keep me"
    assert node["x"] == 120.0
    assert node["y"] == 80.0
    assert node["status"] == "success"


async def test_text_node_preserves_content_separately_from_prompt():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    graph = await svc.upsert_node(
        job.id,
        {
            "kind": "text",
            "prompt": "请拆解剧本",
            "content": "场景一：人物进入房间。",
        },
    )

    node = graph["nodes"][0]
    assert node["prompt"] == "请拆解剧本"
    assert node["content"] == "场景一：人物进入房间。"


async def test_agent_nodes_without_positions_get_non_overlapping_layout():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    await svc.upsert_node(job.id, {"kind": "gen_image"})
    graph = await svc.upsert_node(job.id, {"kind": "gen_video"})

    positions = [(node["x"], node["y"]) for node in graph["nodes"]]
    assert positions == [(48.0, 56.0), (304.0, 56.0)]


async def test_agent_text_cards_use_distinct_slots_next_to_existing_graph():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    await svc.upsert_node(job.id, {"kind": "gen_image", "x": 48, "y": 56})
    first = await svc.upsert_node(job.id, {"kind": "text", "title": "角色卡"})
    second = await svc.upsert_node(job.id, {"kind": "text", "title": "场景卡"})

    cards = [node for node in second["nodes"] if node["kind"] == "text"]
    assert len(cards) == 2
    assert cards[0]["x"] != cards[1]["x"] or cards[0]["y"] != cards[1]["y"]
    assert cards[0]["x"] >= 304.0
    assert cards[1]["x"] >= 304.0


async def test_agent_patch_owns_batch_layout_and_uses_rendered_node_widths():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    graph = await svc.patch_graph(
        job.id,
        upsert_nodes=[
            {"id": "image", "kind": "gen_image", "x": 0, "y": 0},
            {"id": "timeline", "kind": "timeline", "x": 0, "y": 0},
            {"id": "voice", "kind": "tts", "x": 0, "y": 0},
        ],
        reason="agent_patch",
    )

    positions = {
        node["id"]: (node["x"], node["y"])
        for node in graph["nodes"]
    }
    assert positions == {
        "image": (48.0, 56.0),
        "timeline": (304.0, 56.0),
        "voice": (1072.0, 56.0),
    }


async def test_manual_patch_keeps_user_selected_coordinates():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    graph = await svc.patch_graph(
        job.id,
        upsert_nodes=[{"id": "manual", "kind": "text", "x": 180, "y": 240}],
        reason="manual_edit",
    )

    node = graph["nodes"][0]
    assert (node["x"], node["y"]) == (180.0, 240.0)


async def test_agent_patch_can_still_move_an_existing_node():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)
    await svc.upsert_node(
        job.id,
        {"id": "existing", "kind": "gen_image", "x": 48, "y": 56},
    )

    graph = await svc.patch_graph(
        job.id,
        upsert_nodes=[{"id": "existing", "x": 800, "y": 420}],
        reason="agent_patch",
    )

    node = graph["nodes"][0]
    assert (node["x"], node["y"]) == (800.0, 420.0)


async def test_agent_init_reflows_duplicate_model_coordinates_into_one_row():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    graph = await svc.replace_graph(
        job.id,
        [
            {"id": "role-a", "kind": "text", "x": 0, "y": 0},
            {"id": "role-b", "kind": "text", "x": 0, "y": 0},
        ],
        [],
        reason="agent_init",
    )

    assert [(node["x"], node["y"]) for node in graph["nodes"]] == [
        (48.0, 56.0),
        (416.0, 56.0),
    ]


async def test_connect_and_delete_edge():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    a = await svc.upsert_node(job.id, {"kind": "gen_image"})
    b = await svc.upsert_node(job.id, {"kind": "gen_video"})
    a_id = next(n["id"] for n in a["nodes"] if n["kind"] == "gen_image")
    b_id = next(n["id"] for n in b["nodes"] if n["kind"] == "gen_video")

    graph = await svc.add_edge(job.id, a_id, b_id)
    assert graph["edges"] == [
        {
            "id": f"e_{a_id}_{b_id}",
            "from": a_id,
            "to": b_id,
            "fromPort": "image",
            "toPort": "first_frame",
        }
    ]

    # duplicate edge rejected
    with pytest.raises(ValueError, match="already exists"):
        await svc.add_edge(job.id, a_id, b_id)
    # unknown node rejected
    with pytest.raises(ValueError, match="unknown node"):
        await svc.add_edge(job.id, a_id, "missing")

    graph = await svc.delete_edge(job.id, f"e_{a_id}_{b_id}")
    assert graph["edges"] == []


async def test_delete_node_removes_incident_edges():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    a = await svc.upsert_node(job.id, {"kind": "gen_image"})
    b = await svc.upsert_node(job.id, {"kind": "gen_video"})
    a_id = next(n["id"] for n in a["nodes"] if n["kind"] == "gen_image")
    b_id = next(n["id"] for n in b["nodes"] if n["kind"] == "gen_video")
    await svc.add_edge(job.id, a_id, b_id)

    graph = await svc.delete_node(job.id, a_id)
    assert [n["id"] for n in graph["nodes"]] == [b_id]
    assert graph["edges"] == []


async def test_get_graph_and_replace_graph():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    await svc.replace_graph(
        job.id,
        [
            {"id": "a", "kind": "text", "prompt": "x"},
            {"id": "b", "kind": "tts", "prompt": ""},
        ],
        [{"from": "a", "to": "b"}],
    )
    graph = await svc.get_graph(job.id)
    assert graph["job_id"] == str(job.id)
    assert len(graph["nodes"]) == 2
    assert graph["nodes"][0]["prompt"] == "x"
    assert graph["edges"][0]["from"] == "a"


async def test_non_canvas_job_rejected():
    job = _make_job(work_mode="pipeline")
    session = _FakeSession(job)
    svc = CanvasService(session)

    with pytest.raises(ValueError, match="not canvas mode"):
        await svc.get_graph(job.id)


async def test_style_lock_is_not_created_implicitly_and_propagates_when_confirmed():
    job = _make_job()
    session = _FakeSession(job)
    svc = CanvasService(session)

    graph = await svc.upsert_node(
        job.id, {"kind": "gen_image", "prompt": "产品关键帧"}
    )
    assert graph.get("styleLock") is None
    assert graph["nodes"][0].get("styleLock") is None

    locked = await svc.set_style_lock(job.id, "写实电影感统一风格")
    assert locked["styleLock"] == "写实电影感统一风格"
    assert locked["nodes"][0]["styleLock"] == locked["styleLock"]

    new_graph = await svc.upsert_node(job.id, {"kind": "gen_video"})
    assert new_graph["nodes"][-1]["styleLock"] == locked["styleLock"]
