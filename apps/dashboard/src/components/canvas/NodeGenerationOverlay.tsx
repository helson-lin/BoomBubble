import { useEffect, useRef, useState } from "react"
import { ArrowUpRight, CircleAlert } from "lucide-react"

import {
  freeNodeHeight,
  freeNodeWidth,
  type FreeNode,
} from "@/lib/freeCanvas"
import { cn } from "@/lib/utils"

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
}: {
  node: FreeNode
  height?: number
  onOpenConfig: () => void
}) {
  const rootRef = useRef<HTMLDivElement>(null)
  const [visible, setVisible] = useState(true)
  const mediaNode = node.kind === "gen_image" || node.kind === "gen_video"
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

  if (!mediaNode || !activeState) return null
  // While a preview already fills the card, don't cover it with generation UI.
  if (node.status === "running" && node.previewUrl) return null

  const width = freeNodeWidth(node)
  const cardHeight = freeNodeHeight(node, height)
  const isVideo = node.kind === "gen_video"
  const count = Math.max(1, node.variantCount || 1)

  if (node.status === "failed") {
    const detail = String(node.message || "生成服务未返回结果").trim()
    const summary = failureSummary(detail)
    return (
      <div
        ref={rootRef}
        role="alert"
        aria-label={`生成失败：${detail}`}
        className="absolute z-20"
        style={{
          left: node.x,
          top: node.y,
          width,
          height: cardHeight,
        }}
      >
        <button
          type="button"
          title={detail}
          aria-label="打开失败节点配置"
          className={cn(
            "group relative size-full overflow-hidden rounded-xl border border-destructive/35",
            "bg-[oklch(0.1_0.014_280)] text-left shadow-[var(--shadow-node)]",
            "transition duration-200 hover:border-destructive/50",
            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-destructive/40",
          )}
          onClick={(event) => {
            event.stopPropagation()
            onOpenConfig()
          }}
          onPointerDown={(event) => event.stopPropagation()}
        >
          <span className="node-empty-surface absolute inset-0 opacity-80" />
          <span className="absolute inset-x-3 top-3 z-[1] flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[10px] font-medium text-[oklch(0.82_0.09_25)]">
              <span className="size-1.5 rounded-full bg-destructive" />
              生成失败
            </span>
            <ArrowUpRight className="size-3.5 text-muted-foreground transition duration-200 group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-foreground" />
          </span>
          <span className="absolute left-1/2 top-1/2 z-[1] flex size-10 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-white/10 bg-black/40 text-destructive backdrop-blur-sm transition duration-200 group-hover:border-destructive/35">
            <CircleAlert className="size-5" strokeWidth={1.6} />
          </span>
          <span className="absolute inset-x-3 bottom-3 z-[1]">
            <span className="block truncate text-[11px] font-medium text-foreground/90">
              {summary}
            </span>
            <span className="mt-0.5 block text-[10px] text-muted-foreground">
              点击检查渠道与模型
            </span>
          </span>
        </button>
      </div>
    )
  }

  return (
    <div
      ref={rootRef}
      role="status"
      aria-live="polite"
      aria-label={`${isVideo ? "视频" : "图片"}正在生成，共 ${count} 个候选`}
      className={cn(
        "pointer-events-none absolute z-20 overflow-hidden rounded-xl border border-amber-400/25",
        "bg-[oklch(0.09_0.01_280)] shadow-[var(--shadow-node)]",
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
      <div className="absolute inset-x-0 bottom-0 z-[1] bg-gradient-to-t from-black/80 via-black/35 to-transparent px-3 pb-3 pt-10">
        <div className="flex items-end justify-between gap-2">
          <div>
            <p className="text-[11px] font-medium tracking-tight text-white/92">
              {isVideo ? "正在生成视频" : "正在生成图片"}
            </p>
            <p className="mt-0.5 text-[10px] text-white/50">
              暗房显影中，完成后会出现在此
            </p>
          </div>
          {count > 1 && (
            <span className="mb-0.5 shrink-0 rounded-md border border-primary/25 bg-black/40 px-1.5 py-0.5 text-[9px] tabular-nums text-primary/85 backdrop-blur-sm">
              {count} 候选
            </span>
          )}
        </div>
      </div>
    </div>
  )
}
