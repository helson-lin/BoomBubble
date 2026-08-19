import { artifactContentUrl, mediaUriUrl } from "@/lib/api"
import {
  clampTextNodeHeight,
  clampTextNodeWidth,
  isDocumentNodeKind,
  type FreeGraph,
  type FreeNode,
  type FreeNodeKind,
} from "@/lib/freeCanvas"

/** Add or replace one locally materialized result without dropping the graph wiring. */
export function upsertFreeGraphNode(graph: FreeGraph, node: FreeNode): FreeGraph {
  const nodes = graph.nodes.some((current) => current.id === node.id)
    ? graph.nodes.map((current) => (current.id === node.id ? node : current))
    : [...graph.nodes, node]
  return {
    ...graph,
    nodes,
    styleLock: nodes.find((current) => current.styleLock)?.styleLock,
  }
}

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

export type FreeGraphRefreshSelection = {
  graph: FreeGraph
  revision: number
  preservedLocal: boolean
}

export type FreeGraphDisplaySelection = {
  graph: FreeGraph
  preservedRendered: boolean
}

export type FreeGraphRecoverySelection = {
  graph: FreeGraph
  revision: number
  dirty: boolean
  source: "snapshot" | "legacy" | "none"
}

/**
 * A graph may only be persisted after the current project's incoming graph
 * has been installed. During navigation React renders the new project key
 * one pass before the project-switch effect replaces the old graph; treating
 * that pass as hydrated can write the old (or empty) graph under the new key.
 */
export function isCanvasHydrationComplete(
  projectKey: string,
  hydratedProjectKey: string | null,
) {
  return Boolean(projectKey) && hydratedProjectKey === projectKey
}

function isEmptyFreeGraph(graph: FreeGraph) {
  return graph.nodes.length === 0 && graph.edges.length === 0
}

function nonEmptyString(value: unknown): string | null {
  const result = typeof value === "string" ? value.trim() : ""
  return result || null
}

function nodeArtifactIds(node: FreeNode): string[] {
  const raw = (node as FreeNode & { artifactId?: unknown }).artifactId
  const ids = Array.isArray(node.artifactIds) ? node.artifactIds : []
  return [
    ...new Set(
      [...ids, raw]
        .map(nonEmptyString)
        .filter((id): id is string => Boolean(id)),
    ),
  ]
}

function nodeMediaUrls(node: FreeNode): string[] {
  return [node.previewUrl, node.outputUri, node.remoteUrl]
    .map(nonEmptyString)
    .filter((value): value is string => Boolean(value))
}

function variantHasMediaResult(
  variant: NonNullable<FreeNode["variants"]>[number],
) {
  return Boolean(
    nonEmptyString(variant.artifactId) ||
      nonEmptyString(variant.previewUrl) ||
      nonEmptyString(variant.outputUri) ||
      nonEmptyString(variant.remoteUrl),
  )
}

/** Whether a media node contains a result that can be rendered or reopened. */
export function hasUsableMediaResult(node: FreeNode): boolean {
  return (
    nodeArtifactIds(node).length > 0 ||
    nodeMediaUrls(node).length > 0 ||
    Boolean(node.variants?.some(variantHasMediaResult))
  )
}

function hasMissingMediaResult(
  localNode: FreeNode,
  serverNode: FreeNode,
): boolean {
  if (
    inferPreviewKind(serverNode.kind, serverNode.previewKind) !==
    inferPreviewKind(localNode.kind, localNode.previewKind)
  ) {
    return true
  }

  const localArtifacts = nodeArtifactIds(localNode)
  const serverArtifacts = new Set(nodeArtifactIds(serverNode))
  if (localArtifacts.some((id) => !serverArtifacts.has(id))) return true

  const localVariants = localNode.variants || []
  if (localVariants.length > 0) {
    const serverVariants = serverNode.variants || []
    if (serverVariants.length === 0) return true
    const serverById = new Map(serverVariants.map((variant) => [variant.id, variant]))
    for (const localVariant of localVariants) {
      const serverVariant = serverById.get(localVariant.id)
      if (!serverVariant) return true
      if (
        variantHasMediaResult(localVariant) &&
        !variantHasMediaResult(serverVariant)
      ) {
        return true
      }
      if (
        localVariant.artifactId &&
        localVariant.artifactId !== serverVariant.artifactId
      ) {
        return true
      }
    }
  }

  // A server node with an empty runtime payload is commonly returned while
  // the durable graph is still catching up. Keep a locally rendered result
  // until the server has a result of its own; URL differences are allowed
  // because artifact URLs may contain cache-busting query parameters.
  return hasUsableMediaResult(localNode) && !hasUsableMediaResult(serverNode)
}

/** Detect a recovered media result that a refresh would silently lose. */
export function hasMissingRecoveredMedia(
  localGraph: FreeGraph,
  serverGraph: FreeGraph,
) {
  const serverById = new Map(serverGraph.nodes.map((node) => [node.id, node]))
  return localGraph.nodes.some((localNode) => {
    if (inferPreviewKind(localNode.kind, localNode.previewKind) === null) {
      return false
    }
    const serverNode = serverById.get(localNode.id)
    return !serverNode || hasMissingMediaResult(localNode, serverNode)
  })
}

/**
 * Select the safest local recovery candidate when two storage generations
 * exist. A blank P0 snapshot can be the result of an earlier hydration race,
 * while the legacy key still contains the last visible media nodes. Keep the
 * non-empty candidate so a startup write cannot turn a recoverable canvas into
 * an empty one.
 */
export function selectFreeGraphRecovery({
  snapshotGraph,
  snapshotRevision = 1,
  snapshotDirty = false,
  legacyGraph,
}: {
  snapshotGraph: FreeGraph | null
  snapshotRevision?: number
  snapshotDirty?: boolean
  legacyGraph: FreeGraph
}): FreeGraphRecoverySelection {
  const revision = Math.max(1, Math.floor(snapshotRevision || 1))
  const snapshotIsUsable = Boolean(snapshotGraph && !isEmptyFreeGraph(snapshotGraph))
  const legacyIsUsable = !isEmptyFreeGraph(legacyGraph)

  if (snapshotIsUsable) {
    return {
      graph: snapshotGraph as FreeGraph,
      revision,
      dirty: Boolean(snapshotDirty),
      source: "snapshot",
    }
  }
  if (legacyIsUsable) {
    return {
      graph: legacyGraph,
      revision,
      dirty: Boolean(snapshotDirty),
      source: "legacy",
    }
  }
  if (snapshotGraph) {
    return {
      graph: snapshotGraph,
      revision,
      dirty: Boolean(snapshotDirty),
      source: "snapshot",
    }
  }
  return {
    graph: legacyGraph,
    revision,
    dirty: false,
    source: legacyIsUsable ? "legacy" : "none",
  }
}

/**
 * Pick the graph that may be rendered when a refresh races local recovery.
 *
 * The API can briefly return an empty head while a recovered graph is already
 * visible. An older response must also never replace a newer local snapshot.
 * During the initial recovery window, every empty server response is
 * ambiguous: an earlier hydration race may already have written an empty
 * autosave/edit head while the recovered local graph is still the only copy
 * containing the media nodes. Once the user edits the recovered canvas,
 * localRecovery is cleared and a newer empty server graph is accepted as an
 * intentional clear.
 */
export function selectFreeGraphForRefresh({
  localGraph,
  localRevision,
  serverGraph,
  serverRevision,
  localRecovery = false,
  preserveLocalOnEmpty = false,
  serverReason: _serverReason = "",
}: {
  localGraph: FreeGraph
  localRevision: number
  serverGraph: FreeGraph
  serverRevision: number
  localRecovery?: boolean
  /** Keep the currently rendered graph while an empty refresh is ambiguous. */
  preserveLocalOnEmpty?: boolean
  serverReason?: string
}): FreeGraphRefreshSelection {
  const normalizedLocalRevision = Math.max(1, Math.floor(localRevision || 1))
  const normalizedServerRevision = Math.max(
    1,
    Math.floor(serverRevision || 1),
  )
  const localIsUsable = !isEmptyFreeGraph(localGraph)
  const serverIsEmpty = isEmptyFreeGraph(serverGraph)
  const isAuthoritativeRuntimeUpdate =
    _serverReason === "generation_result" || _serverReason === "history_restore"
  const preservesRecoveredBootstrap =
    localRecovery && localIsUsable && serverIsEmpty
  const preservesRecoveredStaleHead =
    localRecovery &&
    localIsUsable &&
    !isAuthoritativeRuntimeUpdate &&
    normalizedServerRevision <= normalizedLocalRevision
  // A normalized head is not necessarily the graph that was visible before
  // this page opened. In particular, a late autosave/edit head can be newer
  // than the local recovery revision while still predating a materialized
  // image node that was written only to the local snapshot. The reason is
  // not a reliable freshness signal here: ordinary heads are reported as
  // `edit` or `autosave`, while the authoritative runtime paths use their own
  // reasons. Keep the recovered media until an authoritative runtime update
  // or a server head containing it confirms the node.
  const preservesRecoveredMediaFromStaleHead =
    localRecovery &&
    localIsUsable &&
    !isAuthoritativeRuntimeUpdate &&
    hasMissingRecoveredMedia(localGraph, serverGraph)
  const preservesDisplayedGraph =
    preserveLocalOnEmpty && localIsUsable && serverIsEmpty

  if (
    normalizedServerRevision < normalizedLocalRevision ||
    (normalizedServerRevision === normalizedLocalRevision &&
      localIsUsable &&
      serverIsEmpty) ||
    preservesRecoveredBootstrap ||
    preservesRecoveredStaleHead ||
    preservesRecoveredMediaFromStaleHead ||
    preservesDisplayedGraph
  ) {
    return {
      graph: localGraph,
      revision: normalizedLocalRevision,
      preservedLocal: true,
    }
  }

  return {
    graph: serverGraph,
    revision: normalizedServerRevision,
    preservedLocal: false,
  }
}

/**
 * Choose the graph that is safe to hand to React after persistence reconcile.
 *
 * The persistence controller can legitimately expose an empty server head for
 * one refresh while the canvas already contains a usable graph. That empty
 * snapshot must not win over the graph the user can currently see while local
 * recovery or a runtime edit is still protected. An explicit local clear
 * reaches this function with an empty rendered graph, so it remains clearable.
 */
export function selectDisplayedFreeGraph({
  renderedGraph,
  protectedGraph = null,
  selectedGraph,
  preserveRenderedOnEmpty = false,
  preserveRenderedOnIncomplete = false,
  authoritative = false,
}: {
  renderedGraph: FreeGraph
  /** Last known non-empty recovery graph, retained outside React state. */
  protectedGraph?: FreeGraph | null
  selectedGraph: FreeGraph
  preserveRenderedOnEmpty?: boolean
  /** Keep recovered media while the server graph still lacks its result. */
  preserveRenderedOnIncomplete?: boolean
  /** Runtime result/history restore is allowed to replace recovered media. */
  authoritative?: boolean
}): FreeGraphDisplaySelection {
  const renderedIsUsable = !isEmptyFreeGraph(renderedGraph)
  const protectedIsUsable = Boolean(
    protectedGraph && !isEmptyFreeGraph(protectedGraph),
  )
  const recoveryCandidates = [
    ...(renderedIsUsable ? [renderedGraph] : []),
    ...(protectedIsUsable && protectedGraph ? [protectedGraph] : []),
  ]
  if (
    preserveRenderedOnEmpty &&
    recoveryCandidates.length > 0 &&
    isEmptyFreeGraph(selectedGraph)
  ) {
    return { graph: recoveryCandidates[0], preservedRendered: true }
  }
  if (
    preserveRenderedOnIncomplete &&
    !authoritative &&
    recoveryCandidates.some((candidate) =>
      hasMissingRecoveredMedia(candidate, selectedGraph),
    )
  ) {
    const candidate = recoveryCandidates.find((current) =>
      hasMissingRecoveredMedia(current, selectedGraph),
    )
    if (candidate) return { graph: candidate, preservedRendered: true }
  }
  return { graph: selectedGraph, preservedRendered: false }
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
