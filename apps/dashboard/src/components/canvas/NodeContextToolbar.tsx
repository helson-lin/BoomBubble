import { useState } from "react"
import {
  Brush,
  Clapperboard,
  Download,
  Images,
  LoaderCircle,
  Maximize2,
  Scissors,
  Volume2,
  ZoomIn,
} from "lucide-react"

import { browserMediaUrl } from "@/lib/api"
import {
  freeNodeWidth,
  type FreeNode,
  type FreeNodeKind,
} from "@/lib/freeCanvas"
import {
  downloadMediaFile,
  mediaDownloadFilename,
} from "@/components/ui/media-player"
import { cn } from "@/lib/utils"

const IMAGE_ACTIONS = [
  { action: "remove_background", label: "抠图", Icon: Scissors },
  { action: "outpaint", label: "扩图", Icon: Maximize2 },
  { action: "upscale", label: "超分", Icon: ZoomIn },
  { action: "inpaint", label: "局部重绘", Icon: Brush },
] as const

const VIDEO_ACTIONS = [
  { action: "extract_keyframes", label: "提取关键帧", Icon: Images },
  { action: "timeline", label: "剪辑成片", Icon: Clapperboard },
] as const

export type NodeContextAction = FreeNodeKind | "extract_keyframes"

function mediaKindForNode(node: FreeNode): "image" | "video" | null {
  if (node.previewKind === "video") return "video"
  if (node.previewKind === "image") return "image"

  if (
    ["video_asset", "gen_video", "timeline"].includes(node.kind)
  ) {
    return "video"
  }

  if (
    [
      "image_asset",
      "gen_image",
      "remove_background",
      "outpaint",
      "upscale",
      "inpaint",
    ].includes(node.kind)
  ) {
    return "image"
  }

  return null
}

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
    return [{ action: "tts", label: "转语音", Icon: Volume2 }] as const
  }
  if (kind === "tts") {
    return [
      { action: "timeline", label: "剪辑成片", Icon: Clapperboard },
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
  const mediaKind = mediaKindForNode(node)
  const mediaUrl = browserMediaUrl(
    node.previewUrl || node.remoteUrl || node.outputUri,
  )
  const [isDownloading, setIsDownloading] = useState(false)

  if (!actions.length && !(mediaUrl && mediaKind)) return null

  const handleDownload = () => {
    if (!mediaUrl || !mediaKind || isDownloading) return

    setIsDownloading(true)
    void downloadMediaFile(
      mediaUrl,
      mediaDownloadFilename(mediaKind, {
        title: node.title,
        url: mediaUrl,
      }),
    )
      .catch((error) => {
        console.error("Failed to download media", error)
      })
      .finally(() => setIsDownloading(false))
  }

  return (
    <div
      data-node-context-toolbar
      role="toolbar"
      aria-label={`${node.title}快捷工具`}
      className="glass-deep absolute z-[75] flex w-max max-w-none -translate-x-1/2 -translate-y-full items-center gap-0.5 rounded-full px-1.5 py-1 text-popover-foreground"
      style={{ left: node.x + freeNodeWidth(node) / 2, top: node.y - 10 }}
      onPointerDown={(event) => event.stopPropagation()}
      onClick={(event) => event.stopPropagation()}
    >
      {mediaUrl && mediaKind ? (
        <button
          type="button"
          data-testid="download-media"
          disabled={disabled || Boolean(busyAction) || isDownloading}
          aria-label={isDownloading ? "正在下载媒体" : "下载媒体"}
          title={isDownloading ? "正在下载媒体" : "下载媒体"}
          onClick={handleDownload}
          className={cn(
            "flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2.5 text-[11px] font-medium tracking-tight text-muted-foreground transition duration-150",
            "hover:bg-accent hover:text-accent-foreground",
            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50",
            "disabled:cursor-not-allowed disabled:opacity-35",
          )}
        >
          {isDownloading ? (
            <LoaderCircle className="size-3.5 animate-spin" strokeWidth={1.8} />
          ) : (
            <Download className="size-3.5" strokeWidth={1.8} />
          )}
          <span className="whitespace-nowrap">
            {isDownloading ? "正在下载媒体" : "下载媒体"}
          </span>
        </button>
      ) : null}
      {actions.map((item) => {
        const action = item.action
        const active = busyAction === action
        const Icon = active ? LoaderCircle : item.Icon
        return (
          <button
            key={action}
            type="button"
            disabled={disabled || Boolean(busyAction)}
            aria-label={active ? `正在${item.label}` : item.label}
            title={active ? `正在${item.label}…` : item.label}
            onClick={() => onAction(action)}
            className={cn(
              "flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2.5 text-[11px] font-medium tracking-tight text-muted-foreground transition duration-150",
              "hover:bg-accent hover:text-accent-foreground",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50",
              "disabled:cursor-not-allowed disabled:opacity-35",
            )}
          >
            <Icon
              className={cn("size-3.5 shrink-0", active && "animate-spin")}
              strokeWidth={1.8}
            />
            <span className="whitespace-nowrap">
              {active ? `正在${item.label}` : item.label}
            </span>
          </button>
        )
      })}
    </div>
  )
}
