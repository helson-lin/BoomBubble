import pytest

from boombuble.orchestrator.canvas_ports import (
    CanvasGraphValidationError,
    validate_and_normalize_graph,
)


def _nodes(*kinds: str) -> list[dict[str, str]]:
    return [{"id": chr(ord("a") + index), "kind": kind} for index, kind in enumerate(kinds)]


def test_legacy_edges_are_inferred_to_typed_ports():
    nodes = _nodes("text", "gen_image", "gen_video", "tts")
    _, edges = validate_and_normalize_graph(
        nodes,
        [
            {"from": "a", "to": "b"},
            {"from": "b", "to": "c"},
            {"from": "a", "to": "d"},
        ],
    )
    assert [(edge["fromPort"], edge["toPort"]) for edge in edges] == [
        ("text", "prompt"),
        ("image", "first_frame"),
        ("text", "text"),
    ]


def test_video_frame_ports_are_explicit_and_single_use():
    nodes = _nodes("gen_image", "gen_image", "gen_video")
    _, edges = validate_and_normalize_graph(
        nodes,
        [
            {"from": "a", "to": "c", "toPort": "first_frame"},
            {"from": "b", "to": "c", "toPort": "last_frame"},
        ],
    )
    assert [edge["toPort"] for edge in edges] == ["first_frame", "last_frame"]

    with pytest.raises(CanvasGraphValidationError) as error:
        validate_and_normalize_graph(
            nodes,
            [
                {"from": "a", "to": "c", "toPort": "first_frame"},
                {"from": "b", "to": "c", "toPort": "first_frame"},
            ],
        )
    assert error.value.code == "input_already_connected"


def test_incompatible_audio_and_video_connections_are_rejected():
    with pytest.raises(CanvasGraphValidationError) as error:
        validate_and_normalize_graph(
            _nodes("tts", "gen_video"), [{"from": "a", "to": "b"}]
        )
    assert error.value.code == "incompatible_ports"


def test_uploaded_media_nodes_are_output_only_sources():
    _, edges = validate_and_normalize_graph(
        _nodes("image_asset", "upscale", "video_asset", "timeline"),
        [{"from": "a", "to": "b"}, {"from": "c", "to": "d"}],
    )
    assert [(edge["fromPort"], edge["toPort"]) for edge in edges] == [
        ("image", "image"),
        ("video", "video"),
    ]

    with pytest.raises(CanvasGraphValidationError) as error:
        validate_and_normalize_graph(
            _nodes("gen_image", "image_asset"), [{"from": "a", "to": "b"}]
        )
    assert error.value.code == "incompatible_ports"


def test_invalid_endpoint_and_cycle_return_structured_errors():
    with pytest.raises(CanvasGraphValidationError) as missing:
        validate_and_normalize_graph(_nodes("text"), [{"from": "a", "to": "missing"}])
    assert missing.value.code == "unknown_edge_node"

    with pytest.raises(CanvasGraphValidationError) as cycle:
        validate_and_normalize_graph(
            _nodes("text", "text"),
            [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}],
        )
    assert cycle.value.code == "cycle"
