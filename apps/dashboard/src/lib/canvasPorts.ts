export type CanvasPortType =
  | "text"
  | "image"
  | "video"
  | "audio"
  | "prompt"
  | "reference"
  | "first_frame"
  | "last_frame"
  | "subtitle"
  | "bgm"
  | "voice"
  | "mask"
  | "breakdown"
  | "storyboard"
  | "qa"
  | "experiment"

export type CanvasPort = {
  name: string
  type: CanvasPortType
  multiple?: boolean
}
export const NODE_OUTPUT_PORTS: Record<string, CanvasPort[]> = {
  image_asset: [{ name: "image", type: "image" }],
  video_asset: [{ name: "video", type: "video" }],
  text: [{ name: "text", type: "text" }],
  gen_image: [{ name: "image", type: "image" }],
  gen_video: [{ name: "video", type: "video" }],
  tts: [{ name: "audio", type: "audio" }],
  subtitle: [{ name: "subtitle", type: "subtitle" }],
  bgm: [{ name: "bgm", type: "bgm" }],
  timeline: [{ name: "video", type: "video" }],
  remove_background: [{ name: "image", type: "image" }],
  outpaint: [{ name: "image", type: "image" }],
  upscale: [{ name: "image", type: "image" }],
  inpaint: [{ name: "image", type: "image" }],
  script_breakdown: [{ name: "breakdown", type: "breakdown" }],
  storyboard: [{ name: "storyboard", type: "storyboard" }],
  media_qa: [{ name: "qa", type: "qa" }],
  variant_experiment: [{ name: "experiment", type: "experiment" }],
  publish_video: [{ name: "video", type: "video" }],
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
  subtitle: [{ name: "text", type: "text" }],
  bgm: [{ name: "audio", type: "audio" }],
  timeline: [
    { name: "video", type: "video", multiple: true },
    { name: "voice", type: "voice" },
    { name: "bgm", type: "bgm" },
    { name: "subtitle", type: "subtitle" },
  ],
  remove_background: [{ name: "image", type: "image" }],
  outpaint: [{ name: "image", type: "image" }],
  upscale: [{ name: "image", type: "image" }],
  inpaint: [
    { name: "image", type: "image" },
    { name: "mask", type: "mask" },
  ],
  script_breakdown: [{ name: "text", type: "text" }],
  storyboard: [{ name: "breakdown", type: "breakdown" }],
  media_qa: [{ name: "video", type: "video" }],
  variant_experiment: [{ name: "video", type: "video", multiple: true }],
  publish_video: [
    { name: "video", type: "video" },
    { name: "qa", type: "qa" },
    { name: "experiment", type: "experiment" },
  ],
}

const COMPATIBLE_INPUTS: Record<string, string[]> = {
  text: ["text", "prompt"],
  image: ["image", "first_frame", "last_frame", "mask", "reference"],
  video: ["video"],
  audio: ["audio", "voice"],
  bgm: ["bgm"],
  subtitle: ["subtitle"],
  breakdown: ["breakdown"],
  storyboard: ["storyboard"],
  qa: ["qa"],
  experiment: ["experiment"],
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
  const names = COMPATIBLE_INPUTS[fromPort.type] || []
  const toPort =
    requested ||
    names
      .map((name) => inputs.find((port) => port.name === name))
      .find((port) => Boolean(port) && (port!.multiple || !used.has(port!.name)))
  if (!toPort) return null
  if (!names.includes(toPort.type)) return null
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
