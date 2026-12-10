import type { runFreeNode } from "@/lib/api"
import {
  isMediaAssetNode,
  isProfessionalVideoNode,
  type FreeGraph,
  type FreeNode,
} from "@/lib/freeCanvas"

type FreeNodeRunRequest = Parameters<typeof runFreeNode>[1]

export type CanvasNodeRunInput = {
  node: FreeNode
  graph: Pick<FreeGraph, "styleLock">
  force?: boolean
  parentUris?: string[]
  parentArtifactIds?: string[]
  inputMedia?: Array<{
    uri: string
    port?: string
    kind?: string
    node_id?: string
    variant_id?: string
    artifact_id?: string
  }>
  referenceUris?: string[]
  upstreamText?: string
  defaultImageModel?: string
  defaultVideoModel?: string
}

const PROCESSING_KINDS = new Set([
  "remove_background",
  "outpaint",
  "upscale",
  "inpaint",
])

/** Build the same API payload for the primary and compatibility canvas UIs. */
export function buildCanvasNodeRunRequest({
  node,
  graph,
  force = true,
  parentUris = [],
  parentArtifactIds = [],
  inputMedia = [],
  referenceUris = [],
  upstreamText = "",
  defaultImageModel,
  defaultVideoModel,
}: CanvasNodeRunInput): FreeNodeRunRequest {
  if (node.kind === "task") {
    throw new Error("任务节点由 Agent 编排，不能直接运行")
  }
  if (isMediaAssetNode(node.kind)) {
    throw new Error("素材节点仅作为输入或输出，不能直接运行")
  }
  const textContent = node.content?.trim() ? node.content : node.prompt
  const isTextualNode =
    node.kind === "text" || node.kind === "subtitle"
  const prompt = isTextualNode
    ? textContent
    : node.prompt.trim() || upstreamText.trim()
  return {
    node_id: node.id,
    kind: node.kind,
    prompt,
    content: isTextualNode ? textContent : undefined,
    force,
    variant_count: Math.max(1, Math.min(8, node.variantCount || 1)),
    parent_uris: parentUris,
    parent_artifact_ids: parentArtifactIds,
    input_media: inputMedia,
    operation_config: node.operationConfig,
    reference_uris: [...new Set([...(node.referenceUris || []), ...referenceUris])],
    image_model: node.kind === "gen_image" ? node.model : defaultImageModel,
    video_model: node.kind === "gen_video" ? node.model : defaultVideoModel,
    model_provider:
      node.kind === "gen_image" || node.kind === "gen_video"
        ? node.modelProvider
        : undefined,
    duration_sec: node.durationSec,
    aspect_ratio: isProfessionalVideoNode(node.kind)
      ? undefined
      : node.aspectRatio || "9:16",
    image_size: node.imageSize,
    style_lock: node.styleLock || graph.styleLock,
    video_resolution: node.videoResolution,
    video_mode: node.videoMode,
    camera_control: node.cameraControl
      ? {
          horizontal_angle: node.cameraControl.horizontalAngle,
          vertical_angle: node.cameraControl.verticalAngle,
          distance: node.cameraControl.distance,
          preset: node.cameraControl.preset,
        }
      : undefined,
    provider:
      node.kind === "tts"
        ? node.provider
        : PROCESSING_KINDS.has(node.kind)
          ? node.provider || "local"
          : undefined,
    voice: node.kind === "tts" ? node.voice : undefined,
  }
}
