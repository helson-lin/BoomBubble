"""Deterministic professional-video capability nodes for the shared canvas worker."""

from __future__ import annotations

import hashlib
import json
import tempfile
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from boombuble.media.canvas_processing import suffix_for_uri
from boombuble.media.download import download_bytes
from boombuble.media.probe import probe_media_info
from boombuble.schemas.enums import ArtifactType
from boombuble.schemas.professional_video import (
    MediaQACheckV1,
    MediaQAConfigV1,
    MediaQAReportV1,
    PublishManifestV1,
    PublishVideoConfigV1,
    VariantCandidateV1,
    VariantExperimentConfigV1,
    VariantExperimentV1,
)
from boombuble.storage import get_storage

PROFESSIONAL_VIDEO_NODE_KINDS = frozenset(
    {
        "media_qa",
        "variant_experiment",
        "publish_video",
    }
)
PROFESSIONAL_MEDIA_MAX_BYTES = 256 * 1024 * 1024
_PUBLISH_VIDEO_TYPES = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".m4v": "video/x-m4v",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
}
_OPERATION_CONFIG_MODELS = {
    "media_qa": MediaQAConfigV1,
    "variant_experiment": VariantExperimentConfigV1,
    "publish_video": PublishVideoConfigV1,
}


def _json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ).encode("utf-8")


def _artifact(
    artifact_type: str,
    uri: str,
    *,
    summary: str,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "artifact_type": artifact_type,
        "uri": uri,
        "variant_index": 0,
        "metadata": {
            "summary": summary,
            "preview": preview or {},
            "source": "professional_video_node",
        },
    }


async def _read_uri(uri: str) -> bytes:
    if uri.startswith(("http://", "https://")):
        return await download_bytes(
            uri,
            timeout=180.0,
            retries=2,
            max_bytes=PROFESSIONAL_MEDIA_MAX_BYTES,
        )
    storage = get_storage()
    path = storage.resolve_local_path(uri)
    if path is not None and path.is_file():
        if path.stat().st_size > PROFESSIONAL_MEDIA_MAX_BYTES:
            raise ValueError(
                f"专业节点媒体不能超过 {PROFESSIONAL_MEDIA_MAX_BYTES} 字节"
            )
        return path.read_bytes()
    return await storage.get_bytes_limited(uri, max_bytes=PROFESSIONAL_MEDIA_MAX_BYTES)


def _persisted_media_identity(item: dict[str, Any]) -> str:
    artifact_id = str(item.get("artifact_id") or "").strip()
    if artifact_id:
        return f"artifact:{artifact_id}"
    uri = str(item.get("uri") or "")
    if not uri.startswith(("http://", "https://")):
        return uri
    parsed = urlsplit(uri)
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    return urlunsplit((parsed.scheme, netloc, parsed.path, "", ""))


def _validated_operation_config(kind: str, value: dict[str, Any]) -> dict[str, Any]:
    model = _OPERATION_CONFIG_MODELS[kind]
    return model.model_validate(value).model_dump(mode="python", exclude_none=True)


async def _persist_json(
    *,
    job_id: str,
    version: int,
    node_id: str,
    label: str,
    value: dict[str, Any],
) -> str:
    token = uuid.uuid4().hex[:12]
    return await get_storage().put_bytes(
        f"jobs/{job_id}/v{version}/free/{node_id}_{token}.{label}.json",
        _json_bytes(value),
        content_type="application/json",
    )


def _input_items(
    input_media: list[dict[str, Any]],
    parent_uris: list[str],
) -> list[dict[str, Any]]:
    items = [dict(item) for item in input_media if isinstance(item, dict) and item.get("uri")]
    known = {str(item.get("uri")) for item in items}
    items.extend(
        {"uri": uri, "port": "input", "kind": ""}
        for uri in parent_uris
        if uri and uri not in known
    )
    return items


async def _load_json(item: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    uri = str(item.get("uri") or "")
    if not uri:
        raise ValueError("结构化输入缺少 URI")
    raw = await _read_uri(uri)
    try:
        value = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("上游结构化产物不是有效 JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("上游结构化产物必须是 JSON 对象")
    return value, raw


def _clamped_float(value: Any, *, default: float, low: float, high: float) -> float:
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return default


def _qa_check(
    check_id: str,
    passed: bool,
    *,
    expected: Any,
    observed: Any,
    action: str,
) -> MediaQACheckV1:
    return MediaQACheckV1(
        check_id=check_id,
        status="pass" if passed else "fail",
        expected=expected,
        observed=observed,
        evidence_source="ffprobe/ffmpeg decoded media",
        action="" if passed else action,
    )


def _ratio_value(value: Any) -> float | None:
    text = str(value or "").replace("：", ":")
    if ":" not in text:
        return None
    try:
        width, height = (float(item) for item in text.split(":", 1))
    except ValueError:
        return None
    return width / height if width > 0 and height > 0 else None


async def _run_media_qa(
    *,
    job_id: str,
    version: int,
    node_id: str,
    inputs: list[dict[str, Any]],
    operation_config: dict[str, Any],
) -> dict[str, Any]:
    videos = [item for item in inputs if item.get("port") == "video"]
    if not videos:
        videos = [
            item
            for item in inputs
            if str(item.get("kind") or "") in {"gen_video", "timeline", "publish_video"}
        ]
    unique = list({str(item["uri"]): item for item in videos}.values())
    if len(unique) != 1:
        raise ValueError("媒体 QA 必须连接且只能连接一个视频")
    source = unique[0]
    data = await _read_uri(str(source["uri"]))
    with tempfile.TemporaryDirectory(prefix="bb_media_qa_") as directory:
        path = Path(directory) / f"source{suffix_for_uri(str(source['uri']), '.mp4')}"
        path.write_bytes(data)
        measured = await probe_media_info(path)
    measured.update(
        {
            "uri": _persisted_media_identity(source),
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
        }
    )
    expected_ratio_label = str(operation_config.get("expected_aspect_ratio") or "9:16")
    expected_ratio = _ratio_value(expected_ratio_label)
    actual_ratio = measured.get("aspect_ratio")
    min_duration = _clamped_float(
        operation_config.get("min_duration_sec", 4), default=4, low=0.1, high=3600
    )
    max_duration = _clamped_float(
        operation_config.get("max_duration_sec", 60), default=60, low=min_duration, high=3600
    )
    duration = measured.get("duration_sec")
    checks = [
        _qa_check(
            "decodable_video",
            bool(measured.get("decodable")),
            expected="a decodable video stream with measured duration and dimensions",
            observed={
                "codec": measured.get("video_codec"),
                "width": measured.get("width"),
                "height": measured.get("height"),
            },
            action="重新导出可解码的视频文件。",
        ),
        _qa_check(
            "duration",
            bool(duration and min_duration <= float(duration) <= max_duration),
            expected={"min_seconds": min_duration, "max_seconds": max_duration},
            observed=duration,
            action="按目标时长重新裁剪或合成视频。",
        ),
        _qa_check(
            "aspect_ratio",
            bool(
                expected_ratio
                and actual_ratio
                and abs(float(actual_ratio) - expected_ratio) <= 0.03
            ),
            expected=expected_ratio_label,
            observed=(
                f"{measured.get('width')}:{measured.get('height')}"
                if measured.get("width") and measured.get("height")
                else None
            ),
            action="按目标画幅重新导出视频。",
        ),
    ]
    require_audio = bool(operation_config.get("require_audio", False))
    checks.append(
        _qa_check(
            "audio_stream",
            (not require_audio) or int(measured.get("audio_stream_count") or 0) > 0,
            expected="required" if require_audio else "optional",
            observed={
                "stream_count": measured.get("audio_stream_count"),
                "codec": measured.get("audio_codec"),
            },
            action="混入或恢复有效音轨后重新导出。",
        )
    )
    failures = [check.check_id for check in checks if check.status == "fail"]
    score = round(sum(100 if check.status == "pass" else 0 for check in checks) / len(checks), 2)
    report = MediaQAReportV1(
        passed=not failures,
        score=score,
        source=measured,
        checks=checks,
        failures=failures,
    )
    document = report.model_dump(mode="json")
    uri = await _persist_json(
        job_id=job_id,
        version=version,
        node_id=node_id,
        label="qa",
        value=document,
    )
    message = f"媒体质检{'通过' if report.passed else '未通过'} · {score:.0f} 分"
    return {
        "ok": True,
        "kind": "media_qa",
        "node_id": node_id,
        "document": {"local_uri": uri, "value": document},
        "provider_invoked": False,
        "cost_cny": 0.0,
        "artifacts": [_artifact(ArtifactType.QA.value, uri, summary=message, preview=document)],
        "message": message,
    }


async def _run_variant_experiment(
    *,
    job_id: str,
    version: int,
    node_id: str,
    inputs: list[dict[str, Any]],
    operation_config: dict[str, Any],
) -> dict[str, Any]:
    videos = [item for item in inputs if item.get("port") == "video"]
    if not videos:
        videos = [
            item
            for item in inputs
            if str(item.get("kind") or "") in {"gen_video", "timeline", "publish_video"}
        ]
    by_uri = list({str(item["uri"]): item for item in videos}.values())
    if len(by_uri) < 2:
        raise ValueError("变体实验至少需要两个真实视频候选")
    objective = str(operation_config.get("objective_metric") or "conversion_rate")[:120]
    direction = str(operation_config.get("direction") or "maximize")
    if direction not in {"maximize", "minimize"}:
        raise ValueError("实验 direction 只能是 maximize 或 minimize")
    raw_metrics = operation_config.get("metrics")
    metrics = raw_metrics if isinstance(raw_metrics, dict) else {}
    raw_variables = operation_config.get("variables")
    variables = raw_variables if isinstance(raw_variables, dict) else {}
    candidates: list[VariantCandidateV1] = []
    for index, item in enumerate(by_uri):
        uri = str(item["uri"])
        candidate_id = str(
            item.get("variant_id") or item.get("node_id") or f"candidate_{index + 1}"
        )
        metric_payload = metrics.get(candidate_id, metrics.get(uri))
        if isinstance(metric_payload, dict):
            metric_payload = metric_payload.get(objective)
        try:
            metric_value = float(metric_payload) if metric_payload is not None else None
        except (TypeError, ValueError):
            metric_value = None
        data = await _read_uri(uri)
        candidates.append(
            VariantCandidateV1(
                candidate_id=candidate_id,
                uri=_persisted_media_identity(item),
                source_sha256=hashlib.sha256(data).hexdigest(),
                source_node_id=str(item.get("node_id") or ""),
                source_variant_id=str(item.get("variant_id") or ""),
                source_artifact_id=str(item.get("artifact_id") or ""),
                variable=variables.get(candidate_id, variables.get(uri)),
                metric_value=metric_value,
            )
        )
    completed = all(candidate.metric_value is not None for candidate in candidates)
    winner: str | None = None
    if completed:
        pick = max if direction == "maximize" else min
        selected = pick(candidates, key=lambda item: float(item.metric_value or 0))
        winner = selected.candidate_id
    experiment = VariantExperimentV1(
        objective_metric=objective,
        direction=direction,
        status="completed" if completed else "awaiting_metrics",
        candidates=candidates,
        winner_candidate_id=winner,
    )
    document = experiment.model_dump(mode="json")
    uri = await _persist_json(
        job_id=job_id,
        version=version,
        node_id=node_id,
        label="experiment",
        value=document,
    )
    message = (
        f"变体实验已计算胜出候选 · {winner}"
        if completed
        else f"已绑定 {len(candidates)} 个真实候选 · 等待指标"
    )
    return {
        "ok": True,
        "kind": "variant_experiment",
        "node_id": node_id,
        "document": {"local_uri": uri, "value": document},
        "provider_invoked": False,
        "cost_cny": 0.0,
        "artifacts": [
            _artifact(ArtifactType.VARIANT_MANIFEST.value, uri, summary=message, preview=document)
        ],
        "message": message,
    }


async def _run_publish_video(
    *,
    job_id: str,
    version: int,
    node_id: str,
    inputs: list[dict[str, Any]],
    operation_config: dict[str, Any],
) -> dict[str, Any]:
    target = str(operation_config.get("target") or "project_download")
    if target != "project_download":
        raise ValueError("当前发布节点仅支持 project_download，不会自动投放外部平台")
    videos = list(
        {
            str(item["uri"]): item
            for item in inputs
            if item.get("port") == "video"
        }.values()
    )
    qa_items = [item for item in inputs if item.get("port") == "qa"]
    experiment_items = [item for item in inputs if item.get("port") == "experiment"]
    if len(videos) != 1:
        raise ValueError("发布交付必须连接且只能连接一个视频")
    if len(qa_items) != 1:
        raise ValueError("发布交付必须连接一份媒体 QA 报告")
    if len(experiment_items) > 1:
        raise ValueError("发布交付最多只能连接一份变体实验报告")
    qa_document, _ = await _load_json(qa_items[0])
    qa = MediaQAReportV1.model_validate(qa_document)
    if not qa.passed:
        raise ValueError("媒体 QA 未通过，不能创建发布交付")
    source_uri = str(videos[0]["uri"])
    source_data = await _read_uri(source_uri)
    source_hash = hashlib.sha256(source_data).hexdigest()
    if qa.source.sha256 != source_hash:
        raise ValueError("QA 报告与待发布视频不匹配，请重新质检")
    if experiment_items:
        experiment_document, _ = await _load_json(experiment_items[0])
        experiment = VariantExperimentV1.model_validate(experiment_document)
        source_candidate = next(
            (
                candidate
                for candidate in experiment.candidates
                if candidate.source_sha256 == source_hash
            ),
            None,
        )
        if source_candidate is None:
            raise ValueError("变体实验报告不包含待发布视频")
        if (
            experiment.status == "completed"
            and experiment.winner_candidate_id != source_candidate.candidate_id
        ):
            raise ValueError("待发布视频不是变体实验的胜出候选")
    token = uuid.uuid4().hex[:12]
    suffix = suffix_for_uri(source_uri, "")
    content_type = _PUBLISH_VIDEO_TYPES.get(suffix.lower())
    if content_type is None:
        raise ValueError("发布交付只支持 mp4、mov、m4v、webm 或 mkv 视频容器")
    delivery_uri = await get_storage().put_bytes(
        f"jobs/{job_id}/v{version}/deliveries/{node_id}_{token}{suffix}",
        source_data,
        content_type=content_type,
    )
    manifest = PublishManifestV1(
        source_uri=_persisted_media_identity(videos[0]),
        source_sha256=source_hash,
        delivery_uri=delivery_uri,
        size_bytes=len(source_data),
        qa_uri=_persisted_media_identity(qa_items[0]),
        experiment_uri=(
            _persisted_media_identity(experiment_items[0])
            if len(experiment_items) == 1
            else None
        ),
    )
    document = manifest.model_dump(mode="json")
    manifest_uri = await _persist_json(
        job_id=job_id,
        version=version,
        node_id=node_id,
        label="publish",
        value=document,
    )
    clip = {
        "id": f"{node_id}_delivery_{token}",
        "node_id": node_id,
        "kind": "publish_video",
        "local_uri": delivery_uri,
        "sha256": source_hash,
        "manifest_uri": manifest_uri,
    }
    message = "发布交付已就绪 · 项目内下载（未投放外部平台）"
    return {
        "ok": True,
        "kind": "publish_video",
        "node_id": node_id,
        "clips": [clip],
        "variants": [clip],
        "selected_variant_id": clip["id"],
        "primary_video_uri": delivery_uri,
        "publish_manifest": document,
        "provider_invoked": False,
        "cost_cny": 0.0,
        "artifacts": [
            _artifact(ArtifactType.VIDEO.value, delivery_uri, summary="项目发布交付", preview=clip),
            _artifact(
                ArtifactType.PUBLISH_MANIFEST.value,
                manifest_uri,
                summary=message,
                preview=document,
            ),
        ],
        "message": message,
    }


async def run_professional_video_node(
    *,
    job_id: str,
    version: int,
    node_id: str,
    kind: str,
    prompt: str,
    parent_uris: list[str],
    input_media: list[dict[str, Any]],
    operation_config: dict[str, Any],
    duration_sec: int | None = None,
) -> dict[str, Any]:
    """Run one of the remaining professional capabilities with auditable output."""

    if kind not in PROFESSIONAL_VIDEO_NODE_KINDS:
        raise ValueError(f"unsupported professional-video node: {kind}")
    operation_config = _validated_operation_config(kind, operation_config)
    inputs = _input_items(input_media, parent_uris)
    if kind == "media_qa":
        return await _run_media_qa(
            job_id=job_id,
            version=version,
            node_id=node_id,
            inputs=inputs,
            operation_config=operation_config,
        )
    if kind == "variant_experiment":
        return await _run_variant_experiment(
            job_id=job_id,
            version=version,
            node_id=node_id,
            inputs=inputs,
            operation_config=operation_config,
        )
    return await _run_publish_video(
        job_id=job_id,
        version=version,
        node_id=node_id,
        inputs=inputs,
        operation_config=operation_config,
    )
