/** Registered Agent capability layout & labels for the smart canvas. */

export const PIPELINE_ORDER = [
  "validate_product",
  "generate_script",
  "compliance_review",
  "generate_storyboard",
  "process_assets",
  "synthesize_voice",
  "compose_video",
  "qa_check",
  "generate_variants",
] as const

export type PipelineTaskName = (typeof PIPELINE_ORDER)[number]

export type CanvasNodeDef = {
  id: string
  taskName?: string
  title: string
  subtitle: string
  /** layout column 0..n */
  col: number
  /** layout row 0 | 1 (for parallel) */
  row: number
  /** optional parent node ids for edges */
  parents: string[]
}

/** Fixed graph: input → … → parallel assets/voice → compose → … → output */
export const CANVAS_NODES: CanvasNodeDef[] = [
  {
    id: "input",
    taskName: "input",
    title: "商品输入",
    subtitle: "图片 · 卖点 · 时长",
    col: 0,
    row: 0,
    parents: [],
  },
  {
    id: "validate_product",
    taskName: "validate_product",
    title: "商品校验",
    subtitle: "校验 Brief",
    col: 1,
    row: 0,
    parents: ["input"],
  },
  {
    id: "generate_script",
    taskName: "generate_script",
    title: "脚本生成",
    subtitle: "口播文案",
    col: 2,
    row: 0,
    parents: ["validate_product"],
  },
  {
    id: "compliance_review",
    taskName: "compliance_review",
    title: "合规审核",
    subtitle: "风控 / 改写",
    col: 3,
    row: 0,
    parents: ["generate_script"],
  },
  {
    id: "generate_storyboard",
    taskName: "generate_storyboard",
    title: "分镜",
    subtitle: "镜头 / 字幕",
    col: 4,
    row: 0,
    parents: ["compliance_review"],
  },
  {
    id: "process_assets",
    taskName: "process_assets",
    title: "素材生图",
    subtitle: "参考图 / 分镜图",
    col: 5,
    row: 0,
    parents: ["generate_storyboard"],
  },
  {
    id: "synthesize_voice",
    taskName: "synthesize_voice",
    title: "口播 TTS",
    subtitle: "可选 · 可跳过",
    col: 5,
    row: 1,
    parents: ["generate_storyboard"],
  },
  {
    id: "compose_video",
    taskName: "compose_video",
    title: "视频合成",
    subtitle: "Seedance + 成片",
    col: 6,
    row: 0,
    parents: ["process_assets", "synthesize_voice"],
  },
  {
    id: "qa_check",
    taskName: "qa_check",
    title: "质检",
    subtitle: "时长 / 规范",
    col: 7,
    row: 0,
    parents: ["compose_video"],
  },
  {
    id: "generate_variants",
    taskName: "generate_variants",
    title: "变体",
    subtitle: "多 Hook",
    col: 8,
    row: 0,
    parents: ["qa_check"],
  },
  {
    id: "output",
    taskName: "output",
    title: "成片输出",
    subtitle: "预览交付",
    col: 9,
    row: 0,
    parents: ["generate_variants"],
  },
]

/** Compact card ~ 3:2 — denser capability graph on canvas */
export const NODE_W = 148
export const NODE_H = 100
/** Media-preview cards (images / video) */
export const NODE_MEDIA_W = 168
export const NODE_MEDIA_H = 210
export const COL_GAP = 40
export const ROW_GAP = 32
export const PAD_X = 36
export const PAD_Y = 56

export type NodePos = { x: number; y: number }

/** Nodes that show inline image/video previews */
export function isMediaNode(id: string): boolean {
  return id === "process_assets" || id === "compose_video" || id === "output"
}

export function nodeSize(id: string): { w: number; h: number } {
  if (isMediaNode(id)) return { w: NODE_MEDIA_W, h: NODE_MEDIA_H }
  return { w: NODE_W, h: NODE_H }
}

export function nodePosition(col: number, row: number): NodePos {
  return {
    x: PAD_X + col * (NODE_MEDIA_W + COL_GAP),
    y: PAD_Y + row * (NODE_MEDIA_H + ROW_GAP),
  }
}

/** Default graph layout keyed by node id */
export function defaultNodeLayout(): Record<string, NodePos> {
  const m: Record<string, NodePos> = {}
  for (const n of CANVAS_NODES) {
    m[n.id] = nodePosition(n.col, n.row)
  }
  return m
}

export function canvasSize(layout?: Record<string, NodePos>) {
  if (!layout) {
    const maxCol = Math.max(...CANVAS_NODES.map((n) => n.col))
    const maxRow = Math.max(...CANVAS_NODES.map((n) => n.row))
    return {
      width: PAD_X * 2 + (maxCol + 1) * NODE_MEDIA_W + maxCol * COL_GAP,
      height: PAD_Y * 2 + (maxRow + 1) * NODE_MEDIA_H + maxRow * ROW_GAP + 40,
    }
  }
  let maxX = 0
  let maxY = 0
  for (const [id, p] of Object.entries(layout)) {
    const { w, h } = nodeSize(id)
    maxX = Math.max(maxX, p.x + w)
    maxY = Math.max(maxY, p.y + h)
  }
  return {
    width: Math.max(1200, maxX + PAD_X + 80),
    height: Math.max(480, maxY + PAD_Y + 80),
  }
}

export const ZOOM_MIN = 0.4
export const ZOOM_MAX = 2
export const ZOOM_STEP = 0.1

export function taskArtifacts(
  taskName: string,
  artifacts: { artifact_type: string; uri: string; metadata?: Record<string, unknown> }[],
) {
  // Heuristic mapping task → related artifacts for mini preview
  const map: Record<string, string[]> = {
    process_assets: ["cover", "timeline"],
    synthesize_voice: ["audio"],
    compose_video: ["video"],
    generate_script: ["script"],
    compliance_review: ["compliance", "script"],
    generate_storyboard: ["storyboard", "subtitle"],
    qa_check: ["qa"],
    generate_variants: ["variant_manifest"],
    output: ["video", "cover", "audio"],
  }
  const types = map[taskName] || []
  if (!types.length) return []
  return artifacts.filter((a) => types.includes(a.artifact_type))
}
