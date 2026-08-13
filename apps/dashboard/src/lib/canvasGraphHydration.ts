import { artifactContentUrl, mediaUriUrl } from "@/lib/api"
import {
  clampTextNodeHeight,
  clampTextNodeWidth,
  isDocumentNodeKind,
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

type PreviewKind = NonNullable<FreeNode["previewKind"]>

/**
 * Older canvas graphs did not persist previewKind on every node. Keep the
 * explicit value when it is valid, then fall back to the node's operation so
 * a historical video URL is never rendered through an <img> element.
 */
export function inferPreviewKind(
  kind: unknown,
  explicitValue?: unknown,
): FreeNode["previewKind"] {
  const explicit = String(explicitValue || "").toLowerCase()
  if (explicit === "image" || explicit === "video" || explicit === "audio") {
    return explicit as PreviewKind
  }

  switch (String(kind)) {
    case "gen_video":
    case "video_asset":
    case "timeline":
    case "publish_video":
      return "video"
    case "tts":
    case "bgm":
      return "audio"
    case "gen_image":
    case "image_asset":
    case "remove_background":
    case "outpaint":
    case "upscale":
    case "inpaint":
      return "image"
    case "text":
    case "subtitle":
    case "script_breakdown":
    case "storyboard":
    case "media_qa":
    case "variant_experiment":
      return null
    default:
      return null
  }
}

function firstDefined(
  value: Record<string, unknown>,
  ...keys: string[]
): unknown {
  for (const key of keys) {
    if (value[key] !== undefined) return value[key]
  }
  return undefined
}

function stringOrNull(value: unknown): string | null {
  const result =
    typeof value === "string" ? value.trim() : String(value || "").trim()
  return result || null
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
          "script_breakdown",
          "storyboard",
          "media_qa",
          "variant_experiment",
          "publish_video",
        ].includes(String(node.kind)),
    )
    .map((node, index) => {
      let x = typeof node.x === "number" ? node.x : 48 + index * 256
      const y = typeof node.y === "number" ? node.y : 56
      while (occupied.has(`${x}:${y}`)) x += 256
      occupied.add(`${x}:${y}`)
      const kind = String(node.kind) as FreeNodeKind
      const nodePreviewKind = inferPreviewKind(
        kind,
        firstDefined(node, "previewKind", "preview_kind"),
      )
      const selectedVariantId = stringOrNull(
        firstDefined(node, "selectedVariantId", "selected_variant_id"),
      )
      const rawArtifactIds = firstDefined(node, "artifactIds", "artifact_ids")
      const nodeArtifactIds = Array.isArray(rawArtifactIds)
        ? rawArtifactIds.map(stringOrNull).filter((id): id is string => Boolean(id))
        : []
      const nodeArtifactId = stringOrNull(
        firstDefined(node, "artifactId", "artifact_id"),
      )
      if (nodeArtifactId && !nodeArtifactIds.includes(nodeArtifactId)) {
        nodeArtifactIds.push(nodeArtifactId)
      }
      const nodePreviewUrl = firstDefined(node, "previewUrl", "preview_url")
      const nodeOutputUri = stringOrNull(
        firstDefined(node, "outputUri", "output_uri"),
      )
      const nodeRemoteUrl = stringOrNull(
        firstDefined(node, "remoteUrl", "remote_url"),
      )
      const legacyScriptSource =
        kind === "script_breakdown" &&
        !String(node.prompt || "").trim() &&
        !nodeOutputUri &&
        typeof node.content === "string"
          ? node.content
          : null
      const variants = Array.isArray(node.variants)
        ? (node.variants as Array<Record<string, unknown>>)
            .filter((variant) => Boolean(variant) && typeof variant === "object")
            .map((variant) => {
              const variantOutputUri = stringOrNull(
                firstDefined(variant, "outputUri", "output_uri"),
              )
              const variantRemoteUrl = stringOrNull(
                firstDefined(variant, "remoteUrl", "remote_url"),
              )
              const variantArtifactId = stringOrNull(
                firstDefined(variant, "artifactId", "artifact_id"),
              )
              return {
                id: String(variant.id || ""),
                status: String(variant.status || "success") as FreeNode["status"],
                previewUrl: durableMediaPreview(
                  {
                    previewUrl: firstDefined(variant, "previewUrl", "preview_url"),
                    remoteUrl: variantRemoteUrl,
                    outputUri: variantOutputUri,
                    artifactId: variantArtifactId,
                  },
                  projectJobId,
                ),
                previewKind: inferPreviewKind(
                  kind,
                  firstDefined(variant, "previewKind", "preview_kind"),
                ),
                outputUri: variantOutputUri,
                remoteUrl: variantRemoteUrl,
                artifactId: variantArtifactId,
              }
            })
        : undefined
      const selectedVariant =
        variants?.find((variant) => variant.id === selectedVariantId) ||
        variants?.[0]
      const selectedIndex = Math.max(
        0,
        variants?.findIndex((variant) => variant.id === selectedVariant?.id) ?? 0,
      )
      return {
        ...node,
        id: String(node.id),
        kind,
        title: String(node.title || "节点"),
        prompt: legacyScriptSource || String(node.prompt || ""),
        content:
          legacyScriptSource !== null
            ? undefined
            : typeof node.content === "string"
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
        selectedVariantId: selectedVariant?.id || selectedVariantId || undefined,
        artifactIds: nodeArtifactIds.length ? nodeArtifactIds : undefined,
        previewKind: nodePreviewKind,
        previewUrl: isDocumentNodeKind(kind)
          ? null
          : durableMediaPreview(
              {
                previewUrl: selectedVariant?.previewUrl || nodePreviewUrl,
                remoteUrl: selectedVariant?.remoteUrl || nodeRemoteUrl,
                outputUri: selectedVariant?.outputUri || nodeOutputUri,
                artifactId:
                  selectedVariant?.artifactId || nodeArtifactIds[selectedIndex],
              },
              projectJobId,
            ),
        outputUri: selectedVariant?.outputUri || nodeOutputUri,
        remoteUrl: selectedVariant?.remoteUrl || nodeRemoteUrl,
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
        .map((edge) => {
          const fromPort = stringOrNull(
            firstDefined(edge, "fromPort", "from_port"),
          )
          const toPort = stringOrNull(
            firstDefined(edge, "toPort", "to_port"),
          )
          return {
            id: String(edge.id || `e_${edge.from}_${edge.to}`),
            from: String(edge.from),
            to: String(edge.to),
            ...(fromPort ? { fromPort } : {}),
            ...(toPort ? { toPort } : {}),
          }
        })
    : []
  const styleLock =
    typeof graph.styleLock === "string"
      ? graph.styleLock
      : typeof graph.style_lock === "string"
        ? graph.style_lock
        : undefined
  return { nodes, edges, ...(styleLock ? { styleLock } : {}) }
}

/** Re-apply server-owned professional documents after preserving local edits. */
export function mergeProfessionalDocumentResults(
  merged: FreeGraph,
  server: FreeGraph,
): FreeGraph {
  const serverById = new Map(server.nodes.map((node) => [node.id, node]))
  return {
    ...merged,
    nodes: merged.nodes.map((node) => {
      if (!isDocumentNodeKind(node.kind)) return node
      const serverNode = serverById.get(node.id)
      if (
        !serverNode ||
        serverNode.status !== "success" ||
        typeof serverNode.content !== "string"
      ) {
        return node
      }
      return { ...node, content: serverNode.content }
    }),
  }
}
