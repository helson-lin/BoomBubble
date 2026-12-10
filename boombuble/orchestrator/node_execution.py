"""Shared execution contract for manually and Agent-triggered canvas nodes."""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from boombuble.media.uri_resolver import consume_url

NodeKind = Literal[
    "gen_image",
    "gen_video",
    "text",
    "tts",
    "subtitle",
    "bgm",
    "timeline",
    "remove_background",
    "outpaint",
    "upscale",
    "inpaint",
    "media_qa",
    "variant_experiment",
    "publish_video",
]


class NodeExecutionRequest(BaseModel):
    """Provider-facing inputs shared by every canvas execution adapter."""

    job_id: str
    version: int = 1
    node_id: str
    kind: NodeKind
    prompt: str = ""
    content: str | None = None
    parent_uris: list[str] = Field(default_factory=list)
    parent_artifact_ids: list[str] = Field(default_factory=list)
    reference_uris: list[str] = Field(default_factory=list)
    input_media: list[dict[str, Any]] = Field(default_factory=list)
    operation_config: dict[str, Any] = Field(default_factory=dict)
    product_brief: dict[str, Any] = Field(default_factory=dict)
    model: str | None = None
    provider: str | None = None
    duration_sec: int | None = None
    aspect_ratio: str | None = None
    image_size: str | None = None
    video_resolution: str | None = None
    video_mode: str | None = None
    style_lock: str | None = None
    required_reference_count: int = 0
    camera_control: dict[str, Any] | None = None
    variant_count: int = Field(default=1, ge=1, le=8)
    voice: str | None = None
    provider_config_version: int = 0
    provider_config_snapshot: dict[str, Any] = Field(default_factory=dict)
    input_fingerprint: str | None = None


class NodeExecutionResult(BaseModel):
    """Normalized provider result plus persistence-neutral artifact descriptors."""

    kind: NodeKind
    output: dict[str, Any] = Field(default_factory=dict)
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    node_patch: dict[str, Any] = Field(default_factory=dict)

    def patch_with_artifacts(self, artifact_ids: list[str]) -> dict[str, Any]:
        """Attach adapter-owned database artifact ids to the normalized patch."""

        patch = {**self.node_patch, "artifactIds": list(artifact_ids)}
        variants: list[dict[str, Any]] = []
        for index, item in enumerate(self.node_patch.get("variants") or []):
            variants.append(
                {
                    **item,
                    "artifactId": (artifact_ids[index] if index < len(artifact_ids) else None),
                }
            )
        patch["variants"] = variants
        return patch


def _variants(output: dict[str, Any]) -> list[dict[str, Any]]:
    values = output.get("variants") or output.get("images") or output.get("clips") or []
    return [item for item in values if isinstance(item, dict)]


def _durable_uri(value: Any) -> str | None:
    uri = str(value or "").strip()
    return uri or None


def _browser_preview_url(*values: Any) -> str | None:
    """Return a URL a browser can assign to <img>/<video>/<audio>.

    Durable storage identities such as ``s3://`` or ``file://`` stay on
    ``outputUri``. Preview fields must already be public HTTPS or the
    authenticated same-origin media proxy so the dashboard never has to
    convert them a second time.
    """

    for value in values:
        uri = str(value or "").strip()
        if not uri:
            continue
        return consume_url(uri)
    return None


def normalize_node_output(
    request: NodeExecutionRequest, output: dict[str, Any]
) -> NodeExecutionResult:
    """Normalize provider-specific output into one canvas-node patch shape."""

    public_output = {key: value for key, value in output.items() if key != "artifacts"}
    artifacts = [item for item in output.get("artifacts") or [] if isinstance(item, dict)]
    variants = _variants(output)
    selected_variant_id = str(
        output.get("selected_variant_id") or (variants[0].get("id") if variants else "") or ""
    )
    selected = next(
        (item for item in variants if str(item.get("id") or "") == selected_variant_id),
        variants[0] if variants else {},
    )

    image = output.get("image") if isinstance(output.get("image"), dict) else {}
    audio = output.get("audio") if isinstance(output.get("audio"), dict) else {}
    document = output.get("document") if isinstance(output.get("document"), dict) else {}
    selected_output_uri = str(
        selected.get("local_uri")
        or output.get("primary_video_uri")
        or image.get("local_uri")
        or audio.get("local_uri")
        or document.get("local_uri")
        or ""
    )
    selected_remote_url = str(
        selected.get("remote_url") or image.get("remote_url") or audio.get("remote_url") or ""
    )
    preview_kind = {
        "gen_image": "image",
        "gen_video": "video",
        "tts": "audio",
        "text": None,
        "subtitle": None,
        "bgm": "audio",
        "timeline": "video",
        "remove_background": "image",
        "outpaint": "image",
        "upscale": "image",
        "inpaint": "image",
        "media_qa": None,
        "variant_experiment": None,
        "publish_video": "video",
    }[request.kind]
    persisted_variants = [
        {
            "id": str(item.get("id") or ""),
            "status": "success",
            "outputUri": _durable_uri(item.get("local_uri")),
            "remoteUrl": _durable_uri(item.get("remote_url")),
            "previewUrl": _browser_preview_url(
                item.get("local_uri"), item.get("remote_url")
            ),
            "previewKind": preview_kind,
        }
        for item in variants
        if item.get("id")
    ]
    patch: dict[str, Any] = {
        "id": request.node_id,
        "kind": request.kind,
        "status": "success",
        "message": str(output.get("message") or ""),
        "variantCount": request.variant_count,
        "variants": persisted_variants,
        "selectedVariantId": selected_variant_id or None,
    }
    if request.kind == "text":
        patch["content"] = str(output.get("text") or request.content or request.prompt)
    elif request.kind in {
        "media_qa",
        "variant_experiment",
    }:
        value = document.get("value") if isinstance(document.get("value"), dict) else {}
        patch.update(
            {
                "content": json.dumps(value, ensure_ascii=False, indent=2),
                "outputUri": _durable_uri(document.get("local_uri")),
                "previewKind": None,
            }
        )
    elif request.kind == "subtitle":
        subtitle = output.get("subtitle") if isinstance(output.get("subtitle"), dict) else {}
        patch.update(
            {
                "content": request.content or request.prompt,
                "outputUri": _durable_uri(subtitle.get("local_uri")),
                "previewKind": None,
            }
        )
    else:
        patch.update(
            {
                "outputUri": _durable_uri(selected_output_uri),
                "previewUrl": _browser_preview_url(
                    selected_output_uri, selected_remote_url
                ),
                "previewKind": preview_kind,
                "remoteUrl": _durable_uri(selected_remote_url),
            }
        )
    return NodeExecutionResult(
        kind=request.kind,
        output=public_output,
        artifacts=artifacts,
        node_patch=patch,
    )


async def execute_node(request: NodeExecutionRequest) -> NodeExecutionResult:
    """Dispatch one supported node and return its normalized result."""

    # Keep provider modules behind the executor boundary. Besides making the
    # contract cheap to import, this prevents API and Agent adapters from
    # acquiring provider/storage dependencies of their own.
    from boombuble.agents import free_node

    common = {
        "job_id": request.job_id,
        "version": request.version,
        "node_id": request.node_id,
    }
    if request.kind == "text":
        output = await free_node.run_text(
            **common,
            prompt=request.content if request.content is not None else request.prompt,
        )
    elif request.kind == "gen_image":
        output = await free_node.run_gen_image(
            **common,
            prompt=request.prompt,
            parent_uris=request.parent_uris,
            product_brief=request.product_brief,
            image_model=request.model,
            image_provider=request.provider,
            aspect_ratio=request.aspect_ratio,
            image_size=request.image_size,
            style_lock=request.style_lock,
            camera_control=request.camera_control,
            variant_count=request.variant_count,
            provider_config_snapshot=request.provider_config_snapshot,
        )
    elif request.kind == "gen_video":
        output = await free_node.run_gen_video(
            **common,
            prompt=request.prompt,
            parent_uris=[
                *request.parent_uris,
                *(
                    str(item.get("uri") or "")
                    for item in request.input_media
                    if isinstance(item, dict) and item.get("uri")
                ),
            ],
            product_brief=request.product_brief,
            video_model=request.model,
            video_provider=request.provider,
            duration_sec=request.duration_sec,
            aspect_ratio=request.aspect_ratio,
            resolution=request.video_resolution,
            mode=request.video_mode,
            style_lock=request.style_lock,
            required_reference_count=request.required_reference_count,
            camera_control=request.camera_control,
            variant_count=request.variant_count,
            provider_config_snapshot=request.provider_config_snapshot,
        )
    elif request.kind == "tts":
        output = await free_node.run_gen_tts(
            **common,
            prompt=request.prompt,
            provider=request.provider,
            voice=request.voice,
            operation_config=request.operation_config,
            provider_config_snapshot=request.provider_config_snapshot,
        )
    else:
        processing_provider = (
            request.provider or str(request.provider_config_snapshot.get("name") or "") or None
        )
        output = await free_node.run_canvas_media_operation(
            **common,
            kind=request.kind,
            prompt=request.content if request.content is not None else request.prompt,
            parent_uris=request.parent_uris,
            input_media=request.input_media,
            operation_config=request.operation_config,
            duration_sec=request.duration_sec,
            provider=processing_provider,
            provider_config_snapshot=request.provider_config_snapshot,
        )
    return normalize_node_output(request, output)


async def cancel_node(request: NodeExecutionRequest, provider_task_id: str) -> bool:
    """Worker-only optional physical cancellation hook."""

    from boombuble.agents import free_node

    adapter = getattr(free_node, "cancel_generation", None)
    if not callable(adapter) or not provider_task_id:
        return False
    return bool(
        await adapter(
            kind=request.kind,
            provider=request.provider
            or str(request.provider_config_snapshot.get("name") or "")
            or None,
            provider_task_id=provider_task_id,
            provider_config_snapshot=request.provider_config_snapshot,
        )
    )


async def query_node_result(
    request: NodeExecutionRequest, provider_task_id: str
) -> NodeExecutionResult | None:
    """Query an ambiguously timed-out provider task without resubmitting it."""

    from boombuble.agents import free_node

    adapter = getattr(free_node, "query_generation", None)
    if not callable(adapter) or not provider_task_id:
        return None
    output = await adapter(
        request=request.model_dump(mode="json"),
        provider_task_id=provider_task_id,
    )
    if not isinstance(output, dict) or not output.get("ok"):
        return None
    return normalize_node_output(request, output)


async def execute_manual_node(
    *,
    job_id: str,
    version: int,
    node_id: str,
    kind: NodeKind,
    prompt: str = "",
    content: str | None = None,
    parent_uris: list[str] | None = None,
    input_media: list[dict[str, Any]] | None = None,
    operation_config: dict[str, Any] | None = None,
    product_brief: dict[str, Any] | None = None,
    model: str | None = None,
    provider: str | None = None,
    voice: str | None = None,
    duration_sec: int | None = None,
    aspect_ratio: str | None = None,
    image_size: str | None = None,
    video_resolution: str | None = None,
    video_mode: str | None = None,
    style_lock: str | None = None,
    required_reference_count: int = 0,
    camera_control: dict[str, Any] | None = None,
    variant_count: int = 1,
) -> NodeExecutionResult:
    """Adapt a manual API call to the shared executor without Agent state."""

    return await execute_node(
        NodeExecutionRequest(
            job_id=job_id,
            version=version,
            node_id=node_id,
            kind=kind,
            prompt=prompt,
            content=content,
            parent_uris=list(parent_uris or []),
            input_media=list(input_media or []),
            operation_config=dict(operation_config or {}),
            product_brief=dict(product_brief or {}),
            model=model,
            provider=provider,
            voice=voice,
            duration_sec=duration_sec,
            aspect_ratio=aspect_ratio,
            image_size=image_size,
            video_resolution=video_resolution,
            video_mode=video_mode,
            style_lock=style_lock,
            required_reference_count=required_reference_count,
            camera_control=camera_control,
            variant_count=variant_count,
        )
    )
