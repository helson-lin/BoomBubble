import { useEffect, useRef, useState } from "react"
import { CircleAlert, Trash2 } from "lucide-react"

import {
  freeNodeHeight,
  freeNodeWidth,
  type FreeNode,
} from "@/lib/freeCanvas"
import { cn } from "@/lib/utils"

const IMAGE_PROCESSING_KINDS = [
  "remove_background",
  "outpaint",
  "upscale",
  "inpaint",
] as const

function isImageGenerationKind(kind: FreeNode["kind"]) {
  return (
    kind === "gen_image" ||
    IMAGE_PROCESSING_KINDS.includes(
      kind as (typeof IMAGE_PROCESSING_KINDS)[number],
    )
  )
}

function failureSummary(detail: string) {
  const normalized = detail.toLowerCase()
  if (
    normalized.includes("resourceunavailable.notexist") ||
    normalized.includes("服务未开通")
  ) {
    return "渠道服务尚未开通"
  }
  if (
    normalized.includes("unauthorized") ||
    normalized.includes("authentication") ||
    normalized.includes("凭证")
  ) {
    return "渠道凭证校验失败"
  }
  if (
    normalized.includes("unknownparameter") ||
    normalized.includes("invalidparameter") ||
    normalized.includes("parameter")
  ) {
    return "当前模型参数不兼容"
  }
  if (normalized.includes("timeout") || normalized.includes("超时")) {
    return "请求超时，未收到生成结果"
  }
  if (normalized.includes("ratelimit") || normalized.includes("频率")) {
    return "渠道请求繁忙，请稍后重试"
  }
  return "生成服务返回错误"
}

/**
 * Full-card generation state for gen_image / gen_video.
 * Aligned to media-first node geometry (full plate, rounded-xl) and the
 * same studio exposure language as MediaLoadOverlay.
 */
export function NodeGenerationOverlay({
  node,
  height,
  onOpenConfig,
  onDelete,
  onDragStart,
}: {
  node: FreeNode
  height?: number
  onOpenConfig: () => void
  onDelete: () => void
  onDragStart?: (event: React.PointerEvent) => void
}) {
  const rootRef = useRef<HTMLDivElement>(null)
  const [visible, setVisible] = useState(true)
  const [errorDetailsOpen, setErrorDetailsOpen] = useState(false)
  const mediaNode =
    isImageGenerationKind(node.kind) ||
    node.kind === "gen_video" ||
    (node.kind === "tts" && node.status === "failed")
  const activeState = node.status === "running" || node.status === "failed"

  useEffect(() => {
    const element = rootRef.current
    if (!element || node.status !== "running") return

    const updateVisibility = () =>
      setVisible(document.visibilityState === "visible")
    const observer = new IntersectionObserver(
      ([entry]) =>
        setVisible(
          entry.isIntersecting && document.visibilityState === "visible",
        ),
      { rootMargin: "80px" },
    )
    observer.observe(element)
    document.addEventListener("visibilitychange", updateVisibility)
    return () => {
      observer.disconnect()
      document.removeEventListener("visibilitychange", updateVisibility)
    }
  }, [node.status])

  useEffect(() => {
    if (!errorDetailsOpen) return
    const closeFromOutside = (event: PointerEvent) => {
      if (rootRef.current?.contains(event.target as Node)) return
      setErrorDetailsOpen(false)
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setErrorDetailsOpen(false)
    }
    document.addEventListener("pointerdown", closeFromOutside, true)
    document.addEventListener("keydown", closeOnEscape)
    return () => {
      document.removeEventListener("pointerdown", closeFromOutside, true)
      document.removeEventListener("keydown", closeOnEscape)
    }
  }, [errorDetailsOpen])

  if (!mediaNode || !activeState) return null

  const width = freeNodeWidth(node)
  const cardHeight = freeNodeHeight(node, height)
  const isVideo = node.kind === "gen_video"
  const count = Math.max(1, node.variantCount || 1)
  const runningLabel = isVideo ? "正在生成视频" : "正在生成图片"
  const runningAria = `${isVideo ? "视频" : "图片"}正在生成，共 ${count} 个候选`

  if (node.status === "failed") {
    const detail = String(node.message || "生成服务未返回结果")
      .replace(/\s+/g, " ")
      .trim()
    const summary = failureSummary(detail)
    return (
      <div
        ref={rootRef}
        role="alert"
        aria-label={`生成失败：${detail}`}
        className="group/error absolute z-20"
        style={{
          left: node.x,
          top: node.y,
          width,
          height: cardHeight,
        }}
      >
        <div
          title={detail}
          aria-label="打开失败节点配置"
          className={cn(
            "group relative size-full overflow-hidden rounded-xl border border-destructive/35",
            "bg-[var(--node-surface)] text-left",
            "transition duration-200 hover:border-destructive/50",
            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-destructive/40",
          )}
          onClick={(event) => {
            event.stopPropagation()
            onOpenConfig()
          }}
          onPointerDown={(event) => {
            if ((event.target as HTMLElement).closest("button")) {
              event.stopPropagation()
              return
            }
            event.stopPropagation()
            onDragStart?.(event)
          }}
        >
          <span className="node-empty-surface absolute inset-0 opacity-80" />
          <span className="absolute inset-x-3 top-3 z-[1] flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[10px] font-medium text-destructive">
              <span className="size-1.5 rounded-full bg-destructive" />
              生成失败
            </span>
            <button
              type="button"
              data-no-drag
              title="删除节点"
              aria-label="删除节点"
              className="flex size-6 items-center justify-center rounded-md text-muted-foreground transition hover:bg-destructive/10 hover:text-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-destructive/40"
              onClick={(event) => {
                event.stopPropagation()
                onDelete()
              }}
              onPointerDown={(event) => event.stopPropagation()}
            >
              <Trash2 className="size-3.5" />
            </button>
          </span>
          <button
            type="button"
            aria-label={errorDetailsOpen ? "关闭错误详情" : "打开错误详情"}
            aria-expanded={errorDetailsOpen}
            aria-controls="node-generation-error-details"
            className="absolute left-1/2 top-1/2 z-[2] flex size-10 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-border bg-[var(--scrim)] text-destructive backdrop-blur-sm transition duration-200 hover:border-destructive/35 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-destructive/40"
            onClick={(event) => {
              event.stopPropagation()
              setErrorDetailsOpen((open) => !open)
            }}
            onPointerDown={(event) => event.stopPropagation()}
          >
            <CircleAlert className="size-5" strokeWidth={1.6} />
          </button>
          <span className="absolute inset-x-3 bottom-3 z-[1]">
            <span className="block truncate text-[11px] font-medium text-foreground/90">
              {summary}
            </span>
            <span className="mt-1 block text-[10px] text-[color:var(--node-muted-foreground)]">
              点击感叹号查看错误详情
            </span>
          </span>
        </div>
        {errorDetailsOpen && (
          <div
            id="node-generation-error-details"
            role="dialog"
            aria-label="错误详情"
            className="absolute bottom-[calc(50%+2rem)] left-1/2 z-30 w-64 -translate-x-1/2 rounded-lg border border-border/80 bg-popover px-3 py-2 text-left text-[10px] leading-snug text-popover-foreground shadow-lg"
          >
            <span className="mb-1 block text-[10px] font-medium text-destructive">
              错误详情
            </span>
            <span className="block max-h-20 overflow-hidden break-words">
              {detail}
            </span>
          </div>
        )}
      </div>
    )
  }

  return (
    <div
      ref={rootRef}
      role="status"
      aria-live="polite"
      aria-label={runningAria}
      className={cn(
        "pointer-events-none absolute z-20 overflow-hidden rounded-xl border border-amber-400/25",
        "media-void",
      )}
      style={{
        left: node.x,
        top: node.y,
        width,
        height: cardHeight,
      }}
    >
      {/* Same studio exposure system as MediaLoadOverlay */}
      <div
        className="media-load-overlay absolute inset-0"
        data-visible={visible ? "true" : "false"}
        aria-hidden
      >
        <span className="media-load-grid" />
        <span className="media-load-sheen" />
      </div>

      {/* Soft plate + caption — no competing “加载中” badge chrome */}
      <div className="chrome-fade-bottom absolute inset-x-0 bottom-0 z-[1] px-3 pb-3 pt-10">
        <div className="flex items-end justify-between gap-2">
          <div>
            <p className="chrome-on-media text-[11px] font-medium tracking-tight">
              {runningLabel}
            </p>
            <p className="chrome-on-media-muted mt-0.5 text-[10px]">
              生成中，完成后会出现在此
            </p>
          </div>
          {count > 1 && (
            <span className="mb-0.5 shrink-0 rounded-md border border-primary/25 bg-[var(--scrim)] px-1.5 py-0.5 text-[9px] tabular-nums text-primary backdrop-blur-sm">
              {count} 候选
            </span>
          )}
        </div>
      </div>
    </div>
  )
}
