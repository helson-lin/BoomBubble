import { useRef, useState } from "react"
import {
  CheckCircle2,
  Circle,
  Film,
  Image as ImageIcon,
  Mic,
  Package,
  Pause,
  Play,
  ShieldCheck,
  Sparkles,
  Clapperboard,
  FileText,
  ScanSearch,
  Upload,
  XCircle,
} from "lucide-react"

import { DotMatrixLoader } from "@/components/ui/dot-matrix-loader"
import { MediaImage, MediaLoadFallback } from "@/components/ui/media-player"
import { cn } from "@/lib/utils"
import type { TaskStatus } from "@/lib/api"
import { isMediaNode, nodeSize } from "@/lib/pipeline"

const ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  input: Upload,
  validate_product: ScanSearch,
  generate_script: FileText,
  compliance_review: ShieldCheck,
  generate_storyboard: Clapperboard,
  process_assets: ImageIcon,
  synthesize_voice: Mic,
  compose_video: Film,
  qa_check: CheckCircle2,
  generate_variants: Sparkles,
  output: Package,
}

export type NodeVisualStatus =
  | TaskStatus
  | "idle"
  | "ready"
  | "active"

export type NodeMediaPreview = {
  kind: "image" | "video"
  urls: string[]
}

function StatusGlyph({ status }: { status: NodeVisualStatus }) {
  if (status === "success" || status === "ready")
    return <CheckCircle2 className="size-3.5 text-emerald-500" />
  if (status === "failed") return <XCircle className="size-3.5 text-red-500" />
  if (status === "running" || status === "active")
    return <DotMatrixLoader size={3.5} className="text-amber-500" />
  if (status === "skipped")
    return <Circle className="size-3.5 text-slate-400" />
  return <Circle className="size-3.5 text-slate-300" />
}

/** Inline video on compose/output cards — click to play / pause preview. */
function VideoPreview({ src }: { src: string }) {
  const ref = useRef<HTMLVideoElement>(null)
  const [playing, setPlaying] = useState(false)
  const [ready, setReady] = useState(false)
  const [failed, setFailed] = useState(false)

  function toggle(e: React.SyntheticEvent) {
    e.stopPropagation()
    e.preventDefault()
    const v = ref.current
    if (!v) return
    if (v.paused) {
      void v
        .play()
        .then(() => setPlaying(true))
        .catch(() => setPlaying(false))
    } else {
      v.pause()
      setPlaying(false)
    }
  }

  return (
    <div
      className="group/video media-void relative min-h-0 flex-1 cursor-pointer"
      onPointerDown={(e) => {
        // Don't start node drag when scrubbing / tapping play
        e.stopPropagation()
      }}
      onClick={toggle}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          toggle(e)
        }
      }}
      role="button"
      tabIndex={0}
      aria-label={playing ? "暂停预览" : "播放预览"}
      title={playing ? "点击暂停" : "点击播放"}
    >
      <video
        ref={ref}
        src={src}
        className="pointer-events-none absolute inset-0 size-full object-cover"
        muted
        loop
        playsInline
        preload="auto"
        draggable={false}
        onError={() => setFailed(true)}
        onLoadedData={() => setReady(true)}
        onCanPlay={() => setReady(true)}
        onLoadedMetadata={(e) => {
          if (e.currentTarget.readyState >= 2) setReady(true)
        }}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
      />
      {failed && <MediaLoadFallback kind="video" label="视频预览不可用" />}
      {/* Dim + play affordance when paused */}
      <div
        className={cn(
          "pointer-events-none absolute inset-0 flex items-center justify-center transition",
          playing
            ? "bg-transparent opacity-0 group-hover/video:bg-[var(--scrim)] group-hover/video:opacity-100"
            : "bg-[var(--scrim)] opacity-100",
        )}
      >
        <span
          className={cn(
            "chrome-on-media flex size-9 items-center justify-center rounded-full border border-border bg-[var(--scrim)] backdrop-blur-sm",
            !ready && "opacity-50",
          )}
        >
          {playing ? (
            <Pause className="size-4 fill-current" />
          ) : (
            <Play className="size-4 translate-x-px fill-current" />
          )}
        </span>
      </div>
    </div>
  )
}

function MediaBody({ media }: { media: NodeMediaPreview }) {
  if (media.kind === "video" && media.urls[0]) {
    return <VideoPreview src={media.urls[0]} />
  }

  const urls = media.urls.slice(0, 3)
  if (!urls.length) {
    return (
      <div className="media-void-soft flex min-h-0 flex-1 flex-col items-center justify-center gap-1 text-[color:var(--node-muted-foreground)]">
        <ImageIcon className="size-6 opacity-40" />
        <span className="text-[11px]">暂无预览</span>
      </div>
    )
  }

  if (urls.length === 1) {
    return (
      <div className="media-void relative min-h-0 flex-1">
        <MediaImage
          src={urls[0]}
          alt=""
          fit="cover"
          loading="eager"
          className="pointer-events-none absolute inset-0 size-full"
          mediaClassName="pointer-events-none"
        />
      </div>
    )
  }

  return (
    <div
      className={cn(
        "media-void grid min-h-0 flex-1 gap-px",
        urls.length === 2 ? "grid-cols-2" : "grid-cols-3",
      )}
    >
      {urls.map((u) => (
        <div key={u} className="media-void relative min-h-0 overflow-hidden">
          <MediaImage
            src={u}
            alt=""
            fit="cover"
            loading="eager"
            className="pointer-events-none absolute inset-0 size-full"
            mediaClassName="pointer-events-none"
          />
        </div>
      ))}
    </div>
  )
}

export function PipelineNodeCard({
  id,
  title,
  subtitle,
  status,
  message,
  selected,
  x,
  y,
  onClick,
  onDragStart,
  thumbUrl,
  media,
}: {
  id: string
  title: string
  subtitle: string
  status: NodeVisualStatus
  message?: string | null
  selected: boolean
  x: number
  y: number
  onClick: () => void
  onDragStart?: (e: React.PointerEvent, id: string) => void
  thumbUrl?: string | null
  /** Inline image/video preview (素材生图 / 视频合成) */
  media?: NodeMediaPreview | null
}) {
  const Icon = ICONS[id] || Package
  const running = status === "running" || status === "active"
  const ok = status === "success" || status === "ready"
  const bad = status === "failed"
  const { w, h } = nodeSize(id)
  const showMedia = Boolean(media && isMediaNode(id))

  return (
    <div
      data-pipeline-node={id}
      role="button"
      tabIndex={0}
      onClick={onClick}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault()
          onClick()
        }
      }}
      onPointerDown={(e) => {
        if (e.button !== 0) return
        e.stopPropagation()
        onDragStart?.(e, id)
      }}
      style={{ left: x, top: y, width: w, height: h }}
      className={cn(
            "glass-node absolute flex cursor-grab flex-col overflow-hidden rounded-md border border-border text-left transition active:cursor-grabbing",
        "hover:border-primary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40",
        "touch-none select-none",
        selected && "border-primary ring-2 ring-primary/35 z-10",
        running && "border-[color:var(--warning)]/70",
        bad && "border-destructive/70",
      )}
    >
      {/* Header strip */}
      <div className="flex shrink-0 items-center gap-1.5 border-b border-border px-2 py-1.5">
        <div
          className={cn(
            "flex size-6 shrink-0 items-center justify-center rounded-full",
            running
              ? "bg-[color:oklch(0.78_0.12_85/0.18)] text-[color:var(--warning)]"
              : "bg-primary/15 text-primary",
            ok &&
              "bg-[color:oklch(0.72_0.12_155/0.18)] text-[color:var(--success)]",
            bad && "bg-destructive/15 text-destructive",
          )}
        >
          <Icon className="size-3" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1">
            <span className="truncate text-[11px] font-semibold leading-tight">
              {title}
            </span>
            <StatusGlyph status={status} />
          </div>
          <p className="truncate text-[11px] text-[color:var(--node-muted-foreground)]">
            {showMedia
              ? message?.includes("模型")
                ? message
                : subtitle
              : subtitle}
          </p>
        </div>
      </div>

      {showMedia && media ? (
        <>
          <MediaBody media={media} />
          <div className="shrink-0 border-t border-border px-2 py-1">
            <p className="line-clamp-1 text-[11px] text-[color:var(--node-muted-foreground)]">
              {message ||
                (running
                  ? "生成中…"
                  : ok
                    ? media.kind === "video"
                      ? media.urls[0]
                        ? "点击画面播放"
                        : "成片预览"
                      : `${media.urls.length || 0} 张图`
                    : "等待产出")}
            </p>
          </div>
        </>
      ) : (
        <div className="flex min-h-0 flex-1 items-center gap-1.5 px-2.5 py-1.5">
          {thumbUrl ? (
            <img
              src={thumbUrl}
              alt=""
              className="pointer-events-none size-7 shrink-0 rounded-md border border-border object-cover"
              draggable={false}
            />
          ) : null}
          <p className="line-clamp-2 min-w-0 flex-1 text-[11px] leading-snug text-[color:var(--node-muted-foreground)]">
            {message ||
              (status === "pending" || status === "idle"
                ? "等待中"
                : status === "running" || status === "active"
                  ? "执行中…"
                  : status === "skipped"
                    ? "已跳过"
                    : status === "success" || status === "ready"
                      ? "完成"
                      : status === "failed"
                        ? "失败"
                        : "—")}
          </p>
        </div>
      )}
    </div>
  )
}
