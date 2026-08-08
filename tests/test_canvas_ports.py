from boombuble.orchestrator.canvas_ports import (
    CanvasGraphValidationError,
    normalize_graph_edges,
    resolve_edge_ports,
)


def image(node_id: str) -> dict[str, str]:
    return {"id": node_id, "kind": "gen_image"}


def video(node_id: str, mode: str = "first_frame") -> dict[str, str]:
    return {"id": node_id, "kind": "gen_video", "videoMode": mode}


def test_legacy_media_edge_is_migrated_to_first_frame_port():
    nodes = [image("image"), video("video")]
    edges = normalize_graph_edges(nodes, [{"id": "legacy", "from": "image", "to": "video"}])

    assert edges == [
        {
            "id": "legacy",
            "from": "image",
            "to": "video",
            "fromPort": "image",
            "toPort": "first_frame",
        }
    ]


def test_video_last_frame_and_reference_modes_choose_the_declared_port():
    nodes = [image("image"), video("last", "last_frame"), video("reference", "reference")]
    assert resolve_edge_ports(
        {item["id"]: item for item in nodes},
        {"from": "image", "to": "last"},
        [],
    ) == {"fromPort": "image", "toPort": "last_frame"}
    assert resolve_edge_ports(
        {item["id"]: item for item in nodes},
        {"from": "image", "to": "reference"},
        [],
    ) == {"fromPort": "image", "toPort": "reference"}


def test_text_and_tts_are_typed_and_media_to_audio_is_rejected():
    nodes = [
        {"id": "text", "kind": "text"},
        {"id": "tts", "kind": "tts"},
        image("image"),
    ]
    normalized = normalize_graph_edges(
        nodes,
        [{"from": "text", "to": "tts"}],
    )
    assert normalized[0]["fromPort"] == "text"
    assert normalized[0]["toPort"] == "text"

    try:
        normalize_graph_edges(nodes, [{"from": "image", "to": "tts"}])
    except CanvasGraphValidationError as exc:
        assert exc.errors[0]["code"] == "incompatible_ports"
    else:
        raise AssertionError("image -> tts must be rejected")


def test_single_frame_input_and_cycles_are_rejected_with_structured_errors():
    nodes = [image("a"), image("b"), video("video")]
    try:
        normalize_graph_edges(
            nodes,
            [
                {"from": "a", "to": "video", "toPort": "first_frame"},
                {"from": "b", "to": "video", "toPort": "first_frame"},
            ],
        )
    except CanvasGraphValidationError as exc:
        assert exc.errors[0]["code"] == "input_already_connected"
        assert "video" in exc.errors[0]["node_ids"]
    else:
        raise AssertionError("single frame port must not accept two inputs")

    try:
        normalize_graph_edges(
            [{"id": "a", "kind": "text"}, {"id": "b", "kind": "tts"}],
            [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}],
        )
    except CanvasGraphValidationError as exc:
        assert exc.errors[0]["code"] in {"incompatible_ports", "cycle"}
    else:
        raise AssertionError("a cyclic graph must be rejected")
