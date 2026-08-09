import {
  AudioLines,
  Brush,
  Clapperboard,
  FileText,
  Images,
  LoaderCircle,
  Maximize2,
  Scissors,
  Volume2,
  ZoomIn,
} from "lucide-react"

import {
  freeNodeWidth,
  type FreeNode,
  type FreeNodeKind,
} from "@/lib/freeCanvas"
import { cn } from "@/lib/utils"

const IMAGE_ACTIONS = [
  { action: "remove_background", label: "抠图", Icon: Scissors },
  { action: "outpaint", label: "扩图", Icon: Maximize2 },
  { action: "upscale", label: "超分", Icon: ZoomIn },
  { action: "inpaint", label: "局部重绘", Icon: Brush },
] as const

const VIDEO_ACTIONS = [
  { action: "extract_keyframes", label: "提取关键帧", Icon: Images },
  { action: "subtitle", label: "字幕", Icon: FileText },
  { action: "bgm", label: "BGM", Icon: AudioLines },
  { action: "timeline", label: "剪辑成片", Icon: Clapperboard },
] as const

export type NodeContextAction = FreeNodeKind | "extract_keyframes"

function actionsForNode(kind: FreeNodeKind) {
  if (
    [
      "image_asset",
      "gen_image",
      "remove_background",
      "outpaint",
      "upscale",
      "inpaint",
    ].includes(kind)
  ) {
    return IMAGE_ACTIONS
  }
  if (kind === "video_asset" || kind === "gen_video" || kind === "timeline") {
    return VIDEO_ACTIONS
  }
  if (kind === "text") {
    return [
      { action: "subtitle", label: "字幕", Icon: FileText },
      { action: "tts", label: "转语音", Icon: Volume2 },
    ] as const
  }
  if (kind === "tts") {
    return [
      { action: "bgm", label: "BGM", Icon: AudioLines },
      { action: "timeline", label: "剪辑成片", Icon: Clapperboard },
    ] as const
  }
  if (kind === "subtitle" || kind === "bgm") {
    return [
      { action: "timeline", label: "加入成片", Icon: Clapperboard },
    ] as const
  }
  return []
}

export function NodeContextToolbar({
  node,
  disabled = false,
  onAction,
  busyAction,
}: {
  node: FreeNode
  disabled?: boolean
  onAction: (action: NodeContextAction) => void
  busyAction?: NodeContextAction | null
}) {
  const actions = actionsForNode(node.kind)
  if (!actions.length) return null

  return (
    <div
      data-node-context-toolbar
      role="toolbar"
      aria-label={`${node.title}快捷工具`}
      className="absolute z-[75] flex -translate-x-1/2 -translate-y-full items-center gap-0.5 rounded-xl border border-white/12 bg-[oklch(0.155_0.012_280/0.96)] p-1.5 shadow-[0_16px_42px_oklch(0_0_0/0.52),inset_0_1px_0_oklch(1_0_0/0.06)] backdrop-blur-xl"
      style={{ left: node.x + freeNodeWidth(node.kind) / 2, top: node.y - 10 }}
      onPointerDown={(event) => event.stopPropagation()}
      onClick={(event) => event.stopPropagation()}
    >
      {actions.map((item, index) => {
        const action = item.action
        const active = busyAction === action
        const Icon = active ? LoaderCircle : item.Icon
        return (
          <button
            key={action}
            type="button"
            disabled={disabled || Boolean(busyAction)}
            aria-label={active ? `正在${item.label}` : item.label}
            onClick={() => onAction(action)}
            className={cn(
              "group/tool relative flex size-9 items-center justify-center rounded-lg text-muted-foreground transition duration-150",
              "hover:bg-white/10 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60",
              "disabled:cursor-not-allowed disabled:opacity-35",
              index === 0 && "text-foreground/85",
            )}
          >
            <Icon
              className={cn("size-4", active && "animate-spin")}
              strokeWidth={1.8}
            />
            <span
              role="tooltip"
              className="pointer-events-none absolute bottom-full left-1/2 mb-2 -translate-x-1/2 whitespace-nowrap rounded-md border border-white/10 bg-[oklch(0.12_0.01_280/0.98)] px-2 py-1 text-[10px] font-medium text-foreground opacity-0 shadow-xl transition group-hover/tool:opacity-100 group-focus-visible/tool:opacity-100"
            >
              {active ? `正在${item.label}…` : item.label}
            </span>
          </button>
        )
      })}
    </div>
  )
}
