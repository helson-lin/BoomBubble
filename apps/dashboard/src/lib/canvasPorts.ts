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
  name: string
  type: CanvasPortType
  multiple?: boolean
}
export const NODE_OUTPUT_PORTS: Record<string, CanvasPort[]> = {
  text: [{ name: "text", type: "text" }],
  gen_image: [{ name: "image", type: "image" }],
  gen_video: [{ name: "video", type: "video" }],
  tts: [{ name: "audio", type: "audio" }],
}

export const NODE_INPUT_PORTS: Record<string, CanvasPort[]> = {
  text: [{ name: "prompt", type: "prompt" }],
  gen_image: [
    { name: "prompt", type: "prompt" },
    { name: "reference", type: "reference", multiple: true },
  ],
  gen_video: [
    { name: "prompt", type: "prompt" },
    { name: "first_frame", type: "first_frame" },
    { name: "last_frame", type: "last_frame" },
    { name: "reference", type: "reference", multiple: true },
  ],
  tts: [{ name: "text", type: "text" }],
}

export type CanvasPortConnection = {
  fromPort: CanvasPort
  toPort: CanvasPort
}

function findPort(ports: CanvasPort[], name?: string): CanvasPort | undefined {
  return name ? ports.find((port) => port.name === name) : undefined
}

export function resolveCanvasPorts(
  fromKind: string,
  toKind: string,
  existingEdges: Array<{ to: string; toPort?: string }>,
  toNodeId: string,
  requestedFromPort?: string,
  requestedToPort?: string,
): CanvasPortConnection | null {
  const outputs = NODE_OUTPUT_PORTS[fromKind] || []
  const inputs = NODE_INPUT_PORTS[toKind] || []
  const fromPort = findPort(outputs, requestedFromPort) || outputs[0]
  if (!fromPort) return null
  const used = new Set(
    existingEdges
      .filter((edge) => edge.to === toNodeId)
      .map((edge) => edge.toPort)
      .filter((port): port is string => Boolean(port)),
  )
  const requested = findPort(inputs, requestedToPort)
  const names =
    fromPort.type === "text"
      ? ["text", "prompt"]
      : fromPort.type === "image"
        ? ["first_frame", "last_frame", "reference"]
        : []
  const toPort =
    requested ||
    names
      .map((name) => inputs.find((port) => port.name === name))
      .find((port) => Boolean(port) && (port!.multiple || !used.has(port!.name)))
  if (!toPort) return null
  if (fromPort.type === "text" && !["text", "prompt"].includes(toPort.type)) return null
  if (fromPort.type === "image" && !["first_frame", "last_frame", "reference"].includes(toPort.type)) {
    return null
  }
  if (!toPort.multiple && used.has(toPort.name)) return null
  return { fromPort, toPort }
}

export function canConnectCanvasPorts(
  fromKind: string,
  toKind: string,
  existingEdges: Array<{ to: string; toPort?: string }>,
  toNodeId: string,
  requestedFromPort?: string,
  requestedToPort?: string,
): boolean {
  return Boolean(
    resolveCanvasPorts(
      fromKind,
      toKind,
      existingEdges,
      toNodeId,
      requestedFromPort,
      requestedToPort,
    ),
  )
}