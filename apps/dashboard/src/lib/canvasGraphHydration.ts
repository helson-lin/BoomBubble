import { artifactContentUrl, mediaUriUrl } from "@/lib/api"
import {
  clampTextNodeHeight,
  clampTextNodeWidth,
  type FreeGraph,
  type FreeNode,
  type FreeNodeKind,
} from "@/lib/freeCanvas"

/** Read the optimistic canvas revision from either an explicit API field or a graph payload. */
export function canvasGraphRevision(
  raw: unknown,
  explicitRevision?: number,
): number {
  const embeddedRevision =
    raw && typeof raw === "object"
      ? Number((raw as { revision?: unknown }).revision)
      : Number.NaN
  for (const candidate of [explicitRevision, embeddedRevision]) {
    if (Number.isInteger(candidate) && Number(candidate) >= 1) {
      return Number(candidate)
    }
  }
  return 1
}

function durableMediaPreview(
  value: {
    previewUrl?: unknown
    remoteUrl?: unknown
    outputUri?: unknown
    artifactId?: unknown
  },
  projectJobId?: string,
): string | null {
  const artifactId = String(value.artifactId || "").trim()
  if (projectJobId && artifactId) {
    return artifactContentUrl(projectJobId, artifactId)
  }
  for (const candidate of [value.outputUri, value.previewUrl, value.remoteUrl]) {
    const raw = typeof candidate === "string" ? candidate.trim() : ""
    if (!raw) continue
    if (/^(https?:|data:|blob:|\/)/.test(raw)) return raw
    return mediaUriUrl(raw)
  }
  return null
}

/** Validate a server/local graph and repair old Agent nodes stacked at 0,0. */
export function normalizeFreeGraph(raw: unknown, projectJobId?: string): FreeGraph {
  if (!raw || typeof raw !== "object") return { nodes: [], edges: [] }
  const graph = raw as {
    nodes?: unknown
    edges?: unknown
    styleLock?: unknown
    style_lock?: unknown
  }
  if (!Array.isArray(graph.nodes)) return { nodes: [], edges: [] }
  const occupied = new Set<string>()
  const nodes = graph.nodes
    .filter(
      (value): value is Record<string, unknown> =>
        Boolean(value) && typeof value === "object",
    )
    .filter(
      (node) =>
        typeof node.id === "string" &&
        [
          "image_asset",
          "video_asset",
          "gen_image",
          "gen_video",
          "tts",
          "text",
          "subtitle",
          "bgm",
          "timeline",
          "remove_background",
          "outpaint",
          "upscale",
          "inpaint",
        ].includes(String(node.kind)),
    )
    .map((node, index) => {
      let x = typeof node.x === "number" ? node.x : 48 + index * 256
      const y = typeof node.y === "number" ? node.y : 56
      while (occupied.has(`${x}:${y}`)) x += 256
      occupied.add(`${x}:${y}`)
      const variants = Array.isArray(node.variants)
        ? (node.variants as Array<Record<string, unknown>>).map((variant) => ({
            id: String(variant.id || ""),
            status: String(variant.status || "success") as FreeNode["status"],
            previewUrl: durableMediaPreview(variant, projectJobId),
            previewKind: variant.previewKind === "video" ? "video" : "image",
            outputUri: variant.outputUri ? String(variant.outputUri) : null,
            remoteUrl: variant.remoteUrl ? String(variant.remoteUrl) : null,
            artifactId: variant.artifactId ? String(variant.artifactId) : null,
          }))
        : undefined
      const selectedVariant = variants?.find(
        (variant) => variant.id === String(node.selectedVariantId || ""),
      )
      const selectedIndex = Math.max(
        0,
        variants?.findIndex((variant) => variant.id === selectedVariant?.id) ?? 0,
      )
      const nodeArtifactIds = Array.isArray(node.artifactIds)
        ? node.artifactIds.map(String)
        : []
      const kind = String(node.kind) as FreeNodeKind
      return {
        ...node,
        id: String(node.id),
        kind,
        title: String(node.title || "节点"),
        prompt: String(node.prompt || ""),
        content:
          typeof node.content === "string"
            ? node.content
            : kind === "text"
              ? String(node.prompt || "")
              : undefined,
        width:
          kind === "text" && typeof node.width === "number" && node.width > 0
            ? clampTextNodeWidth(node.width)
            : undefined,
        height:
          kind === "text" && typeof node.height === "number" && node.height > 0
            ? clampTextNodeHeight(node.height)
            : undefined,
        variants,
        previewUrl: durableMediaPreview(
          {
            previewUrl: node.previewUrl,
            remoteUrl: node.remoteUrl,
            outputUri: selectedVariant?.outputUri || node.outputUri,
            artifactId: selectedVariant?.artifactId || nodeArtifactIds[selectedIndex],
          },
          projectJobId,
        ),
        variantCount:
          typeof node.variantCount === "number" && node.variantCount > 0
            ? Math.min(8, node.variantCount)
            : ["gen_image", "gen_video"].includes(kind)
              ? 1
              : undefined,
        videoMode:
          kind === "gen_video"
            ? String(node.videoMode || "first_frame")
            : typeof node.videoMode === "string"
              ? node.videoMode
              : undefined,
        videoResolution:
          String(node.kind) === "gen_video"
            ? String(node.videoResolution || "720p")
            : typeof node.videoResolution === "string"
              ? node.videoResolution
              : undefined,
        durationSec:
          String(node.kind) === "gen_video"
            ? typeof node.durationSec === "number"
              ? node.durationSec
              : 10
            : typeof node.durationSec === "number"
              ? node.durationSec
              : undefined,
        x,
        y,
      } as FreeNode
    })
  const nodeIds = new Set(nodes.map((node) => node.id))
  const edges = Array.isArray(graph.edges)
    ? (graph.edges as Array<Record<string, unknown>>)
        .filter(
          (edge) =>
            edge &&
            typeof edge === "object" &&
            typeof edge.from === "string" &&
            typeof edge.to === "string" &&
            nodeIds.has(edge.from) &&
            nodeIds.has(edge.to),
        )
        .map((edge) => ({
          id: String(edge.id || `e_${edge.from}_${edge.to}`),
          from: String(edge.from),
          to: String(edge.to),
        }))
    : []
  const styleLock =
    typeof graph.styleLock === "string"
      ? graph.styleLock
      : typeof graph.style_lock === "string"
        ? graph.style_lock
        : undefined
  return { nodes, edges, ...(styleLock ? { styleLock } : {}) }
}
