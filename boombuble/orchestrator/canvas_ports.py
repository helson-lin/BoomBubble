"""Typed ports and graph validation for the manual canvas.

The first versions of the canvas stored an edge as only ``from`` and ``to``.
That is still accepted, but the service now resolves the edge to an explicit
port pair before it is persisted.  Keeping the inference here makes legacy
graphs readable while ensuring every new save and every execution has the
same contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

PortDirection = Literal["input", "output"]
PortType = Literal[
    "text",
    "image",
    "video",
    "audio",
    "prompt",
    "reference",
    "first_frame",
    "last_frame",
]

PORT_TYPES: tuple[str, ...] = (
    "text",
    "image",
    "video",
    "audio",
    "prompt",
    "reference",
    "first_frame",
    "last_frame",
)


@dataclass(frozen=True)
class PortSpec:
    id: str
    type: PortType
    direction: PortDirection
    multiple: bool = False
    label: str = ""


_INPUT_PORTS: dict[str, tuple[PortSpec, ...]] = {
    "gen_image": (
        PortSpec("prompt", "prompt", "input", label="提示词"),
        PortSpec("reference", "reference", "input", multiple=True, label="参考图"),
    ),
    "gen_video": (
        PortSpec("prompt", "prompt", "input", label="提示词"),
        PortSpec("first_frame", "first_frame", "input", label="首帧"),
        PortSpec("last_frame", "last_frame", "input", label="尾帧"),
        PortSpec("reference", "reference", "input", multiple=True, label="参考素材"),
    ),
    "tts": (PortSpec("text", "text", "input", label="文本"),),
    "text": (),
}

_OUTPUT_PORTS: dict[str, tuple[PortSpec, ...]] = {
    "gen_image": (PortSpec("image", "image", "output", label="图片"),),
    "gen_video": (PortSpec("video", "video", "output", label="视频"),),
    "tts": (PortSpec("audio", "audio", "output", label="音频"),),
    "text": (PortSpec("text", "text", "output", label="文本"),),
}


class CanvasGraphValidationError(ValueError):
    """A graph contains one or more invalid nodes or typed connections."""

    def __init__(self, errors: list[dict[str, Any]]) -> None:
        self.errors = errors
        message = "; ".join(str(item.get("message") or "图校验失败") for item in errors)
        super().__init__(message or "canvas graph validation failed")


def node_ports(node: dict[str, Any], direction: PortDirection) -> tuple[PortSpec, ...]:
    """Return the declared ports for a node, including legacy-safe defaults."""

    kind = str(node.get("kind") or "")
    return (_INPUT_PORTS if direction == "input" else _OUTPUT_PORTS).get(kind, ())


def port_spec(node: dict[str, Any], port_id: str, direction: PortDirection) -> PortSpec | None:
    return next(
        (item for item in node_ports(node, direction) if item.id == str(port_id)),
        None,
    )


def _compatible(output_type: str, input_type: str) -> bool:
    if output_type == input_type:
        return True
    # Text is the only polymorphic value: it can fill either a free-form
    # prompt or a TTS text input. Images can fill a frame or reference port.
    return (output_type, input_type) in {
        ("text", "prompt"),
        ("image", "reference"),
        ("image", "first_frame"),
        ("image", "last_frame"),
        ("video", "reference"),
    }


def _edge_port_value(edge: dict[str, Any], *names: str) -> str | None:
    for name in names:
        value = edge.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def _preferred_input_port(
    source: dict[str, Any],
    target: dict[str, Any],
    existing_edges: list[dict[str, Any]],
) -> PortSpec | None:
    output = node_ports(source, "output")
    inputs = node_ports(target, "input")
    if not output or not inputs:
        return None
    output_type = output[0].type

    # A video's explicit mode is the legacy canvas's only frame-port signal.
    # Once that preferred single port is occupied, fall back to a multi-value
    # reference input instead of silently replacing the existing edge.
    if output_type == "image" and str(target.get("kind") or "") == "gen_video":
        mode = str(target.get("videoMode") or target.get("video_mode") or "first_frame")
        if mode == "reference":
            return next((item for item in inputs if item.id == "reference"), None)
        preferred_id = mode if mode in {"first_frame", "last_frame"} else "first_frame"
        preferred = next((item for item in inputs if item.id == preferred_id), None)
        if preferred is not None and (
            preferred.multiple
            or not any(str(edge.get("toPort") or "") == preferred.id for edge in existing_edges)
        ):
            return preferred
        reference = next((item for item in inputs if item.id == "reference"), None)
        if reference is not None:
            return reference

    # Text feeds a generation prompt before any other compatible input. This
    # keeps an old text -> image/video edge deterministic.
    if output_type == "text":
        for preferred_id in ("prompt", "text"):
            candidate = next((item for item in inputs if item.id == preferred_id), None)
            if candidate is not None and (
                candidate.multiple
                or not any(
                    str(edge.get("toPort") or "") == candidate.id
                    for edge in existing_edges
                )
            ):
                return candidate

    for candidate in inputs:
        if _compatible(output_type, candidate.type):
            if candidate.multiple or not any(
                str(edge.get("toPort") or "") == candidate.id for edge in existing_edges
            ):
                return candidate
    return None


def resolve_edge_ports(
    nodes_by_id: dict[str, dict[str, Any]],
    edge: dict[str, Any],
    existing_edges: list[dict[str, Any]] | None = None,
) -> dict[str, str] | None:
    """Resolve an edge to ``fromPort``/``toPort`` or return ``None``.

    ``None`` means that the endpoints do not have a compatible port. Explicit
    port ids are never guessed; this is important for first-frame/last-frame
    semantics and for API callers that bypass the browser.
    """

    source_id = str(edge.get("from") or "")
    target_id = str(edge.get("to") or "")
    source = nodes_by_id.get(source_id)
    target = nodes_by_id.get(target_id)
    if source is None or target is None:
        return None
    output = node_ports(source, "output")
    if not output:
        return None
    existing = list(existing_edges or [])
    from_port = _edge_port_value(edge, "fromPort", "from_port", "sourcePort", "source_port")
    to_port = _edge_port_value(edge, "toPort", "to_port", "targetPort", "target_port")
    source_port = output[0] if from_port is None else port_spec(source, from_port, "output")
    target_port = (
        _preferred_input_port(source, target, existing)
        if to_port is None
        else port_spec(target, to_port, "input")
    )
    if source_port is None or target_port is None:
        return None
    if not _compatible(source_port.type, target_port.type):
        return None
    return {"fromPort": source_port.id, "toPort": target_port.id}


def _error(
    code: str,
    message: str,
    *,
    edge: dict[str, Any] | None = None,
    node_ids: list[str] | None = None,
    port: str | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {"code": code, "message": message}
    if edge is not None:
        result["edge_id"] = str(edge.get("id") or "")
        result["node_ids"] = node_ids or [
            str(edge.get("from") or ""),
            str(edge.get("to") or ""),
        ]
    elif node_ids:
        result["node_ids"] = node_ids
    if port:
        result["port"] = port
    return result


def normalize_graph_edges(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Validate and normalize all edges, preserving legacy edge ids."""

    errors: list[dict[str, Any]] = []
    nodes_by_id: dict[str, dict[str, Any]] = {}
    for node in nodes:
        node_id = str(node.get("id") or "")
        if not node_id:
            errors.append(_error("node_id_required", "节点缺少 id"))
            continue
        if node_id in nodes_by_id:
            errors.append(
                _error(
                    "duplicate_node_id",
                    f"节点 id 重复：{node_id}",
                    node_ids=[node_id],
                )
            )
            continue
        if str(node.get("kind") or "") not in _INPUT_PORTS:
            errors.append(
                _error(
                    "unsupported_node_kind",
                    f"不支持的节点类型：{node.get('kind') or '（空）'}",
                    node_ids=[node_id],
                )
            )
            continue
        nodes_by_id[node_id] = node

    normalized: list[dict[str, Any]] = []
    pairs: set[tuple[str, str]] = set()
    edge_ids: set[str] = set()
    adjacency: dict[str, set[str]] = {node_id: set() for node_id in nodes_by_id}

    for raw in edges:
        if not isinstance(raw, dict):
            errors.append(_error("invalid_edge", "连线必须是对象"))
            continue
        source_id = str(raw.get("from") or "")
        target_id = str(raw.get("to") or "")
        edge_id = str(raw.get("id") or f"e_{source_id}_{target_id}")
        if source_id not in nodes_by_id or target_id not in nodes_by_id:
            errors.append(_error("unknown_node", "连线引用了不存在的节点", edge=raw))
            continue
        if source_id == target_id:
            errors.append(_error("self_loop", "不允许连接节点自身", edge=raw))
            continue
        if edge_id in edge_ids:
            errors.append(_error("duplicate_edge_id", f"连线 id 重复：{edge_id}", edge=raw))
            continue
        pair = (source_id, target_id)
        if pair in pairs:
            errors.append(_error("duplicate_edge", "相同节点之间不能重复连线", edge=raw))
            continue

        resolved = resolve_edge_ports(nodes_by_id, raw, normalized)
        if resolved is None:
            requested_to = _edge_port_value(raw, "toPort", "to_port", "targetPort", "target_port")
            errors.append(
                _error(
                    "incompatible_ports" if requested_to is None else "invalid_port",
                    "节点输出与目标输入类型不兼容"
                    if requested_to is None
                    else f"目标输入端口不存在或类型不兼容：{requested_to}",
                    edge=raw,
                    port=requested_to,
                )
            )
            continue
        to_port = resolved["toPort"]
        target_spec = port_spec(nodes_by_id[target_id], to_port, "input")
        if target_spec is None:
            errors.append(_error("invalid_port", "目标输入端口不存在", edge=raw, port=to_port))
            continue
        if not target_spec.multiple and any(
            str(item.get("to") or "") == target_id and str(item.get("toPort") or "") == to_port
            for item in normalized
        ):
            errors.append(
                _error(
                    "input_already_connected",
                    f"输入端口已连接：{target_spec.label or to_port}",
                    edge=raw,
                    node_ids=[target_id],
                    port=to_port,
                )
            )
            continue

        # The graph is a DAG. Check whether adding source -> target would make
        # target reachable from source already.
        stack = [target_id]
        seen = {target_id}
        while stack:
            current = stack.pop()
            for child in adjacency.get(current, set()):
                if child == source_id:
                    errors.append(_error("cycle", "连线会形成循环依赖", edge=raw))
                    stack = []
                    break
                if child not in seen:
                    seen.add(child)
                    stack.append(child)
            else:
                continue
            break
        else:
            adjacency.setdefault(source_id, set()).add(target_id)
            edge_ids.add(edge_id)
            pairs.add(pair)
            normalized.append(
                {
                    "id": edge_id,
                    "from": source_id,
                    "to": target_id,
                    **resolved,
                }
            )

    if errors:
        raise CanvasGraphValidationError(errors)
    return normalized


def validate_graph(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> None:
    """Raise :class:`CanvasGraphValidationError` when the graph is invalid."""

    normalize_graph_edges(nodes, edges)
