import { useEffect, useRef, useState } from "react"
import { Film, ImageOff } from "lucide-react"

import { FREE_NODE_H, FREE_NODE_W, type FreeNode } from "@/lib/freeCanvas"

const DOT_COLUMNS = 12
const DOT_COUNT = DOT_COLUMNS * 14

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
      ([entry]) => setVisible(entry.isIntersecting && document.visibilityState === "visible"),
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
          className="group relative flex size-full flex-col items-center justify-center overflow-hidden rounded-md border border-destructive/25 bg-[oklch(0.105_0.012_280/0.98)] text-center shadow-[0_10px_28px_oklch(0_0_0/0.28)] transition duration-200 hover:border-destructive/45 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-destructive/45"
          style={{
            backgroundImage:
              "radial-gradient(circle, oklch(0.62 0.18 25 / 0.18) 1px, transparent 1.4px)",
            backgroundSize: "15px 15px",
          }}
          onClick={(event) => {
            event.stopPropagation()
            onOpenConfig()
          }}
          onPointerDown={(event) => event.stopPropagation()}
        >
          <span className="absolute inset-0 bg-[radial-gradient(circle_at_50%_45%,oklch(0.62_0.18_25/0.12),transparent_44%)] opacity-70 transition group-hover:opacity-100" />
          <span className="relative flex size-10 items-center justify-center rounded-lg border border-destructive/25 bg-destructive/10 text-destructive shadow-[0_8px_20px_oklch(0_0_0/0.24)] transition duration-200 group-hover:scale-[1.04] group-hover:bg-destructive/15">
            {isVideo ? (
              <Film className="size-[18px]" strokeWidth={1.7} />
            ) : (
              <ImageOff className="size-[18px]" strokeWidth={1.7} />
            )}
          </span>
          <span className="relative mt-2 text-[11px] font-medium text-[oklch(0.84_0.09_25)]">
            生成未完成
          </span>
          <span className="relative mt-0.5 text-[9px] text-[oklch(0.7_0.035_25)]">
            点击检查配置并重试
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
      className="pointer-events-none absolute z-20 overflow-hidden rounded-md border border-primary/15 bg-[oklch(0.105_0.012_280/0.98)] shadow-[0_10px_28px_oklch(0_0_0/0.24)]"
      style={{
        left: node.x + 8,
        top: node.y + 37,
        width: FREE_NODE_W - 16,
        height: panelHeight,
      }}
    >
      <style>{`
        @keyframes canvas-generation-dot-wave {
          0%, 28%, 100% { opacity: 0.12; transform: scale(0.72); }
          48% { opacity: 0.96; transform: scale(1); }
          64% { opacity: 0.34; transform: scale(0.84); }
        }
        @media (prefers-reduced-motion: reduce) {
          .canvas-generation-dot { animation: none !important; opacity: 0.38 !important; transform: none !important; }
        }
      `}</style>
      <div
        className="absolute inset-3 grid place-items-center"
        style={{
          gridTemplateColumns: `repeat(${DOT_COLUMNS}, minmax(0, 1fr))`,
          gridTemplateRows: "repeat(14, minmax(0, 1fr))",
        }}
        aria-hidden
      >
        {Array.from({ length: DOT_COUNT }, (_, index) => {
          const row = Math.floor(index / DOT_COLUMNS)
          const column = index % DOT_COLUMNS
          return (
            <span
              key={index}
              className="canvas-generation-dot size-[3px] rounded-full bg-primary shadow-[0_0_5px_oklch(0.86_0.04_95/0.18)]"
              style={{
                animation: visible
                  ? "canvas-generation-dot-wave 1.85s cubic-bezier(0.4, 0, 0.2, 1) infinite"
                  : "none",
                animationDelay: `${(row + column) * 54 - 900}ms`,
                opacity: visible ? undefined : 0.2,
              }}
            />
          )
        })}
      </div>
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_48%,oklch(0.105_0.012_280/0.08)_0%,oklch(0.105_0.012_280/0.5)_42%,oklch(0.105_0.012_280/0.82)_78%)]" />
      <div className="absolute inset-x-0 bottom-3 flex justify-center">
        <span className="flex items-center gap-1.5 rounded-md border border-white/10 bg-black/55 px-2 py-1 text-[9px] text-primary shadow-[0_8px_20px_oklch(0_0_0/0.28)] backdrop-blur-md">
          <span className="size-1.5 rounded-full bg-primary shadow-[0_0_6px_oklch(0.86_0.04_95/0.5)]" />
          {isVideo ? "视频生成中" : "图片生成中"}
          {count > 1 && <span className="text-primary/65">· {count} 个候选</span>}
        </span>
      </div>
    </div>
  )
}
