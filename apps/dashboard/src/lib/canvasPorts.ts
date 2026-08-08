import type { FreeEdge, FreeGraph, FreeNode } from "@/lib/freeCanvas"

export type CanvasPortType =
  | "text"
  | "image"
  | "video"
  | "audio"
  | "prompt"
  | "reference"
  | "first_frame"
  | "last_frame"

export type CanvasPort = {
  id: string
  type: CanvasPortType
  direction: "input" | "output"
  multiple?: boolean
  label: string
}

const INPUTS: Record<string, CanvasPort[]> = {
  gen_image: [
    { id: "prompt", type: "prompt", direction: "input", label: "提示词" },
    { id: "reference", type: "reference", direction: "input", multiple: true, label: "参考图" },
  ],
  gen_video: [
    { id: "prompt", type: "prompt", direction: "input", label: "提示词" },
    { id: "first_frame", type: "first_frame", direction: "input", label: "首帧" },
    { id: "last_frame", type: "last_frame", direction: "input", label: "尾帧" },
    { id: "reference", type: "reference", direction: "input", multiple: true, label: "参考素材" },
  ],
  tts: [{ id: "text", type: "text", direction: "input", label: "文本" }],
  text: [],
}

const OUTPUTS: Record<string, CanvasPort[]> = {
  gen_image: [{ id: "image", type: "image", direction: "output", label: "图片" }],
  gen_video: [{ id: "video", type: "video", direction: "output", label: "视频" }],
  tts: [{ id: "audio", type: "audio", direction: "output", label: "音频" }],
  text: [{ id: "text", type: "text", direction: "output", label: "文本" }],
}

export function canvasNodePorts(
  node: Pick<FreeNode, "kind">,
  direction: "input" | "output",
): CanvasPort[] {
  return (direction === "input" ? INPUTS : OUTPUTS)[node.kind] || []
}

function compatible(output: CanvasPortType, input: CanvasPortType) {
  return (
    output === input ||
    (output === "text" && input === "prompt") ||
    (output === "image" && ["reference", "first_frame", "last_frame"].includes(input)) ||
    (output === "video" && input === "reference")
  )
}

function explicitPort(edge: FreeEdge, side: "from" | "to") {
  return side === "from" ? edge.fromPort : edge.toPort
}

function preferredInputPort(
  source: FreeNode,
  target: FreeNode,
  existing: FreeEdge[],
): CanvasPort | undefined {
  const output = canvasNodePorts(source, "output")[0]
  const inputs = canvasNodePorts(target, "input")
  if (!output || !inputs.length) return undefined

  if (output.type === "image" && target.kind === "gen_video") {
    if (target.videoMode === "reference") {
      return inputs.find((port) => port.id === "reference")
    }
    const mode = target.videoMode === "last_frame" ? "last_frame" : "first_frame"
    const preferred = inputs.find((port) => port.id === mode)
    const occupied = existing.some((edge) => edge.to === target.id && edge.toPort === mode)
    if (preferred && (!occupied || preferred.multiple)) return preferred
    return inputs.find((port) => port.id === "reference")
  }
  if (output.type === "text") {
    return inputs.find(
      (port) =>
        port.id === "prompt" &&
        !existing.some((edge) => edge.to === target.id && edge.toPort === port.id),
    ) || inputs.find((port) => port.id === "text")
  }
  return inputs.find(
    (port) => compatible(output.type, port.type) &&
      (port.multiple || !existing.some((edge) => edge.to === target.id && edge.toPort === port.id)),
  )
}

/** Resolve old endpoint-only edges to an explicit, typed port pair. */
export function resolveEdgePorts(
  graph: FreeGraph,
  edge: FreeEdge,
  existingEdges: FreeEdge[] = graph.edges,
): Pick<FreeEdge, "fromPort" | "toPort"> | null {
  const source = graph.nodes.find((node) => node.id === edge.from)
  const target = graph.nodes.find((node) => node.id === edge.to)
  if (!source || !target) return null
  const output = canvasNodePorts(source, "output")
  const explicitFromPort = explicitPort(edge, "from")
  const explicitToPort = explicitPort(edge, "to")
  const fromPort = explicitFromPort
    ? output.find((port) => port.id === explicitFromPort)
    : output[0]
  const toPort = explicitToPort
    ? canvasNodePorts(target, "input").find((port) => port.id === explicitToPort)
    : preferredInputPort(source, target, existingEdges)
  if (!fromPort || !toPort || !compatible(fromPort.type, toPort.type)) return null
  return { fromPort: fromPort.id, toPort: toPort.id }
}

export function createTypedEdge(
  graph: FreeGraph,
  from: string,
  to: string,
  id = `e_${from}_${to}`,
): FreeEdge | null {
  if (from === to || graph.edges.some((edge) => edge.from === from && edge.to === to)) return null
  const edge: FreeEdge = { id, from, to }
  const ports = resolveEdgePorts(graph, edge, graph.edges)
  return ports ? { ...edge, ...ports } : null
}

export function normalizeClientEdges(graph: FreeGraph): FreeEdge[] {
  const normalized: FreeEdge[] = []
  for (const edge of graph.edges) {
    const candidate = { ...edge, id: edge.id || `e_${edge.from}_${edge.to}` }
    const ports = resolveEdgePorts({ ...graph, edges: normalized }, candidate, normalized)
    if (!ports) continue
    const target = graph.nodes.find((node) => node.id === candidate.to)
    const targetPort = canvasNodePorts(target || ({ kind: "text" } as FreeNode), "input").find(
      (port) => port.id === ports.toPort,
    )
    if (
      targetPort &&
      !targetPort.multiple &&
      normalized.some((item) => item.to === candidate.to && item.toPort === ports.toPort)
    ) {
      continue
    }
    normalized.push({ ...candidate, ...ports })
  }
  return normalized
}

export function canvasPortLabel(portId: string | undefined) {
  if (!portId) return ""
  const all = [...Object.values(INPUTS), ...Object.values(OUTPUTS)].flat()
  return all.find((port) => port.id === portId)?.label || portId
}
