"""Durable server-owned execution tasks for manual and Agent canvas work."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from boombuble.agents.media_usage import MEDIA_RESERVATION_KEY, AgentMediaReservation
from boombuble.agents.run_lifecycle import (
    link_agent_run_task,
    schedule_agent_resumes_for_task,
)
from boombuble.assets import register_artifact_asset
from boombuble.config import get_settings
from boombuble.db.models import Artifact, JobTask, JobTaskAttempt, Project, VideoJob
from boombuble.media.visual_style import looks_like_character_reference
from boombuble.orchestrator.canvas import CanvasService, node_configuration_binding
from boombuble.orchestrator.canvas_ports import (
    EXECUTABLE_NODE_KINDS,
    validate_and_normalize_graph,
)
from boombuble.orchestrator.node_execution import NodeExecutionRequest, NodeExecutionResult
from boombuble.orchestrator.run_snapshot import build_run_snapshot, resolve_execution_request
from boombuble.outbox import record_canvas_dispatch
from boombuble.provider_config import refresh_provider_overrides
from boombuble.schemas.enums import ArtifactType, TaskStatus

CANVAS_TERMINAL = {
    TaskStatus.SUCCESS.value,
    TaskStatus.FAILED.value,
    TaskStatus.CANCELLED.value,
    TaskStatus.CACHED.value,
    TaskStatus.SKIPPED.value,
}
CANVAS_SUCCESS = {
    TaskStatus.SUCCESS.value,
    TaskStatus.CACHED.value,
    TaskStatus.SKIPPED.value,
}
CANVAS_LEASE_SECONDS = 120
NON_EXECUTABLE_CANVAS_KINDS = {"image_asset", "video_asset"}


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _node_field(node: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = str(node.get(key) or "").strip()
        if value:
            return value
    return ""


def _node_media_uri(node: dict[str, Any], candidate: dict[str, Any] | None = None) -> str:
    from boombuble.media.uri_resolver import as_storage_uri

    source = candidate or {}
    raw = (
        _node_field(source, "outputUri", "output_uri", "remoteUrl", "remote_url")
        or _node_field(node, "outputUri", "output_uri", "remoteUrl", "remote_url")
        or _node_field(source, "previewUrl", "preview_url")
        or _node_field(node, "previewUrl", "preview_url")
    )
    return as_storage_uri(raw)


def _node_text(node: dict[str, Any]) -> str:
    return _node_field(node, "content", "prompt")


def _has_usable_output(node: dict[str, Any]) -> bool:
    kind = str(node.get("kind") or "")
    if kind in {"text", "subtitle"} and _node_text(node):
        return True
    if str(node.get("status") or "") != TaskStatus.SUCCESS.value:
        return False
    return bool(_node_media_uri(node) or node.get("artifactIds"))


def _node_media_versions(
    node: dict[str, Any], *, include_all_variants: bool, include_artifact_provenance: bool
) -> list[dict[str, str]]:
    """Return selected output, or every real variant for experiment nodes."""

    variants = [item for item in node.get("variants") or [] if isinstance(item, dict)]
    selected = next(
        (
            item
            for item in variants
            if str(item.get("id") or "") == str(node.get("selectedVariantId") or "")
        ),
        None,
    )
    candidates = variants if include_all_variants and variants else [selected or {}]
    node_artifact_ids = [str(item) for item in node.get("artifactIds") or [] if item]
    values: list[dict[str, str]] = []
    seen: set[str] = set()
    for candidate in candidates:
        uri = _node_media_uri(node, candidate)
        if not uri or uri in seen:
            continue
        seen.add(uri)
        values.append(
            {
                "uri": uri,
                "variant_id": str(candidate.get("id") or ""),
                "artifact_id": str(
                    candidate.get("artifactId")
                    or (
                        node_artifact_ids[0]
                        if include_artifact_provenance
                        and not variants
                        and node_artifact_ids
                        else ""
                    )
                ),
            }
        )
    return values


def _input_media_item(
    *,
    media: dict[str, str],
    port: str,
    kind: str,
    node_id: str,
) -> dict[str, str]:
    """Preserve the legacy media shape unless variant provenance is real."""

    item = {
        "uri": media["uri"],
        "port": port,
        "kind": kind,
        "node_id": node_id,
    }
    if media["variant_id"]:
        item["variant_id"] = media["variant_id"]
    if media["artifact_id"]:
        item["artifact_id"] = media["artifact_id"]
    return item


async def validate_professional_input_provenance(
    session: AsyncSession,
    request: NodeExecutionRequest,
) -> None:
    """Require publish gate documents to come from successful canvas tasks."""

    if request.kind != "publish_video":
        return
    expected = {
        "qa": (ArtifactType.QA.value, "media_qa"),
        "experiment": (ArtifactType.VARIANT_MANIFEST.value, "variant_experiment"),
    }
    for item in request.input_media:
        if not isinstance(item, dict) or item.get("port") not in expected:
            continue
        port = str(item["port"])
        artifact_type, producer_kind = expected[port]
        try:
            artifact_id = uuid.UUID(str(item.get("artifact_id") or ""))
            job_id = uuid.UUID(request.job_id)
        except ValueError as exc:
            raise ValueError(f"发布节点的 {port} 输入缺少可验证产物身份") from exc
        artifact = await session.get(Artifact, artifact_id)
        if (
            artifact is None
            or artifact.job_id != job_id
            or artifact.artifact_type != artifact_type
            or artifact.task_id is None
            or artifact.uri != str(item.get("uri") or "")
        ):
            raise ValueError(f"发布节点的 {port} 输入不是当前项目的真实产物")
        producer = await session.get(JobTask, artifact.task_id)
        if (
            producer is None
            or producer.job_id != job_id
            or producer.kind != producer_kind
            or producer.status not in {TaskStatus.SUCCESS.value, TaskStatus.CACHED.value}
        ):
            raise ValueError(f"发布节点的 {port} 输入没有成功的生产任务")


def resolve_execution_scope(
    graph: dict[str, Any],
    scope: str,
    node_ids: list[str],
    *,
    root_node_ids: list[str] | None = None,
) -> list[str]:
    """Validate and order the authoritative server-side execution scope."""

    if scope not in {"selected", "all", "downstream"}:
        raise ValueError("invalid canvas execution scope")
    nodes, edges = validate_and_normalize_graph(
        list(graph.get("nodes") or []), list(graph.get("edges") or [])
    )
    by_id = {str(node.get("id") or ""): node for node in nodes}
    requested = list(dict.fromkeys(str(node_id) for node_id in node_ids if str(node_id)))
    roots = list(
        dict.fromkeys(
            str(node_id)
            for node_id in (root_node_ids if root_node_ids is not None else requested)
            if str(node_id)
        )
    )
    missing = [node_id for node_id in [*requested, *roots] if node_id not in by_id]
    if missing:
        raise ValueError(f"canvas nodes not found: {', '.join(missing)}")
    explicitly_locked = [node_id for node_id in requested if by_id[node_id].get("locked")]
    if explicitly_locked:
        raise ValueError("节点已锁定，请先解锁再运行：" + ", ".join(explicitly_locked))

    if scope == "all":
        included = set(by_id)
    else:
        included = set(roots if scope == "downstream" else requested)
        if scope == "downstream":
            if not included:
                raise ValueError("downstream canvas execution requires a root node")
            changed = True
            while changed:
                changed = False
                for edge in edges:
                    source = str(edge.get("from") or "")
                    target = str(edge.get("to") or "")
                    if source in included and target not in included:
                        included.add(target)
                        changed = True

    for node_id in included:
        node = by_id[node_id]
        if node.get("locked") and not _has_usable_output(node):
            raise ValueError(f"锁定节点「{node.get('title') or node_id}」尚无可用结果")

    runnable = {
        node_id
        for node_id in included
        if str(by_id[node_id].get("kind") or "") in EXECUTABLE_NODE_KINDS
        and not by_id[node_id].get("locked")
    }
    for edge in edges:
        target = str(edge.get("to") or "")
        source = str(edge.get("from") or "")
        if target not in runnable or source in runnable:
            continue
        parent = by_id[source]
        if not _has_usable_output(parent):
            raise ValueError(f"外部依赖「{parent.get('title') or source}」尚无可用结果")

    indegree = {node_id: 0 for node_id in runnable}
    children: dict[str, list[str]] = {node_id: [] for node_id in runnable}
    for edge in edges:
        source = str(edge.get("from") or "")
        target = str(edge.get("to") or "")
        if source in runnable and target in runnable:
            indegree[target] += 1
            children[source].append(target)
    position = {str(node.get("id") or ""): index for index, node in enumerate(nodes)}
    ready = sorted(
        (node_id for node_id, count in indegree.items() if count == 0),
        key=position.__getitem__,
    )
    ordered: list[str] = []
    while ready:
        node_id = ready.pop(0)
        ordered.append(node_id)
        for child in children[node_id]:
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
                ready.sort(key=position.__getitem__)
    if len(ordered) != len(runnable):
        raise ValueError("画布存在循环依赖，无法批量运行")

    # The current Dashboard sends its resolved runnable set.  Requiring the
    # same set prevents a forged `all`/`downstream` label from silently
    # expanding paid work while the server remains the ordering authority.
    if set(requested) != set(ordered):
        raise ValueError("canvas execution scope does not match the current graph")
    return ordered


def _dependency_spec(graph: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    node_id = str(node.get("id") or "")
    kind = str(node.get("kind") or "")
    has_explicit_text = bool(str(node.get("content") or node.get("prompt") or ""))
    return {
        "dependencies_resolved": False,
        "incoming": [
            {
                "node_id": str(edge.get("from") or ""),
                "port": str(edge.get("toPort") or edge.get("to_port") or "input"),
            }
            for edge in graph.get("edges") or []
            if str(edge.get("to") or "") == node_id
        ],
        "prompt_from_upstream": (not str(node.get("prompt") or "") and kind != "text"),
        "content_from_upstream": kind == "subtitle" and not has_explicit_text,
        "explicit_prompt": str(node.get("prompt") or ""),
        "video_mode": node.get("videoMode"),
    }


def _refresh_request_dependencies(
    request: NodeExecutionRequest,
    graph: dict[str, Any],
    orchestration: dict[str, Any],
) -> NodeExecutionRequest:
    """Refresh only upstream-derived fields while preserving approved config."""

    by_id = {
        str(node.get("id") or ""): node
        for node in graph.get("nodes") or []
        if isinstance(node, dict)
    }
    parent_uris: list[str] = []
    parent_artifact_ids: list[str] = []
    parent_texts: list[str] = []
    input_media: list[dict[str, Any]] = []
    character_parent_count = 0
    for dependency in orchestration.get("incoming") or []:
        if not isinstance(dependency, dict):
            continue
        parent_id = str(dependency.get("node_id") or "")
        parent = by_id.get(parent_id)
        if parent is None:
            raise ValueError(f"canvas dependency not found: {parent_id}")
        versions = _node_media_versions(
            parent,
            include_all_variants=request.kind == "variant_experiment",
            include_artifact_provenance=request.kind
            in {
                "media_qa",
                "variant_experiment",
                "publish_video",
            },
        )
        for media in versions:
            uri = media["uri"]
            if uri not in parent_uris:
                parent_uris.append(uri)
            input_media.append(
                _input_media_item(
                    media=media,
                    port=str(dependency.get("port") or "input"),
                    kind=str(parent.get("kind") or ""),
                    node_id=parent_id,
                )
            )
            if media["artifact_id"]:
                parent_artifact_ids.append(media["artifact_id"])
        if not any(media["artifact_id"] for media in versions):
            parent_artifact_ids.extend(
                str(item) for item in parent.get("artifactIds") or [] if item
            )
        text = _node_text(parent)
        if text:
            parent_texts.append(text)
        if parent.get("kind") == "gen_image" and (
            parent.get("referenceRole") == "character"
            or looks_like_character_reference(parent.get("title"), parent.get("prompt"))
        ):
            character_parent_count += 1
    for uri in request.reference_uris:
        if uri and uri not in parent_uris:
            parent_uris.append(uri)
    prompt = str(orchestration.get("explicit_prompt") or request.prompt or "")
    if orchestration.get("prompt_from_upstream") and parent_texts:
        prompt = parent_texts[0]
    content = request.content
    if orchestration.get("content_from_upstream"):
        content = parent_texts[0] if parent_texts else ""
    video_mode = orchestration.get("video_mode")
    if (
        request.kind == "gen_video"
        and character_parent_count >= 2
        and video_mode in {None, "", "first_frame"}
    ):
        video_mode = "reference"
    clip_order = [str(item) for item in request.operation_config.get("clip_order") or []]
    if clip_order:
        position = {node_id: index for index, node_id in enumerate(clip_order)}
        input_media.sort(
            key=lambda item: (
                0 if item.get("port") == "video" else 1,
                position.get(str(item.get("node_id") or ""), len(position)),
            )
        )
    return request.model_copy(
        update={
            "prompt": prompt,
            "content": content,
            "parent_uris": parent_uris,
            "parent_artifact_ids": sorted(set(parent_artifact_ids)),
            "input_media": input_media,
            "required_reference_count": character_parent_count,
            "video_mode": video_mode,
        }
    )


def canvas_task_out(task: JobTask) -> dict[str, Any]:
    attempts = sorted(task.__dict__.get("attempts", []) or [], key=lambda item: item.attempt_no)
    input_json = getattr(task, "input_json", {})
    snapshot = (input_json or {}).get("snapshot") if isinstance(input_json, dict) else None
    provider_snapshot = dict((snapshot or {}).get("provider") or {})
    output_json = dict(task.output_json or {})
    duration_ms = None
    if task.started_at and task.ended_at:
        duration_ms = max(0, int((task.ended_at - task.started_at).total_seconds() * 1000))
    return {
        "id": str(task.id),
        "source": task.source,
        "node_id": task.node_id or "",
        "kind": task.kind or "",
        "batch_id": str(task.batch_id) if task.batch_id else None,
        "batch_sequence": int(task.batch_sequence or 0),
        "run_scope": task.run_scope or "selected",
        "status": task.status,
        "progress": int(task.progress or 0),
        "stage": task.stage,
        "created_at": task.created_at,
        "started_at": task.started_at,
        "finished_at": task.ended_at,
        "cancel_requested_at": task.cancel_requested_at,
        "cancellation_mode": task.cancellation_mode,
        "cancellable": task.status in {TaskStatus.PENDING.value, TaskStatus.RUNNING.value},
        "retryable": bool(
            output_json.get(
                "retryable",
                task.status in {TaskStatus.FAILED.value, TaskStatus.CANCELLED.value},
            )
        ),
        "retry_of_task_id": str(task.retry_of_task_id) if task.retry_of_task_id else None,
        "error": task.error_message,
        "input_fingerprint": (snapshot or {}).get("input_fingerprint")
        or (input_json or {}).get("input_fingerprint"),
        "provider": provider_snapshot.get("name"),
        "model": provider_snapshot.get("model"),
        "config_version": int(provider_snapshot.get("config_version") or 0),
        "input_snapshot": dict(snapshot or {}),
        "duration_ms": duration_ms,
        "cost_cny": output_json.get("cost_cny"),
        "error_code": output_json.get("error_code"),
        "error_category": output_json.get("error_category"),
        "user_message": output_json.get("user_message"),
        "provider_request_id": output_json.get("provider_request_id"),
        "output": output_json,
        "attempts": [
            {
                "attempt_no": attempt.attempt_no,
                "status": attempt.status,
                "worker_id": attempt.worker_id,
                "started_at": attempt.started_at,
                "finished_at": attempt.finished_at,
                "error": attempt.error_message,
            }
            for attempt in attempts
        ],
    }


class CanvasTaskService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _locked_job(self, job_id: uuid.UUID) -> VideoJob:
        project_id = await self.session.scalar(
            select(VideoJob.project_id).where(VideoJob.id == job_id)
        )
        if project_id is None:
            raise LookupError("job not found")
        await self.session.execute(
            select(Project.id).where(Project.id == project_id).with_for_update()
        )
        job = await self.session.scalar(
            select(VideoJob).where(VideoJob.id == job_id).with_for_update()
        )
        if job is None:
            raise LookupError("job not found")
        if ((job.meta or {}).get("work_mode") or "pipeline") not in {"free", "agent"}:
            raise ValueError("job is not canvas mode")
        return job

    async def list(self, job_id: uuid.UUID) -> list[JobTask]:
        return list(
            (
                await self.session.scalars(
                    select(JobTask)
                    .where(JobTask.job_id == job_id, JobTask.source.in_(["manual", "agent"]))
                    .options(selectinload(JobTask.attempts))
                    .order_by(JobTask.queued_at.desc(), JobTask.batch_sequence)
                )
            ).all()
        )

    async def restore_result(self, job_id: uuid.UUID, task_id: uuid.UUID) -> dict[str, Any]:
        """Restore a terminal task's durable node result without invoking a provider."""

        task = await self.get(job_id, task_id, lock=True)
        if task.status not in {TaskStatus.SUCCESS.value, TaskStatus.CACHED.value}:
            raise ValueError("canvas task has no restorable result")
        stored_patch = dict((task.output_json or {}).get("node_patch") or {})
        if not stored_patch or str(stored_patch.get("id") or "") != str(task.node_id or ""):
            raise ValueError("canvas task result is unavailable")
        canvas = CanvasService(self.session)
        runtime_fields = {
            "status",
            "message",
            "artifactIds",
            "previewUrl",
            "previewKind",
            "outputUri",
            "remoteUrl",
            "variants",
            "selectedVariantId",
            "content",
            "inputFingerprint",
            "provider",
            "model",
            "configVersion",
        }
        patch = {key: value for key, value in stored_patch.items() if key in runtime_fields}
        patch.update(
            {
                "id": str(task.node_id),
                "kind": str(task.kind),
                "status": TaskStatus.SUCCESS.value,
                "cacheHit": False,
                "restoredFromTaskId": str(task.id),
                "message": "已恢复历史结果",
                "runHistory": list(stored_patch.get("runHistory") or []),
            }
        )
        restored = await canvas.restore_task_result(job_id, str(task.node_id or ""), patch)
        if restored["status"] != "applied":
            raise LookupError("canvas node not found")
        patch = dict(restored.get("patch") or patch)
        await self.session.commit()
        return patch

    async def rerun_from_history(
        self,
        job_id: uuid.UUID,
        task_id: uuid.UUID,
        *,
        client_request_id: str,
        created_by_user_id: uuid.UUID | None,
    ) -> JobTask:
        """Create a new immutable task from an old execution snapshot."""

        original = await self.get(job_id, task_id, lock=True)
        existing = await self.session.scalar(
            select(JobTask).where(
                JobTask.job_id == job_id,
                JobTask.client_request_id == client_request_id,
                JobTask.batch_sequence == 0,
            )
        )
        if existing is not None:
            return existing
        request_data = {
            key: value
            for key, value in dict(original.input_json or {}).items()
            if key not in {"force", "snapshot", "input_fingerprint"}
        }
        request = NodeExecutionRequest.model_validate(request_data)
        original_snapshot = (
            dict((original.input_json or {}).get("snapshot") or {})
            if isinstance(original.input_json, dict)
            else {}
        )
        original_provider_snapshot = (
            dict(original_snapshot.get("provider") or {})
            if isinstance(original_snapshot.get("provider"), dict)
            else None
        )
        job = await self._locked_job(job_id)
        _batch, tasks = await self.enqueue_requests(
            job,
            [request],
            scope="history",
            force=True,
            client_request_id=client_request_id,
            created_by_user_id=created_by_user_id,
            source=original.source,
            retry_of_task_id=original.id,
            provider_snapshots=[original_provider_snapshot],
        )
        return tasks[0]

    async def get(self, job_id: uuid.UUID, task_id: uuid.UUID, *, lock: bool = False) -> JobTask:
        stmt = (
            select(JobTask)
            .where(
                JobTask.id == task_id,
                JobTask.job_id == job_id,
                JobTask.source.in_(["manual", "agent"]),
            )
            .options(selectinload(JobTask.attempts))
        )
        if lock:
            stmt = stmt.with_for_update()
        task = await self.session.scalar(stmt)
        if task is None:
            raise LookupError("canvas task not found")
        return task

    @staticmethod
    def request_from_node(
        *, job: VideoJob, graph: dict[str, Any], node: dict[str, Any]
    ) -> NodeExecutionRequest:
        node_id = str(node.get("id") or "")
        kind = str(node.get("kind") or "text")
        if kind in NON_EXECUTABLE_CANVAS_KINDS:
            raise ValueError("素材节点仅作为输入或输出，不能直接运行")
        incoming_edges = [
            edge for edge in graph.get("edges") or [] if str(edge.get("to") or "") == node_id
        ]
        parents = {str(edge.get("from") or "") for edge in incoming_edges}
        parent_uris: list[str] = []
        parent_artifact_ids: list[str] = []
        parent_texts: list[str] = []
        input_media: list[dict[str, Any]] = []
        for candidate in graph.get("nodes") or []:
            if str(candidate.get("id") or "") not in parents:
                continue
            edge = next(
                (
                    item
                    for item in incoming_edges
                    if str(item.get("from") or "") == str(candidate.get("id") or "")
                ),
                {},
            )
            versions = _node_media_versions(
                candidate,
                include_all_variants=kind == "variant_experiment",
                include_artifact_provenance=kind
                in {
                    "media_qa",
                    "variant_experiment",
                    "publish_video",
                },
            )
            for media in versions:
                uri = media["uri"]
                if uri not in parent_uris:
                    parent_uris.append(uri)
                input_media.append(
                    _input_media_item(
                        media=media,
                        port=str(edge.get("toPort") or edge.get("to_port") or "input"),
                        kind=str(candidate.get("kind") or ""),
                        node_id=str(candidate.get("id") or ""),
                    )
                )
                if media["artifact_id"]:
                    parent_artifact_ids.append(media["artifact_id"])
            if not any(media["artifact_id"] for media in versions):
                parent_artifact_ids.extend(
                    str(item) for item in candidate.get("artifactIds") or [] if item
                )
            text = _node_text(candidate)
            if text:
                parent_texts.append(text)
        for uri in node.get("referenceUris") or []:
            if uri and str(uri) not in parent_uris:
                parent_uris.append(str(uri))
        prompt = str(node.get("prompt") or "")
        if not prompt and parent_texts and kind != "text":
            prompt = parent_texts[0]
        meta = dict(job.meta or {})
        character_parent_count = sum(
            1
            for candidate in graph.get("nodes") or []
            if str(candidate.get("id") or "") in parents
            and candidate.get("kind") == "gen_image"
            and (
                candidate.get("referenceRole") == "character"
                or looks_like_character_reference(candidate.get("title"), candidate.get("prompt"))
            )
        )
        video_mode = node.get("videoMode")
        if (
            kind == "gen_video"
            and character_parent_count >= 2
            and video_mode
            in {
                None,
                "",
                "first_frame",
            }
        ):
            video_mode = "reference"
        operation_config = dict(node.get("operationConfig") or {})
        if kind == "timeline" and node.get("aspectRatio"):
            operation_config["aspect_ratio"] = str(node["aspectRatio"])
        for source_key, target_key in (
            ("bgmVolume", "bgm_volume"),
            ("burnSubtitles", "burn_subtitles"),
            ("targetDurationSec", "target_duration_sec"),
            ("scaleFactor", "scale_factor"),
            ("expandPixels", "expand_pixels"),
            ("fillMode", "fill_mode"),
            ("backgroundThreshold", "background_threshold"),
            ("repairRadius", "repair_radius"),
        ):
            if node.get(source_key) is not None:
                operation_config[target_key] = node[source_key]
        clip_order = [str(item) for item in operation_config.get("clip_order") or []]
        if clip_order:
            position = {node_id: index for index, node_id in enumerate(clip_order)}
            original = {id(item): index for index, item in enumerate(input_media)}
            input_media.sort(
                key=lambda item: (
                    0 if item.get("port") == "video" else 1,
                    position.get(str(item.get("node_id") or ""), len(position)),
                    original[id(item)],
                )
            )
        return NodeExecutionRequest(
            job_id=str(job.id),
            version=int(job.current_version or 1),
            node_id=node_id,
            kind=kind,
            prompt=prompt,
            content=(
                str(node.get("content") or prompt)
                if kind in {"text", "subtitle"}
                else None
            ),
            parent_uris=parent_uris,
            parent_artifact_ids=sorted(set(parent_artifact_ids)),
            reference_uris=sorted({str(uri) for uri in node.get("referenceUris") or [] if uri}),
            input_media=input_media,
            operation_config=operation_config,
            product_brief=dict(job.product_brief or {}),
            model=node.get("model")
            or (
                meta.get("image_model")
                if kind == "gen_image"
                else meta.get("video_model")
                if kind == "gen_video"
                else None
            ),
            provider=(
                node.get("provider")
                if kind in {"tts", "remove_background", "outpaint", "upscale", "inpaint"}
                else node.get("modelProvider")
            ),
            voice=node.get("voice"),
            duration_sec=node.get("durationSec"),
            aspect_ratio=node.get("aspectRatio"),
            image_size=node.get("imageSize"),
            video_resolution=node.get("videoResolution"),
            video_mode=video_mode,
            style_lock=node.get("styleLock") or graph.get("styleLock"),
            required_reference_count=character_parent_count,
            camera_control=node.get("cameraControl"),
            variant_count=int(node.get("variantCount") or 1),
        )

    async def enqueue_nodes(
        self,
        job_id: uuid.UUID,
        node_ids: list[str],
        *,
        scope: str,
        force: bool,
        client_request_id: str,
        created_by_user_id: uuid.UUID | None,
        source: str = "manual",
        root_node_ids: list[str] | None = None,
    ) -> tuple[uuid.UUID, list[JobTask]]:
        job = await self._locked_job(job_id)
        existing = list(
            (
                await self.session.scalars(
                    select(JobTask)
                    .where(
                        JobTask.job_id == job_id,
                        JobTask.client_request_id == client_request_id,
                    )
                    .options(selectinload(JobTask.attempts))
                    .order_by(JobTask.batch_sequence)
                )
            ).all()
        )
        if existing:
            return existing[0].batch_id, existing
        graph = await CanvasService(self.session).get_graph(job_id)
        by_id = {str(node.get("id") or ""): node for node in graph.get("nodes") or []}
        ordered_node_ids = resolve_execution_scope(
            graph,
            scope,
            node_ids,
            root_node_ids=root_node_ids,
        )
        requests = [
            self.request_from_node(job=job, graph=graph, node=by_id[node_id])
            for node_id in ordered_node_ids
        ]
        dependency_specs = [_dependency_spec(graph, by_id[node_id]) for node_id in ordered_node_ids]
        return await self.enqueue_requests(
            job,
            requests,
            scope=scope,
            force=force,
            client_request_id=client_request_id,
            created_by_user_id=created_by_user_id,
            source=source,
            dependency_specs=dependency_specs,
            execution_graph=graph,
        )

    async def enqueue_explicit(
        self,
        job_id: uuid.UUID,
        request: NodeExecutionRequest,
        *,
        force: bool,
        client_request_id: str,
        created_by_user_id: uuid.UUID | None,
        source: str,
        agent_run_id: uuid.UUID | None = None,
        agent_media_reservation: dict[str, Any] | None = None,
    ) -> JobTask:
        job = await self._locked_job(job_id)
        existing = await self.session.scalar(
            select(JobTask).where(
                JobTask.job_id == job_id,
                JobTask.client_request_id == client_request_id,
                JobTask.batch_sequence == 0,
            )
        )
        if existing is not None:
            return existing
        graph = await CanvasService(self.session).get_graph(job_id)
        resolved = resolve_execution_scope(graph, "selected", [request.node_id])
        node = next(
            item
            for item in graph.get("nodes") or []
            if str(item.get("id") or "") == request.node_id
        )
        if resolved != [request.node_id] or str(node.get("kind") or "") != request.kind:
            raise ValueError("canvas execution request does not match the current node")
        _batch, tasks = await self.enqueue_requests(
            job,
            [request],
            scope="selected",
            force=force,
            client_request_id=client_request_id,
            created_by_user_id=created_by_user_id,
            source=source,
            agent_run_id=agent_run_id,
            agent_media_reservations=[agent_media_reservation],
            execution_graph=graph,
        )
        return tasks[0]

    async def enqueue_requests(
        self,
        job: VideoJob,
        requests: list[NodeExecutionRequest],
        *,
        scope: str,
        force: bool,
        client_request_id: str,
        created_by_user_id: uuid.UUID | None,
        source: str,
        retry_of_task_id: uuid.UUID | None = None,
        agent_run_id: uuid.UUID | None = None,
        dependency_specs: list[dict[str, Any]] | None = None,
        provider_snapshots: list[dict[str, Any] | None] | None = None,
        agent_media_reservations: list[dict[str, Any] | None] | None = None,
        execution_graph: dict[str, Any] | None = None,
    ) -> tuple[uuid.UUID, list[JobTask]]:
        if isinstance(self.session, AsyncSession):
            # Snapshot construction must see the database-managed Provider
            # state in every API/Agent process, not whichever cache happened
            # to be populated earlier in this worker.
            await refresh_provider_overrides(self.session)
            execution_graph = await CanvasService(self.session).ensure_node_execution_ids(job.id)
        batch_id = uuid.uuid4()
        tasks: list[JobTask] = []
        now = _utcnow()
        for sequence, request in enumerate(requests):
            task_id = uuid.uuid4()
            queued_provider_snapshot = (
                provider_snapshots[sequence]
                if provider_snapshots and sequence < len(provider_snapshots)
                else None
            )
            request = resolve_execution_request(
                request,
                provider_snapshot=queued_provider_snapshot,
            )
            input_json = request.model_dump(mode="json")
            input_json["force"] = force
            snapshot = build_run_snapshot(
                request,
                force=force,
                provider_snapshot=queued_provider_snapshot,
            )
            input_json["snapshot"] = snapshot
            input_json["input_fingerprint"] = snapshot["input_fingerprint"]
            reservation = (
                agent_media_reservations[sequence]
                if agent_media_reservations and sequence < len(agent_media_reservations)
                else None
            )
            if source == "agent" and isinstance(reservation, dict):
                input_json[MEDIA_RESERVATION_KEY] = AgentMediaReservation.from_payload(
                    reservation,
                    fallback_outputs=request.variant_count,
                ).to_payload()
            orchestration = dict(
                dependency_specs[sequence]
                if dependency_specs and sequence < len(dependency_specs)
                else {}
            )
            if execution_graph is not None:
                binding = node_configuration_binding(
                    list(execution_graph.get("nodes") or []),
                    list(execution_graph.get("edges") or []),
                    request.node_id,
                )
                if binding is None:
                    raise ValueError(f"canvas node not found: {request.node_id}")
                orchestration["node_binding"] = binding
            # Upstream output URIs are resolved immediately before first
            # claim. Target configuration remains pinned by node_binding.
            orchestration["dependencies_resolved"] = False
            input_json["orchestration"] = orchestration
            task = JobTask(
                id=task_id,
                job_id=job.id,
                task_name=f"canvas:{task_id}",
                agent_name="canvas_worker",
                source=source,
                node_id=request.node_id,
                kind=request.kind,
                batch_id=batch_id,
                batch_sequence=sequence,
                run_scope=scope,
                client_request_id=client_request_id,
                created_by_user_id=created_by_user_id,
                agent_run_id=agent_run_id,
                retry_of_task_id=retry_of_task_id,
                status=TaskStatus.PENDING.value,
                version=1,
                input_json=input_json,
                progress=0,
                stage="queued",
                queued_at=now,
            )
            self.session.add(task)
            await record_canvas_dispatch(self.session, task_id)
            tasks.append(task)
        for task in {item.id: item for item in tasks}.values():
            await link_agent_run_task(
                self.session,
                run_id=agent_run_id,
                task=task,
            )
        await self.session.commit()
        for task in tasks:
            await self.session.refresh(task)
        return batch_id, tasks

    async def _reusable_task(
        self,
        task: JobTask,
        fingerprint: str,
        statuses: set[str],
    ) -> JobTask | None:
        if not fingerprint:
            return None
        conditions = [
            JobTask.job_id == task.job_id,
            JobTask.node_id == task.node_id,
            JobTask.id != task.id,
            JobTask.source.in_(["manual", "agent"]),
            JobTask.status.in_(sorted(statuses)),
            JobTask.input_json["input_fingerprint"].astext == fingerprint,
            (
                JobTask.batch_id != task.batch_id
                if task.batch_id is not None
                else JobTask.batch_id.is_not(None)
            ),
        ]
        if statuses & {TaskStatus.PENDING.value, TaskStatus.RUNNING.value}:
            # Waiting on a newer peer can form a cross-batch cycle where both
            # tasks remain pending forever. Terminal results are safe to reuse
            # regardless of queue order; active reuse must point strictly back.
            conditions.append(
                or_(
                    JobTask.queued_at < task.queued_at,
                    and_(
                        JobTask.queued_at == task.queued_at,
                        JobTask.id < task.id,
                    ),
                )
            )
        return await self.session.scalar(
            select(JobTask).where(*conditions).order_by(JobTask.queued_at.desc())
        )

    async def _finish_pending_without_run(
        self,
        task: JobTask,
        reason: str,
        *,
        error_code: str,
    ) -> None:
        task.status = TaskStatus.SKIPPED.value
        task.stage = "skipped"
        task.progress = 0
        task.error_message = reason[:2000]
        task.output_json = {
            **dict(task.output_json or {}),
            "error_code": error_code,
            "user_message": reason,
            "retryable": False,
            "provider_invoked": False,
            "cost_cny": 0.0,
        }
        task.ended_at = _utcnow()
        await self._skip_downstream(task, reason)
        resume_task_id = task.id if task.source == "agent" else None
        await self.session.commit()
        if resume_task_id is not None:
            await schedule_agent_resumes_for_task(self.session, resume_task_id)
            await self.session.commit()

    @staticmethod
    def _history_payload(
        task: JobTask,
        snapshot: dict[str, Any],
        patch: dict[str, Any],
        *,
        status: str,
        message: str,
        cost_cny: float | None,
    ) -> dict[str, Any]:
        provider = dict(snapshot.get("provider") or {})
        return {
            "status": status,
            "input_fingerprint": str(snapshot.get("input_fingerprint") or ""),
            "provider": provider.get("name"),
            "model": provider.get("model"),
            "config_version": int(provider.get("config_version") or 0),
            "message": message,
            "variants": patch.get("variants"),
            "selected_variant_id": patch.get("selectedVariantId"),
            "artifact_ids": list(patch.get("artifactIds") or []),
            "output_uri": patch.get("outputUri"),
            "remote_url": patch.get("remoteUrl"),
            "preview_kind": patch.get("previewKind"),
            "content": patch.get("content"),
            "task_id": str(task.id),
            "duration_ms": (
                max(0, int((_utcnow() - task.started_at).total_seconds() * 1000))
                if task.started_at
                else None
            ),
            "cost_cny": cost_cny,
            "snapshot": snapshot,
        }

    async def _finish_from_cache(
        self,
        task: JobTask,
        source_task: JobTask,
        snapshot: dict[str, Any],
    ) -> None:
        source_output = dict(source_task.output_json or {})
        source_patch = dict(source_output.get("node_patch") or {})
        patch = {
            **source_patch,
            "id": str(task.node_id or ""),
            "kind": str(task.kind or source_patch.get("kind") or "text"),
            "status": TaskStatus.SUCCESS.value,
            "message": "已使用缓存结果",
            "inputFingerprint": snapshot.get("input_fingerprint"),
            "cacheHit": True,
            "cacheSourceTaskId": str(source_task.id),
        }
        provider = dict(snapshot.get("provider") or {})
        patch.update(
            {
                "provider": provider.get("name"),
                "model": provider.get("model"),
                "configVersion": int(provider.get("config_version") or 0),
            }
        )
        task.status = TaskStatus.CACHED.value
        task.progress = 100
        task.stage = "cached"
        task.error_message = None
        task.ended_at = _utcnow()
        writeback = await CanvasService(self.session).apply_task_result(
            task.job_id,
            str(task.node_id or ""),
            task.id,
            patch,
            history=self._history_payload(
                task,
                snapshot,
                patch,
                status=TaskStatus.CACHED.value,
                message="已使用缓存结果",
                cost_cny=0.0,
            ),
        )
        applied_patch = dict(writeback.get("patch") or patch)
        task.output_json = {
            **source_output,
            "cost_cny": 0.0,
            "cache_source_task_id": str(source_task.id),
            "node_patch": applied_patch,
            "canvas_writeback": {"status": writeback["status"]},
        }
        if writeback["status"] == "applied" and task.batch_id is not None:
            next_task = await self.session.scalar(
                select(JobTask).where(
                    JobTask.batch_id == task.batch_id,
                    JobTask.batch_sequence == int(task.batch_sequence or 0) + 1,
                    JobTask.status == TaskStatus.PENDING.value,
                )
            )
            if next_task is not None:
                await record_canvas_dispatch(self.session, next_task.id, redelivery=True)
        elif writeback["status"] != "applied":
            await self._skip_downstream(task, "cached result target is no longer current")
        resume_task_id = task.id if task.source == "agent" else None
        await self.session.commit()
        if resume_task_id is not None:
            await schedule_agent_resumes_for_task(self.session, resume_task_id)
            await self.session.commit()

    async def claim(self, task_id: uuid.UUID, worker_id: str | None = None) -> JobTask | None:
        task = await self.session.scalar(
            select(JobTask).where(JobTask.id == task_id).with_for_update()
        )
        if task is None or task.source not in {"manual", "agent"}:
            return None
        if task.status != TaskStatus.PENDING.value or task.cancel_requested_at is not None:
            return None
        if task.batch_id and task.batch_sequence:
            prior = await self.session.scalar(
                select(JobTask).where(
                    JobTask.batch_id == task.batch_id,
                    JobTask.batch_sequence == task.batch_sequence - 1,
                )
            )
            if prior is None:
                await self._finish_pending_without_run(
                    task,
                    "batch predecessor is missing",
                    error_code="batch_predecessor_missing",
                )
                return None
            if prior.status not in CANVAS_SUCCESS:
                if prior.status in CANVAS_TERMINAL:
                    await self._finish_pending_without_run(
                        task,
                        "batch predecessor did not complete successfully",
                        error_code="batch_predecessor_failed",
                    )
                else:
                    task.stage = "waiting_batch"
                return None
        job = await self.session.get(VideoJob, task.job_id)
        if job is None:
            await self._finish_pending_without_run(
                task, "canvas job no longer exists", error_code="canvas_job_missing"
            )
            return None
        await self.session.execute(
            select(Project.id).where(Project.id == job.project_id).with_for_update()
        )
        input_json = dict(task.input_json or {})
        force = bool(input_json.get("force"))
        orchestration = dict(input_json.get("orchestration") or {})
        snapshot = (
            dict(input_json.get("snapshot") or {})
            if isinstance(input_json.get("snapshot"), dict)
            else {}
        )
        request = NodeExecutionRequest.model_validate(input_json)
        expected_binding = str(orchestration.get("node_binding") or "")
        should_refresh_dependencies = (
            "dependencies_resolved" in orchestration
            and not orchestration.get("dependencies_resolved")
        ) or bool(
            task.batch_id and task.batch_sequence and not orchestration.get("dependencies_resolved")
        )
        graph: dict[str, Any] | None = None
        if expected_binding or should_refresh_dependencies:
            graph = await CanvasService(self.session).get_graph(task.job_id)
        if expected_binding and graph is not None:
            if (
                node_configuration_binding(
                    list(graph.get("nodes") or []),
                    list(graph.get("edges") or []),
                    str(task.node_id or ""),
                )
                != expected_binding
            ):
                await self._finish_pending_without_run(
                    task,
                    "canvas task target changed after enqueue",
                    error_code="canvas_node_stale",
                )
                return None
        if should_refresh_dependencies and graph is not None:
            if not any(
                str(item.get("id") or "") == str(task.node_id or "")
                for item in graph.get("nodes") or []
            ):
                await self._finish_pending_without_run(
                    task,
                    "canvas node was removed before execution",
                    error_code="canvas_node_missing",
                )
                return None
            try:
                if orchestration:
                    request = _refresh_request_dependencies(request, graph, orchestration)
                else:
                    # Compatibility for tasks queued before dependency metadata
                    # existed. New tasks never re-read target configuration.
                    node = next(
                        item
                        for item in graph.get("nodes") or []
                        if str(item.get("id") or "") == str(task.node_id or "")
                    )
                    request = self.request_from_node(job=job, graph=graph, node=node)
            except ValueError as exc:
                await self._finish_pending_without_run(
                    task,
                    str(exc),
                    error_code="canvas_dependency_missing",
                )
                return None
            orchestration["dependencies_resolved"] = True
            snapshot = build_run_snapshot(
                request,
                force=force,
                provider_snapshot=(dict(snapshot.get("provider") or {}) if snapshot else None),
            )
            input_json = {
                **request.model_dump(mode="json"),
                "force": force,
                "snapshot": snapshot,
                "input_fingerprint": snapshot["input_fingerprint"],
                "orchestration": orchestration,
            }
            if isinstance((task.input_json or {}).get(MEDIA_RESERVATION_KEY), dict):
                input_json[MEDIA_RESERVATION_KEY] = dict(
                    task.input_json[MEDIA_RESERVATION_KEY]
                )
            # Keep the ORM value detached from the local orchestration dict.
            # Later adding run_fenced must become a new JSON assignment so
            # SQLAlchemy persists it instead of mutating its history snapshot.
            task.input_json = {
                **input_json,
                "orchestration": dict(orchestration),
            }

        fingerprint = str(input_json.get("input_fingerprint") or "")
        if not force and fingerprint:
            reusable = await self._reusable_task(
                task,
                fingerprint,
                {TaskStatus.SUCCESS.value, TaskStatus.CACHED.value},
            )
            if reusable is not None and isinstance(
                (reusable.output_json or {}).get("node_patch"), dict
            ):
                fence = await CanvasService(self.session).mark_task_running(
                    task.job_id,
                    str(task.node_id or ""),
                    task.id,
                    require_existing=bool(orchestration.get("run_fenced")),
                )
                if fence == "busy":
                    task.stage = "waiting_node"
                    return None
                if fence != "applied":
                    await self._finish_pending_without_run(
                        task,
                        "节点已锁定，请先解锁再运行"
                        if fence == "locked"
                        else "canvas task target changed before cached result writeback"
                        if fence == "stale"
                        else "canvas node was removed before cached result writeback",
                        error_code=(
                            "canvas_node_locked"
                            if fence == "locked"
                            else "canvas_node_stale"
                            if fence == "stale"
                            else "canvas_node_missing"
                        ),
                    )
                    return None
                orchestration["run_fenced"] = True
                task.input_json = {
                    **input_json,
                    "orchestration": dict(orchestration),
                }
                await self._finish_from_cache(task, reusable, snapshot)
                return None
            active_reuse = await self._reusable_task(
                task,
                fingerprint,
                {TaskStatus.PENDING.value, TaskStatus.RUNNING.value},
            )
            if active_reuse is not None:
                task.stage = "waiting_reuse"
                return None

        running = int(
            await self.session.scalar(
                select(func.count(JobTask.id))
                .join(VideoJob, VideoJob.id == JobTask.job_id)
                .where(
                    VideoJob.project_id == job.project_id,
                    JobTask.source.in_(["manual", "agent"]),
                    JobTask.status == TaskStatus.RUNNING.value,
                )
            )
            or 0
        )
        if running >= get_settings().canvas_project_concurrency:
            task.stage = "waiting_capacity"
            return None
        fence = await CanvasService(self.session).mark_task_running(
            task.job_id,
            str(task.node_id or ""),
            task.id,
            require_existing=bool(orchestration.get("run_fenced")),
        )
        if fence == "busy":
            task.stage = "waiting_node"
            return None
        if fence != "applied":
            await self._finish_pending_without_run(
                task,
                "节点已锁定，请先解锁再运行"
                if fence == "locked"
                else "canvas task target changed before retry"
                if fence == "stale"
                else "canvas node was removed before execution",
                error_code=(
                    "canvas_node_locked"
                    if fence == "locked"
                    else "canvas_node_stale"
                    if fence == "stale"
                    else "canvas_node_missing"
                ),
            )
            return None
        orchestration["run_fenced"] = True
        task.input_json = {
            **input_json,
            "orchestration": dict(orchestration),
        }
        attempt_no = (
            int(
                await self.session.scalar(
                    select(func.coalesce(func.max(JobTaskAttempt.attempt_no), 0)).where(
                        JobTaskAttempt.task_id == task.id
                    )
                )
                or 0
            )
            + 1
        )
        token = uuid.uuid4().hex
        now = _utcnow()
        task.status = TaskStatus.RUNNING.value
        task.lease_token = token
        task.started_at = now
        task.stage = "running"
        task.progress = max(1, int(task.progress or 0))
        task.error_message = None
        self.session.add(
            JobTaskAttempt(
                task_id=task.id,
                attempt_no=attempt_no,
                worker_id=worker_id,
                status="running",
                started_at=now,
                heartbeat_at=now,
                lease_expires_at=now + timedelta(seconds=CANVAS_LEASE_SECONDS),
            )
        )
        await self.session.commit()
        await self.session.refresh(task)
        return task

    async def heartbeat(self, task_id: uuid.UUID, lease_token: str) -> bool:
        task = await self.session.scalar(
            select(JobTask).where(
                JobTask.id == task_id,
                JobTask.status == TaskStatus.RUNNING.value,
                JobTask.lease_token == lease_token,
            )
        )
        if task is None:
            return False
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(JobTaskAttempt.task_id == task_id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is None:
            return False
        now = _utcnow()
        attempt.heartbeat_at = now
        attempt.lease_expires_at = now + timedelta(seconds=CANVAS_LEASE_SECONDS)
        await self.session.commit()
        return True

    async def _skip_downstream(self, task: JobTask, reason: str) -> None:
        if task.batch_id is None:
            return
        now = _utcnow()
        await self.session.execute(
            update(JobTask)
            .where(
                JobTask.batch_id == task.batch_id,
                JobTask.batch_sequence > int(task.batch_sequence or 0),
                JobTask.status == TaskStatus.PENDING.value,
            )
            .values(
                status=TaskStatus.SKIPPED.value,
                stage="skipped",
                error_message=reason[:2000],
                output_json={"provider_invoked": False, "cost_cny": 0.0},
                ended_at=now,
            )
        )

    async def _release_task_fence(self, task: JobTask) -> bool:
        orchestration = (
            dict((task.input_json or {}).get("orchestration") or {})
            if isinstance(task.input_json, dict)
            else {}
        )
        if not orchestration.get("run_fenced"):
            return False
        return await CanvasService(self.session).release_task_fence(
            task.job_id, str(task.node_id or ""), task.id
        )

    async def cancel(self, job_id: uuid.UUID, task_id: uuid.UUID) -> JobTask:
        task = await self.get(job_id, task_id, lock=True)
        if task.status in CANVAS_TERMINAL:
            return task
        now = _utcnow()
        task.cancel_requested_at = task.cancel_requested_at or now
        task.cancellation_mode = "logical"
        task.status = TaskStatus.CANCELLED.value
        task.stage = "cancelled"
        task.ended_at = now
        task.lease_token = None
        if task.started_at is None:
            task.output_json = {
                **dict(task.output_json or {}),
                "provider_invoked": False,
                "cost_cny": 0.0,
            }
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(JobTaskAttempt.task_id == task.id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is not None:
            attempt.status = "cancelled"
            attempt.finished_at = now
            attempt.lease_expires_at = None
        await self._release_task_fence(task)
        await self._skip_downstream(task, "blocked by cancelled batch task")
        resume_task_id = task.id if task.source == "agent" else None
        await record_canvas_dispatch(self.session, task.id, control="cancel")
        await self.session.commit()
        if resume_task_id is not None:
            await schedule_agent_resumes_for_task(self.session, resume_task_id)
            await self.session.commit()
        # API adapters serialize the returned row immediately. AsyncSession
        # expires attributes on commit, so refresh explicitly instead of
        # triggering an implicit async load from synchronous attribute access.
        await self.session.refresh(task)
        return task

    async def retry(
        self,
        job_id: uuid.UUID,
        task_id: uuid.UUID,
        *,
        client_request_id: str,
        created_by_user_id: uuid.UUID | None,
    ) -> JobTask:
        original = await self.get(job_id, task_id, lock=True)
        existing = await self.session.scalar(
            select(JobTask).where(
                JobTask.job_id == job_id,
                JobTask.client_request_id == client_request_id,
                JobTask.batch_sequence == 0,
            )
        )
        if existing is not None:
            return existing
        if original.status not in {TaskStatus.FAILED.value, TaskStatus.CANCELLED.value}:
            raise ValueError("canvas task is not retryable")
        new_id = uuid.uuid4()
        retry_input = dict(original.input_json or {})
        retry_orchestration = dict(retry_input.get("orchestration") or {})
        retry_orchestration.pop("run_fenced", None)
        retry_orchestration["dependencies_resolved"] = False
        retry_input["orchestration"] = retry_orchestration
        task = JobTask(
            id=new_id,
            job_id=job_id,
            task_name=f"canvas:{new_id}",
            agent_name="canvas_worker",
            source=original.source,
            node_id=original.node_id,
            kind=original.kind,
            batch_id=uuid.uuid4(),
            batch_sequence=0,
            run_scope=original.run_scope,
            client_request_id=client_request_id,
            created_by_user_id=created_by_user_id,
            retry_of_task_id=original.id,
            status=TaskStatus.PENDING.value,
            version=1,
            input_json=retry_input,
            progress=0,
            stage="queued",
            queued_at=_utcnow(),
        )
        self.session.add(task)
        await record_canvas_dispatch(self.session, new_id)
        await self.session.commit()
        await self.session.refresh(task)
        return task

    async def complete(
        self, task_id: uuid.UUID, lease_token: str, result: NodeExecutionResult
    ) -> bool:
        task = await self.session.scalar(
            select(JobTask).where(JobTask.id == task_id).with_for_update()
        )
        if (
            task is None
            or task.status != TaskStatus.RUNNING.value
            or task.lease_token != lease_token
            or task.cancel_requested_at is not None
        ):
            await self.session.rollback()
            return False
        job = await self.session.get(VideoJob, task.job_id)
        artifact_ids: list[str] = []
        for index, artifact in enumerate(result.artifacts):
            row = Artifact(
                job_id=task.job_id,
                task_id=task.id,
                dedupe_key=f"canvas:{task.id}:{index}",
                artifact_type=artifact.get("artifact_type") or "cover",
                uri=artifact.get("uri") or "",
                version=int(job.current_version or 1),
                variant_index=int(artifact.get("variant_index") or index),
                meta=artifact.get("metadata") or {},
            )
            self.session.add(row)
            await self.session.flush()
            await register_artifact_asset(self.session, row, job)
            artifact_ids.append(str(row.id))
        patch = result.patch_with_artifacts(artifact_ids)
        snapshot = task.input_json.get("snapshot") if isinstance(task.input_json, dict) else None
        if isinstance(snapshot, dict):
            provider_snapshot = dict(snapshot.get("provider") or {})
            patch.update(
                {
                    "inputFingerprint": snapshot.get("input_fingerprint"),
                    "provider": provider_snapshot.get("name"),
                    "model": provider_snapshot.get("model"),
                    "configVersion": int(provider_snapshot.get("config_version") or 0),
                    "cacheHit": False,
                }
            )
        task.status = TaskStatus.SUCCESS.value
        task.progress = 100
        task.stage = "completed"
        task.ended_at = _utcnow()
        token = task.lease_token
        task.lease_token = None
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(JobTaskAttempt.task_id == task.id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is not None:
            attempt.status = "success"
            attempt.finished_at = _utcnow()
            attempt.lease_expires_at = None
        writeback = await CanvasService(self.session).apply_task_result(
            task.job_id,
            str(task.node_id or ""),
            task.id,
            patch,
            # Fail closed for pre-migration running tasks as well. A durable
            # task may write only when the project-scoped fence still exists.
            require_fence=True,
            history=(
                self._history_payload(
                    task,
                    snapshot,
                    patch,
                    status=TaskStatus.SUCCESS.value,
                    message=str(result.output.get("message") or ""),
                    cost_cny=result.output.get("cost_cny"),
                )
                if isinstance(snapshot, dict)
                else None
            ),
        )
        applied_patch = dict(writeback.get("patch") or patch)
        task.output_json = {
            **result.output,
            "artifact_ids": artifact_ids,
            "node_patch": applied_patch,
            "canvas_writeback": {"status": writeback["status"]},
        }
        if writeback["status"] == "applied" and task.batch_id is not None:
            next_task = await self.session.scalar(
                select(JobTask).where(
                    JobTask.batch_id == task.batch_id,
                    JobTask.batch_sequence == int(task.batch_sequence or 0) + 1,
                    JobTask.status == TaskStatus.PENDING.value,
                )
            )
            if next_task is not None:
                await record_canvas_dispatch(self.session, next_task.id, redelivery=True)
        elif writeback["status"] != "applied":
            await self._skip_downstream(task, "task result target is no longer current")
        resume_task_id = task.id if task.source == "agent" else None
        # Task, artifacts and the conditional immutable graph revision commit
        # together. Missing/replaced nodes retain history without being recreated.
        await self.session.commit()
        if resume_task_id is not None:
            await schedule_agent_resumes_for_task(self.session, resume_task_id)
            await self.session.commit()
        return token == lease_token

    async def fail(
        self,
        task_id: uuid.UUID,
        lease_token: str,
        error: str,
        *,
        diagnostics: dict[str, Any] | None = None,
    ) -> bool:
        task = await self.session.scalar(
            select(JobTask).where(JobTask.id == task_id).with_for_update()
        )
        if (
            task is None
            or task.status != TaskStatus.RUNNING.value
            or task.lease_token != lease_token
        ):
            await self.session.rollback()
            return False
        now = _utcnow()
        safe_diagnostics = dict(diagnostics or {})
        if safe_diagnostics.get("provider_task_id"):
            task.provider_task_id = str(safe_diagnostics["provider_task_id"])
        no_provider_cost = (
            {"provider_invoked": False, "cost_cny": 0.0}
            if safe_diagnostics.get("provider_invoked") is False
            else {}
        )
        task.output_json = {
            **dict(task.output_json or {}),
            **{
                key: safe_diagnostics.get(key)
                for key in (
                    "error_code",
                    "error_category",
                    "retryable",
                    "auto_retry",
                    "user_message",
                    "provider_request_id",
                    "provider_task_id",
                )
                if safe_diagnostics.get(key) is not None
            },
            **no_provider_cost,
        }
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(JobTaskAttempt.task_id == task.id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if (
            safe_diagnostics.get("auto_retry") is True
            and attempt is not None
            and attempt.attempt_no < get_settings().canvas_task_max_attempts
        ):
            attempt.status = "failed"
            attempt.error_message = error[:2000]
            attempt.finished_at = now
            attempt.lease_expires_at = None
            task.status = TaskStatus.PENDING.value
            task.retry_count = int(task.retry_count or 0) + 1
            task.error_message = error[:2000]
            task.progress = 0
            task.stage = "retry_wait"
            task.started_at = None
            task.lease_token = None
            delay = min(30, 2 ** min(task.retry_count, 5))
            await record_canvas_dispatch(
                self.session,
                task.id,
                redelivery=True,
                delay_seconds=delay,
            )
            await self.session.commit()
            return True
        task.status = TaskStatus.FAILED.value
        task.error_message = error[:2000]
        task.stage = "failed"
        task.ended_at = now
        task.lease_token = None
        if attempt is not None:
            attempt.status = "failed"
            attempt.error_message = error[:2000]
            attempt.finished_at = now
            attempt.lease_expires_at = None
        await self._release_task_fence(task)
        await self._skip_downstream(task, "blocked by failed batch task")
        resume_task_id = task.id if task.source == "agent" else None
        await self.session.commit()
        if resume_task_id is not None:
            await schedule_agent_resumes_for_task(self.session, resume_task_id)
            await self.session.commit()
        return True

    async def recover_expired(self, task_id: uuid.UUID) -> str | None:
        task = await self.session.scalar(
            select(JobTask).where(JobTask.id == task_id).with_for_update()
        )
        if task is None or task.status != TaskStatus.RUNNING.value:
            return None
        attempt = await self.session.scalar(
            select(JobTaskAttempt)
            .where(JobTaskAttempt.task_id == task.id, JobTaskAttempt.status == "running")
            .order_by(JobTaskAttempt.attempt_no.desc())
        )
        if attempt is None or not attempt.lease_expires_at or attempt.lease_expires_at > _utcnow():
            return None
        attempt.status = "expired"
        attempt.finished_at = _utcnow()
        attempt.lease_expires_at = None
        task.lease_token = None
        if attempt.attempt_no >= get_settings().canvas_task_max_attempts:
            task.status = TaskStatus.FAILED.value
            task.stage = "failed"
            task.error_message = "worker_lost"
            task.output_json = {**dict(task.output_json or {}), "error_code": "worker_lost"}
            task.ended_at = _utcnow()
            await self._release_task_fence(task)
            await self._skip_downstream(task, "blocked by worker_lost batch task")
            resume_task_id = task.id if task.source == "agent" else None
            await self.session.commit()
            if resume_task_id is not None:
                await schedule_agent_resumes_for_task(self.session, resume_task_id)
                await self.session.commit()
            return "failed"
        task.status = TaskStatus.PENDING.value
        task.stage = "queued"
        task.started_at = None
        task.error_message = "worker lease expired; requeued"
        await record_canvas_dispatch(self.session, task.id, redelivery=True)
        await self.session.commit()
        return "pending"
