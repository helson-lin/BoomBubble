import { useEffect, useRef, useState } from "react"
import { ArrowUpRight, CircleAlert } from "lucide-react"

import { FREE_NODE_H, FREE_NODE_W, type FreeNode } from "@/lib/freeCanvas"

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

  const panelHeight = Math.max(112, (height || FREE_NODE_H) - 62)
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
          left: node.x + 8,
          top: node.y + 37,
          width: FREE_NODE_W - 16,
          height: panelHeight,
        }}
      >
        <button
          type="button"
          title={detail}
          aria-label="打开失败节点配置"
          className="group relative size-full overflow-hidden rounded-md border border-white/10 bg-[oklch(0.105_0.012_280/0.98)] text-left transition duration-200 hover:border-white/22 hover:bg-[oklch(0.125_0.014_280/0.98)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-destructive/40"
          onClick={(event) => {
            event.stopPropagation()
            onOpenConfig()
          }}
          onPointerDown={(event) => event.stopPropagation()}
        >
          <span className="absolute inset-x-3 top-3 flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[9px] font-medium text-[oklch(0.8_0.08_25)]">
              <span className="size-1.5 rounded-full bg-destructive" />
              生成失败
            </span>
            <ArrowUpRight className="size-3 text-muted-foreground transition duration-200 group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-foreground" />
          </span>
          <span className="absolute inset-x-3 top-1/2 h-px bg-gradient-to-r from-transparent via-destructive/28 to-transparent" />
          <span className="absolute left-1/2 top-1/2 flex size-9 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-white/10 bg-[oklch(0.14_0.016_280)] text-destructive transition duration-200 group-hover:border-destructive/30 group-hover:text-[oklch(0.72_0.15_25)]">
            <CircleAlert className="size-[18px]" strokeWidth={1.65} />
          </span>
          <span className="absolute inset-x-3 bottom-3">
            <span className="block truncate text-[10px] font-medium text-foreground/90">
              {summary}
            </span>
            <span className="mt-0.5 block text-[8px] text-muted-foreground">
              点击检查渠道与模型配置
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
      className="pointer-events-none absolute z-20 overflow-hidden rounded-md border border-white/10 bg-[oklch(0.105_0.012_280/0.98)]"
      style={{
        left: node.x + 8,
        top: node.y + 37,
        width: FREE_NODE_W - 16,
        height: panelHeight,
      }}
    >
      <style>{`
        @keyframes canvas-generation-exposure {
          0% { -webkit-mask-position: 135% 0; mask-position: 135% 0; opacity: 0.28; }
          18%, 82% { opacity: 1; }
          100% { -webkit-mask-position: -35% 0; mask-position: -35% 0; opacity: 0.28; }
        }
        @media (prefers-reduced-motion: reduce) {
          .canvas-generation-exposure { animation: none !important; -webkit-mask-position: 50% 0 !important; mask-position: 50% 0 !important; opacity: 0.55 !important; }
        }
      `}</style>
      <div
        className="absolute inset-0 opacity-55"
        style={{
          backgroundImage:
            "radial-gradient(circle, oklch(0.74 0.018 280 / 0.24) 1.25px, transparent 1.55px)",
          backgroundPosition: "6px 6px",
          backgroundSize: "12px 12px",
        }}
        aria-hidden
      />
      <div
        className="canvas-generation-exposure absolute inset-0"
        style={{
          animation: visible
            ? "canvas-generation-exposure 2.6s cubic-bezier(0.45, 0, 0.55, 1) infinite"
            : "none",
          backgroundImage:
            "radial-gradient(circle, oklch(0.91 0.045 95 / 0.95) 1.35px, transparent 1.7px)",
          backgroundPosition: "6px 6px",
          backgroundSize: "12px 12px",
          maskImage:
            "linear-gradient(112deg, transparent 34%, black 46%, black 54%, transparent 66%)",
          maskPosition: "135% 0",
          maskRepeat: "no-repeat",
          maskSize: "260% 100%",
          opacity: visible ? undefined : 0.28,
          WebkitMaskImage:
            "linear-gradient(112deg, transparent 34%, black 46%, black 54%, transparent 66%)",
          WebkitMaskPosition: "135% 0",
          WebkitMaskRepeat: "no-repeat",
          WebkitMaskSize: "260% 100%",
        }}
        aria-hidden
      />
      <div className="absolute inset-x-0 bottom-0 h-20 bg-gradient-to-t from-[oklch(0.105_0.012_280)] via-[oklch(0.105_0.012_280/0.82)] to-transparent" />
      <div className="absolute inset-x-3 bottom-3 flex items-end justify-between gap-2">
        <span>
          <span className="block text-[10px] font-medium text-foreground/90">
            {isVideo ? "正在生成视频" : "正在生成图片"}
          </span>
          <span className="mt-0.5 block text-[8px] text-muted-foreground">
            结果完成后将在此处显影
          </span>
        </span>
        {count > 1 && (
          <span className="mb-0.5 shrink-0 text-[8px] tabular-nums text-primary/75">
            {count} 个候选
          </span>
        )}
      </div>
      <div className="absolute left-3 top-3 flex items-center gap-1.5 text-[8px] text-primary/70">
        <span className="size-1.5 rounded-full bg-primary" />
        处理中
      </div>
    </div>
  )
}
