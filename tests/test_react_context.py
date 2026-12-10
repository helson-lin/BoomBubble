from boombuble.agents.react_context import VisualContextSelector, checkpoint_asset_refs


def _image_node(
    node_id: str,
    *,
    title: str = "",
    updated_at: str = "2026-01-01T00:00:00Z",
) -> dict[str, str]:
    return {
        "id": node_id,
        "kind": "gen_image",
        "title": title,
        "status": "success",
        "outputUri": f"file:///{node_id}.png",
        "updatedAt": updated_at,
    }


def test_explicit_image_is_selected_before_crowded_project_references():
    selected = VisualContextSelector(
        graph={"nodes": [], "edges": []},
        project_images=[f"https://cdn.example/old-{index}.png" for index in range(20)],
        turn_assets=[
            {
                "uri": "file:///current.png",
                "name": "current.png",
                "mime_type": "image/png",
            },
            {
                "uri": "file:///brief.pdf",
                "name": "brief.pdf",
                "mime_type": "application/pdf",
            },
        ],
    ).select()

    assert selected[0]["uri"] == "file:///current.png"
    assert selected[0]["selection_reason"] == "user_explicit_attachment"
    assert all(item["uri"] != "file:///brief.pdf" for item in selected)
    assert sum(item["source"] == "project_reference" for item in selected) == 2


def test_skill_reference_is_visible_but_ranked_after_explicit_attachment():
    selected = VisualContextSelector(
        graph={"nodes": [], "edges": []},
        turn_assets=[
            {
                "uri": "file:///skill.png",
                "kind": "image",
                "source": "skill_reference",
                "asset_id": "skill-asset",
            },
            {"uri": "file:///explicit.png", "kind": "image"},
        ],
    ).select()

    assert [item["uri"] for item in selected[:2]] == [
        "file:///explicit.png",
        "file:///skill.png",
    ]
    assert selected[1]["source"] == "skill_reference"
    assert selected[1]["selection_reason"] == "active_skill_reference"


def test_goal_target_and_upstream_are_selected_before_unrelated_recent_output():
    graph = {
        "nodes": [
            _image_node("source", title="人物参考", updated_at="2026-01-01T00:00:00Z"),
            _image_node("target", title="封面成片", updated_at="2026-01-02T00:00:00Z"),
            _image_node("recent", title="无关图", updated_at="2026-08-01T00:00:00Z"),
        ],
        "edges": [{"from": "source", "to": "target"}],
    }

    selected = VisualContextSelector(graph=graph, goal="请检查封面成片").select()

    assert [item["source_id"] for item in selected[:2]] == ["target", "source"]
    assert [item["selection_reason"] for item in selected[:2]] == [
        "requested_target",
        "upstream_of_target",
    ]


def test_large_graph_uses_bounded_recent_fallback_instead_of_resolving_every_output():
    nodes = [
        _image_node(
            f"node-{index}",
            updated_at=f"2026-01-{index + 1:02d}T00:00:00Z",
        )
        for index in range(20)
    ]

    selected = VisualContextSelector(
        graph={"nodes": nodes, "edges": []},
        project_images=[f"https://cdn.example/ref-{index}.png" for index in range(8)],
    ).select()

    assert len(selected) == 5
    assert [item["source_id"] for item in selected[:3]] == [
        "node-19",
        "node-18",
        "node-17",
    ]
    assert sum(item["source"] == "project_reference" for item in selected) == 2


def test_inspection_resolves_only_the_requested_media_node():
    selected = VisualContextSelector(
        graph={
            "nodes": [_image_node("inspect"), _image_node("other")],
            "edges": [],
        },
        project_images=["https://cdn.example/reference.png"],
        turn_assets=[{"uri": "file:///explicit.png", "kind": "image"}],
        inspection_node_id="inspect",
    ).select(inspection_only=True)

    assert [item["source_id"] for item in selected] == ["inspect"]
    assert selected[0]["selection_reason"] == "inspected_node"


def test_checkpoint_asset_refs_exclude_bytes_and_signed_url_parts():
    refs = checkpoint_asset_refs(
        [
            {"uri": "data:image/png;base64,private", "name": "private"},
            {
                "uri": "https://cdn.example/image.png?token=secret#preview",
                "name": "remote",
                "mime_type": "image/png",
                "asset_id": "asset-1",
                "source": "skill_reference",
            },
        ]
    )

    assert refs == [
        {
            "uri": "https://cdn.example/image.png",
            "name": "remote",
            "mime_type": "image/png",
            "kind": "",
            "asset_id": "asset-1",
            "source": "skill_reference",
        }
    ]
