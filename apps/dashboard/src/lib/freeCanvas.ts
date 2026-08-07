/** Free-canvas graph model (local + job.meta.free_graph). */

export type FreeNodeKind = "gen_image" | "gen_video"

export type FreeNode = {
  id: string
  kind: FreeNodeKind
  title: string
  x: number
  y: number
  prompt: string
  /** Model endpoint id */
  model?: string
  /** Media model channel, selected independently from the model id. */
  modelProvider?: string
  /** e.g. 9:16 */
  aspectRatio?: string
  /** Video only 4–15 */
  durationSec?: number
  status?: "idle" | "running" | "success" | "failed"
  message?: string
  artifactIds?: string[]
  previewUrl?: string | null
  previewKind?: "image" | "video" | null
  outputUri?: string | null
  remoteUrl?: string | null
}

export type FreeEdge = {
  id: string
  from: string
  to: string
}

export type FreeGraph = {
  nodes: FreeNode[]
  edges: FreeEdge[]
}

export const FREE_NODE_W = 200
export const FREE_NODE_H = 268

export const ASPECT_OPTIONS = [
  { id: "9:16", label: "9:16 竖屏" },
  { id: "16:9", label: "16:9 横屏" },
  { id: "1:1", label: "1:1 方图" },
  { id: "3:4", label: "3:4" },
  { id: "4:3", label: "4:3" },
] as const

export const DURATION_OPTIONS = [5, 8, 10, 12, 15] as const

export function freeNodeLabel(kind: FreeNodeKind): string {
  return kind === "gen_image" ? "生图" : "生成视频"
}

export function newFreeNodeId(): string {
  return `fn_${Math.random().toString(36).slice(2, 9)}`
}

export function createFreeNode(
  kind: FreeNodeKind,
  pos: { x: number; y: number },
  defaults?: {
    imageModel?: string
    videoModel?: string
    imageProvider?: string
    videoProvider?: string
  },
): FreeNode {
  return {
    id: newFreeNodeId(),
    kind,
    title: freeNodeLabel(kind),
    x: pos.x,
    y: pos.y,
    prompt: "",
    content: kind === "text" ? "" : undefined,
    model:
      kind === "gen_image"
        ? defaults?.imageModel || "doubao-seedream-5-0-lite-260128"
        : kind === "gen_video"
          ? defaults?.videoModel || "doubao-seedance-2-0-mini-260615"
          : undefined,
    modelProvider:
      kind === "gen_image"
        ? defaults?.imageProvider || "volcengine"
        : kind === "gen_video"
          ? defaults?.videoProvider || "volcengine"
          : undefined,
    aspectRatio: kind === "tts" || kind === "text" ? undefined : "9:16",
    imageSize: kind === "gen_image" ? "1440x2560" : undefined,
    videoResolution: kind === "gen_video" ? "720p" : undefined,
    videoMode: kind === "gen_video" ? "first_frame" : undefined,
    durationSec: kind === "gen_video" ? 10 : undefined,
    variantCount: kind === "gen_image" || kind === "gen_video" ? 1 : undefined,
    cameraControl:
      kind === "gen_image" || kind === "gen_video"
        ? { ...DEFAULT_CAMERA_CONTROL }
        : undefined,
    provider: kind === "tts" ? "tencent" : undefined,
    voice: kind === "tts" ? "101001" : undefined,
    status: "idle",
  }
}

export function emptyFreeGraph(): FreeGraph {
  return { nodes: [], edges: [] }
}

export function parentIds(graph: FreeGraph, nodeId: string): string[] {
  return graph.edges.filter((e) => e.to === nodeId).map((e) => e.from)
}

export function childIds(graph: FreeGraph, nodeId: string): string[] {
  return graph.edges.filter((e) => e.from === nodeId).map((e) => e.to)
}

export function canConnect(
  graph: FreeGraph,
  from: string,
  to: string,
): boolean {
  if (from === to) return false
  if (graph.edges.some((e) => e.from === from && e.to === to)) return false
  const seen = new Set<string>([to])
  const q = [to]
  while (q.length) {
    const cur = q.pop()!
    for (const c of childIds(graph, cur)) {
      if (c === from) return false
      if (!seen.has(c)) {
        seen.add(c)
        q.push(c)
      }
    }
  }
  const a = graph.nodes.find((n) => n.id === from)
  const b = graph.nodes.find((n) => n.id === to)
  if (!a || !b) return false
  if (b.kind === "gen_video" && a.kind !== "gen_image") return false
  return true
}

export function freeCanvasSize(graph: FreeGraph) {
  let maxX = 720
  let maxY = 480
  for (const n of graph.nodes) {
    maxX = Math.max(maxX, n.x + FREE_NODE_W + 100)
    maxY = Math.max(maxY, n.y + FREE_NODE_H + 140)
  }
  return { width: maxX, height: maxY }
}
