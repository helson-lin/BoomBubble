"""Deterministic World State projection and diff for the Coordinator loop.

Canvas revisions, durable tasks and the Turn Contract remain the write
authorities. This module only builds a bounded read model so the Coordinator
does not poll tools or replay raw observations.
"""

from __future__ import annotations

import json
from typing import Any

WORLD_CHAR_BUDGET = 6000
_STATUS_PRIORITY = {
    "failed": 0,
    "running": 1,
    "pending": 2,
    "idle": 3,
    "success": 4,
}


def _compact(value: Any, limit: int = 80) -> str:
    text = str(value or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _node_status(node: dict[str, Any]) -> str:
    return str(node.get("status") or "idle").strip().lower() or "idle"


def _has_output(node: dict[str, Any]) -> bool:
    kind = str(node.get("kind") or "")
    if kind == "text":
        return bool(node.get("content") or node.get("prompt"))
    return bool(node.get("outputUri") or node.get("remoteUrl") or node.get("artifactIds"))


def _node_summary(node: dict[str, Any]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "id": str(node.get("id") or ""),
        "kind": str(node.get("kind") or ""),
        "status": _node_status(node),
        "title": _compact(node.get("title"), 60),
        "has_output": _has_output(node),
    }
    ratio = str(node.get("aspectRatio") or node.get("aspect_ratio") or "").strip()
    if ratio:
        summary["aspect_ratio"] = ratio
    error = _compact(node.get("message") or node.get("error"), 120)
    if error and summary["status"] in {"failed", "cancelled", "canceled"}:
        summary["error"] = error
    kind = str(node.get("kind") or "")
    if kind == "text":
        body = _compact(node.get("content") or node.get("prompt"), 160)
        if body:
            summary["content"] = body
    return summary


def project_source_texts(
    graph: dict[str, Any] | None,
    *,
    max_nodes: int = 6,
    char_each: int = 1600,
) -> list[dict[str, str]]:
    """Return bounded script/text bodies the Coordinator can extract names from."""

    graph = graph if isinstance(graph, dict) else {}
    sources: list[dict[str, str]] = []
    for node in graph.get("nodes") or []:
        if not isinstance(node, dict) or str(node.get("kind") or "") != "text":
            continue
        body = str(node.get("content") or node.get("prompt") or "").strip()
        if not body:
            continue
        sources.append(
            {
                "id": str(node.get("id") or ""),
                "title": _compact(node.get("title"), 60),
                "content": body[:char_each],
            }
        )
        if len(sources) >= max_nodes:
            break
    return sources


def _task_summary(task: Any) -> dict[str, Any]:
    output = getattr(task, "output_json", None)
    output = output if isinstance(output, dict) else {}
    summary = {
        "task_id": str(getattr(task, "id", "") or ""),
        "node_id": str(getattr(task, "node_id", "") or ""),
        "status": str(getattr(task, "status", "") or ""),
        "error": _compact(getattr(task, "error_message", None) or output.get("message"), 160),
        "retryable": bool(output.get("retryable", False)),
    }
    for key in ("error_code", "error_category", "user_message"):
        value = output.get(key)
        if value:
            summary[key] = _compact(value, 200)
    return summary


def project_world_state(
    *,
    graph: dict[str, Any] | None,
    tasks: list[Any] | None = None,
    turn_node_ids: set[str] | None = None,
    pending_node_ids: list[str] | None = None,
    blocked: list[str] | None = None,
    phase: str = "coordinating",
) -> dict[str, Any]:
    """Build a Coordinator-facing canvas/task projection without media bytes."""

    graph = graph if isinstance(graph, dict) else {}
    raw_nodes = [item for item in graph.get("nodes") or [] if isinstance(item, dict)]
    raw_edges = [item for item in graph.get("edges") or [] if isinstance(item, dict)]
    focus = {str(item) for item in (turn_node_ids or set()) if str(item)}
    raw_nodes.sort(
        key=lambda node: (
            0 if str(node.get("id") or "") in focus else 1,
            _STATUS_PRIORITY.get(_node_status(node), 3),
            str(node.get("id") or ""),
        )
    )
    world: dict[str, Any] = {
        "revision": graph.get("revision"),
        "phase": phase,
        "node_count": len(raw_nodes),
        "edge_count": len(raw_edges),
        "nodes": [],
        "edges": [],
        "tasks": [],
        "pending_node_ids": [str(item) for item in (pending_node_ids or []) if str(item)][:40],
        "blocked": [str(item) for item in (blocked or []) if str(item)][:8],
        "truncated": {"nodes": 0, "edges": 0, "tasks": 0},
    }
    header = {key: world[key] for key in world if key != "truncated"}
    used = len(json.dumps(header, ensure_ascii=False))
    for node in raw_nodes:
        summary = _node_summary(node)
        encoded = len(json.dumps(summary, ensure_ascii=False))
        if used + encoded > WORLD_CHAR_BUDGET:
            world["truncated"]["nodes"] += 1
            continue
        world["nodes"].append(summary)
        used += encoded
    for edge in raw_edges:
        summary = {
            "id": str(edge.get("id") or ""),
            "from": str(edge.get("from") or ""),
            "to": str(edge.get("to") or ""),
            **({"from_port": edge.get("fromPort")} if edge.get("fromPort") else {}),
            **({"to_port": edge.get("toPort")} if edge.get("toPort") else {}),
        }
        encoded = len(json.dumps(summary, ensure_ascii=False))
        if used + encoded > WORLD_CHAR_BUDGET:
            world["truncated"]["edges"] += 1
            continue
        world["edges"].append(summary)
        used += encoded
    for task in list(tasks or [])[-20:]:
        summary = _task_summary(task)
        encoded = len(json.dumps(summary, ensure_ascii=False))
        if used + encoded > WORLD_CHAR_BUDGET:
            world["truncated"]["tasks"] += 1
            continue
        world["tasks"].append(summary)
        used += encoded
    return world


def world_diff(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
    """Return a compact delta. Empty diffs must not wake the Coordinator."""

    previous = previous if isinstance(previous, dict) else {}
    prev_nodes = {
        str(item.get("id") or ""): item
        for item in previous.get("nodes") or []
        if isinstance(item, dict) and item.get("id")
    }
    curr_nodes = {
        str(item.get("id") or ""): item
        for item in current.get("nodes") or []
        if isinstance(item, dict) and item.get("id")
    }
    added = [node_id for node_id in curr_nodes if node_id not in prev_nodes]
    updated: list[str] = []
    failed: list[str] = []
    for node_id, node in curr_nodes.items():
        prior = prev_nodes.get(node_id)
        if prior is None:
            continue
        if prior != node:
            updated.append(node_id)
        if node.get("status") in {"failed", "cancelled", "canceled"} and prior.get(
            "status"
        ) != node.get("status"):
            failed.append(node_id)
    prev_pending = [str(item) for item in previous.get("pending_node_ids") or []]
    curr_pending = [str(item) for item in current.get("pending_node_ids") or []]
    prev_tasks = {
        str(item.get("task_id") or ""): str(item.get("status") or "")
        for item in previous.get("tasks") or []
        if isinstance(item, dict)
    }
    terminal_tasks: list[dict[str, str]] = []
    for item in current.get("tasks") or []:
        if not isinstance(item, dict):
            continue
        task_id = str(item.get("task_id") or "")
        status = str(item.get("status") or "")
        terminal = status in {
            "success",
            "cached",
            "failed",
            "cancelled",
            "canceled",
            "skipped",
        }
        if terminal and prev_tasks.get(task_id) != status:
            terminal_tasks.append(
                {
                    "task_id": task_id,
                    "node_id": str(item.get("node_id") or ""),
                    "status": status,
                }
            )
    prev_blocked = list(previous.get("blocked") or [])
    curr_blocked = list(current.get("blocked") or [])
    diff = {
        "revision_changed": previous.get("revision") != current.get("revision"),
        "nodes_added": added[:40],
        "nodes_updated": updated[:40],
        "nodes_failed": failed[:40],
        "pending_changed": prev_pending != curr_pending,
        "blocked_changed": prev_blocked != curr_blocked,
        "tasks_terminal": terminal_tasks[:20],
    }
    diff["changed"] = any(
        (
            diff["revision_changed"],
            diff["nodes_added"],
            diff["nodes_updated"],
            diff["nodes_failed"],
            diff["pending_changed"],
            diff["blocked_changed"],
            diff["tasks_terminal"],
        )
    )
    return diff
