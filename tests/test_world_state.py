from boombuble.agents.world_state import (
    project_source_texts,
    project_world_state,
    world_diff,
)


def test_world_projection_is_bounded_and_omits_prompt_bodies():
    graph = {
        "revision": 4,
        "nodes": [
            {
                "id": "hero",
                "kind": "gen_image",
                "title": "主视觉",
                "status": "success",
                "prompt": "很长的提示词" * 20,
                "outputUri": "jobs/j1/hero.png",
                "aspectRatio": "1:1",
            }
        ],
        "edges": [
            {
                "id": "e1",
                "from": "hero",
                "to": "clip",
                "fromPort": "image",
                "toPort": "first_frame",
            }
        ],
    }
    world = project_world_state(graph=graph, pending_node_ids=[])
    assert world["revision"] == 4
    assert world["nodes"][0]["has_output"] is True
    assert world["nodes"][0]["aspect_ratio"] == "1:1"
    assert "prompt" not in world["nodes"][0]


def test_world_diff_marks_terminal_task_and_unchanged_snapshots():
    first = project_world_state(
        graph={
            "revision": 1,
            "nodes": [{"id": "n1", "kind": "gen_image", "status": "idle"}],
            "edges": [],
        }
    )
    second = project_world_state(
        graph={
            "revision": 2,
            "nodes": [
                {
                    "id": "n1",
                    "kind": "gen_image",
                    "status": "success",
                    "outputUri": "x",
                }
            ],
            "edges": [],
        }
    )
    changed = world_diff(first, second)
    assert changed["changed"] is True
    assert changed["revision_changed"] is True
    assert "n1" in changed["nodes_updated"]
    unchanged = world_diff(second, second)
    assert unchanged["changed"] is False


def test_source_texts_keep_script_bodies_for_character_extraction():
    graph = {
        "nodes": [
            {
                "id": "script",
                "kind": "text",
                "title": "剧本",
                "content": "林默在雨夜追踪黑影。" * 10,
            },
            {"id": "hero", "kind": "gen_image", "title": "主视觉"},
        ]
    }
    sources = project_source_texts(graph)
    assert len(sources) == 1
    assert sources[0]["id"] == "script"
    assert "林默" in sources[0]["content"]
