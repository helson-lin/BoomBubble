"""Typed ports and compatibility validation for free-canvas graphs.

Edges created before ports existed are normalized deterministically from their
node kinds.  The normalized ``fromPort``/``toPort`` fields are persisted with
the graph so later edits and worker snapshots use the same connection
semantics.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PORT_TYPES = {
    "text",
    "image",
    "video",
    "audio",
    "prompt",
    "reference",
    "first_frame",
    "last_frame",
    "subtitle",
    "bgm",
    "voice",
    "mask",
    "breakdown",
    "storyboard",
    "qa",
    "experiment",
}


@dataclass(frozen=True)
class Port:
    name: str
    type: str
    multiple: bool = False


NODE_OUTPUTS: dict[str, tuple[Port, ...]] = {
    "image_asset": (Port("image", "image"),),
    "video_asset": (Port("video", "video"),),
    "text": (Port("text", "text"),),
    "gen_image": (Port("image", "image"),),
    "gen_video": (Port("video", "video"),),
    "tts": (Port("audio", "audio"),),
    "subtitle": (Port("subtitle", "subtitle"),),
    "bgm": (Port("bgm", "bgm"),),
    "timeline": (Port("video", "video"),),
    "remove_background": (Port("image", "image"),),
    "outpaint": (Port("image", "image"),),
    "upscale": (Port("image", "image"),),
    "inpaint": (Port("image", "image"),),
    "script_breakdown": (Port("breakdown", "breakdown"),),
    "storyboard": (Port("storyboard", "storyboard"),),
    "media_qa": (Port("qa", "qa"),),
    "variant_experiment": (Port("experiment", "experiment"),),
    "publish_video": (Port("video", "video"),),
}

NODE_INPUTS: dict[str, tuple[Port, ...]] = {
    "text": (Port("prompt", "prompt"),),
    "gen_image": (Port("prompt", "prompt"), Port("reference", "reference", True)),
    "gen_video": (
        Port("prompt", "prompt"),
        Port("first_frame", "first_frame"),
        Port("last_frame", "last_frame"),
        Port("reference", "reference", True),
    ),
    "tts": (Port("text", "text"),),
    "subtitle": (Port("text", "text"),),
    "bgm": (Port("audio", "audio"),),
    "timeline": (
        Port("video", "video", True),
        Port("voice", "voice"),
        Port("bgm", "bgm"),
        Port("subtitle", "subtitle"),
    ),
    "remove_background": (Port("image", "image"),),
    "outpaint": (Port("image", "image"),),
    "upscale": (Port("image", "image"),),
    "inpaint": (Port("image", "image"), Port("mask", "mask")),
    "script_breakdown": (Port("text", "text"),),
    "storyboard": (Port("breakdown", "breakdown"),),
    "media_qa": (Port("video", "video"),),
    "variant_experiment": (Port("video", "video", True),),
    "publish_video": (
        Port("video", "video"),
        Port("qa", "qa"),
        Port("experiment", "experiment"),
    ),
}

# Canonical node-kind sets consumed by manual canvas validation and Agent
# contract tests. Asset nodes are graph inputs, not executable operations.
CANVAS_NODE_KINDS = frozenset({*NODE_INPUTS, *NODE_OUTPUTS})
EXECUTABLE_NODE_KINDS = CANVAS_NODE_KINDS - {"image_asset", "video_asset"}

PORT_COMPATIBILITY: dict[str, tuple[str, ...]] = {
    "text": ("text", "prompt"),
    "image": ("image", "first_frame", "last_frame", "mask", "reference"),
    "video": ("video",),
    "audio": ("audio", "voice"),
    "bgm": ("bgm",),
    "subtitle": ("subtitle",),
    "breakdown": ("breakdown",),
    "storyboard": ("storyboard",),
    "qa": ("qa",),
    "experiment": ("experiment",),
}


class CanvasGraphValidationError(ValueError):
    """Structured graph validation failure suitable for a 422 response."""

    def __init__(self, code: str, message: str, *, edges: list[str] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.edges = list(edges or [])


def _kind(node: dict[str, Any]) -> str:
    return str(node.get("kind") or "").strip()


def _port_by_name(ports: tuple[Port, ...], name: str | None) -> Port | None:
    if name is None:
        return None
    return next((port for port in ports if port.name == name), None)


def _default_ports(
    source: dict[str, Any], target: dict[str, Any], edge: dict[str, Any], used: set[str]
) -> tuple[Port, Port]:
    outputs = NODE_OUTPUTS.get(_kind(source), ())
    inputs = NODE_INPUTS.get(_kind(target), ())
    output = _port_by_name(outputs, edge.get("fromPort") or edge.get("from_port"))
    if output is None:
        output = outputs[0] if outputs else None
    if output is None:
        raise CanvasGraphValidationError("unknown_node_kind", "上游节点没有可用输出端口")

    requested = edge.get("toPort") or edge.get("to_port")
    target_port = _port_by_name(inputs, requested)
    if target_port is None:
        candidates = list(PORT_COMPATIBILITY.get(output.type, ()))
        target_port = next(
            (
                port
                for name in candidates
                for port in inputs
                if port.name == name and (port.multiple or port.name not in used)
            ),
            None,
        )
    if target_port is None:
        raise CanvasGraphValidationError(
            "incompatible_ports",
            f"{_kind(source)} 输出 {output.name} 不能连接到 {_kind(target)} 的输入",
        )
    return output, target_port


def validate_and_normalize_graph(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate node kinds, endpoints, ports, cardinality and acyclic order."""

    node_map: dict[str, dict[str, Any]] = {}
    for node in nodes:
        if not isinstance(node, dict):
            raise CanvasGraphValidationError("invalid_node", "节点必须是对象")
        node_id = str(node.get("id") or "")
        kind = _kind(node)
        if not node_id:
            raise CanvasGraphValidationError("invalid_node", "节点缺少 id")
        if node_id in node_map:
            raise CanvasGraphValidationError("duplicate_node", f"节点 id 重复：{node_id}")
        if kind not in NODE_INPUTS and kind not in NODE_OUTPUTS:
            raise CanvasGraphValidationError("unknown_node_kind", f"不支持的节点类型：{kind}")
        node_map[node_id] = node

    normalized: list[dict[str, Any]] = []
    occupied: dict[tuple[str, str], set[str]] = {}
    seen_pairs: set[tuple[str, str]] = set()
    adjacency: dict[str, set[str]] = {node_id: set() for node_id in node_map}
    for raw in edges:
        if not isinstance(raw, dict):
            raise CanvasGraphValidationError("invalid_edge", "连线必须是对象")
        edge_id = str(raw.get("id") or "") or f"e_{raw.get('from')}_{raw.get('to')}"
        source_id = str(raw.get("from") or raw.get("fromNode") or "")
        target_id = str(raw.get("to") or raw.get("toNode") or "")
        if source_id not in node_map or target_id not in node_map:
            raise CanvasGraphValidationError(
                "unknown_edge_node", "连线引用了不存在的节点", edges=[edge_id]
            )
        if source_id == target_id:
            raise CanvasGraphValidationError("cycle", "画布不允许自循环", edges=[edge_id])
        pair = (source_id, target_id)
        if pair in seen_pairs:
            raise CanvasGraphValidationError(
                "duplicate_edge", "相同节点之间只能保留一条连线", edges=[edge_id]
            )
        seen_pairs.add(pair)
        used_names = {
            port_name
            for (occupied_node, port_name), sources in occupied.items()
            if occupied_node == target_id and sources
        }
        output, target_port = _default_ports(
            node_map[source_id], node_map[target_id], raw, used_names
        )
        if target_port.type not in PORT_COMPATIBILITY.get(output.type, ()):
            raise CanvasGraphValidationError(
                "incompatible_ports",
                f"输出 {output.type} 不能连接到输入 {target_port.type}",
                edges=[edge_id],
            )
        key = (target_id, target_port.name)
        used = occupied.setdefault(key, set())
        if not target_port.multiple and used:
            raise CanvasGraphValidationError(
                "input_already_connected",
                f"输入端口 {target_port.name} 只能连接一个上游节点",
                edges=[edge_id],
            )
        used.add(source_id)
        normalized.append(
            {
                "id": edge_id,
                "from": source_id,
                "to": target_id,
                "fromPort": output.name,
                "toPort": target_port.name,
            }
        )
        adjacency[source_id].add(target_id)

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visiting:
            raise CanvasGraphValidationError("cycle", "画布连线不能形成循环")
        if node_id in visited:
            return
        visiting.add(node_id)
        for child in adjacency[node_id]:
            visit(child)
        visiting.remove(node_id)
        visited.add(node_id)

    for node_id in node_map:
        visit(node_id)
    return list(nodes), normalized
