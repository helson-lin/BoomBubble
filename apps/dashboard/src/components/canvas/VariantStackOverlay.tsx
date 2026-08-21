import { useEffect, useId, useMemo, useRef, useState } from "react"
import { Download, Layers3, Loader2, Minimize2 } from "lucide-react"

import {
  freeNodeHeight,
  freeNodeWidth,
  type FreeNode,
  type FreeNodeVariant,
} from "@/lib/freeCanvas"
import { browserMediaUrl } from "@/lib/api"
import {
  downloadMediaFile,
  mediaDownloadFilename,
  safeDownloadBasename,
} from "@/components/ui/media-player"
import { cn } from "@/lib/utils"

function variantUrl(variant: FreeNodeVariant): string | null {
  const raw = variant.previewUrl || variant.remoteUrl || variant.outputUri
  return browserMediaUrl(raw)
}

function downloadName(
  node: FreeNode,
  index: number,
  kind: string | null | undefined,
) {
  const mediaKind = kind === "video" ? "video" : "image"
  return mediaDownloadFilename(mediaKind, {
    title: `${safeDownloadBasename(node.title || "result")}-${index + 1}`,
  })
}

function VariantDownloadButton({
  url,
  filename,
  label,
}: {
  url: string
  filename: string
  label: string
}) {
  const [busy, setBusy] = useState(false)
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      disabled={busy}
      className="flex h-7 items-center gap-1 rounded-md border border-white/20 bg-[oklch(0.18_0.014_280/0.94)] px-2 text-[9px] font-medium text-white transition duration-200 hover:border-white/35 hover:bg-[oklch(0.22_0.014_280/0.96)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/55 disabled:opacity-60"
      onClick={() => {
        if (busy) return
        setBusy(true)
        void downloadMediaFile(url, filename).finally(() => setBusy(false))
      }}
    >
      {busy ? (
        <Loader2 className="size-3 animate-spin" strokeWidth={1.8} />
      ) : (
        <Download className="size-3" strokeWidth={1.8} />
      )}
      下载
    </button>
  )
}

/**
 * Multi-output results stay compact by default. Expanding keeps the selected
 * result in the node and lays the remaining candidates beside it on canvas.
 */
export function VariantStackOverlay({
  node,
  height,
  open,
  onOpenChange,
  onSelectVariant,
}: {
  node: FreeNode
  height?: number
  open: boolean
  onOpenChange: (open: boolean) => void
  onSelectVariant: (variantId: string) => void
}) {
  const rootRef = useRef<HTMLDivElement>(null)
  const panelId = useId()
  const [failedVariantKeys, setFailedVariantKeys] = useState<Set<string>>(
    () => new Set(),
  )
  const variants = useMemo(
    () =>
      (node.variants || [])
        .map((variant) => ({ variant, url: variantUrl(variant) }))
        .filter(
          (item): item is { variant: FreeNodeVariant; url: string } =>
            Boolean(item.url),
        ),
    [node.variants],
  )
  const visibleVariants = variants.filter(
    ({ variant, url }) => !failedVariantKeys.has(`${variant.id}:${url}`),
  )

  const markVariantFailed = (variantId: string, url: string) => {
    const key = `${variantId}:${url}`
    setFailedVariantKeys((current) => {
      if (current.has(key)) return current
      const next = new Set(current)
      next.add(key)
      return next
    })
  }

  useEffect(() => {
    if (!open) return

    const closeFromOutside = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) onOpenChange(false)
    }
    const closeFromKeyboard = (event: KeyboardEvent) => {
      if (event.key === "Escape") onOpenChange(false)
    }

    document.addEventListener("pointerdown", closeFromOutside, true)
    document.addEventListener("keydown", closeFromKeyboard)
    return () => {
      document.removeEventListener("pointerdown", closeFromOutside, true)
      document.removeEventListener("keydown", closeFromKeyboard)
    }
  }, [open, onOpenChange])

  if (
    (node.kind !== "gen_image" && node.kind !== "gen_video") ||
    node.status === "running" ||
    node.status === "failed" ||
    visibleVariants.length < 2
  ) {
    return null
  }

  const selectedId =
    node.selectedVariantId &&
    visibleVariants.some(({ variant }) => variant.id === node.selectedVariantId)
      ? node.selectedVariantId
      : visibleVariants[0].variant.id
  const selectedVariant = visibleVariants.find(
    ({ variant }) => variant.id === selectedId,
  )!
  const otherVariants = visibleVariants.filter(
    ({ variant }) => variant.id !== selectedId,
  )
  const cardWidth = freeNodeWidth(node)
  const mediaHeight = Math.max(120, freeNodeHeight(node, height) - 8)
  const resultUnit = node.kind === "gen_video" ? "个" : "张"

  return (
    <div
      ref={rootRef}
      className="absolute z-40"
      style={{
        left: node.x,
        top: node.y + 4,
        width: cardWidth,
      }}
      onClick={(event) => event.stopPropagation()}
      onPointerDown={(event) => event.stopPropagation()}
    >
      <style>{`
        @keyframes variant-spread-in {
          from { opacity: 0.55; transform: translateX(-8px) scale(0.985); }
          to { opacity: 1; transform: translateX(0) scale(1); }
        }
        .variant-spread-item {
          animation: variant-spread-in 180ms cubic-bezier(0.16, 1, 0.3, 1) both;
        }
        @media (prefers-reduced-motion: reduce) {
          .variant-spread-item { animation: none; }
        }
      `}</style>

      <div className="relative z-10 ml-auto flex w-fit items-center gap-1">
        {open && selectedVariant.url && (
          <VariantDownloadButton
            url={selectedVariant.url}
            filename={downloadName(
              node,
              variants.indexOf(selectedVariant),
              selectedVariant.variant.previewKind || node.previewKind,
            )}
            label="下载当前主结果"
          />
        )}
        <button
          type="button"
          title={open ? "收起候选结果" : `展开 ${visibleVariants.length} 个候选结果`}
          aria-label={open ? "收起候选结果" : `展开 ${visibleVariants.length} 个候选结果`}
          aria-expanded={open}
          aria-controls={panelId}
          className={cn(
            "flex h-7 items-center justify-center gap-1 rounded-md border px-2 text-[9px] font-medium shadow-[0_2px_6px_oklch(0_0_0/0.32)] backdrop-blur-md transition duration-200",
            open
              ? "border-white/20 bg-[oklch(0.18_0.014_280/0.94)] text-white hover:border-primary/45 hover:text-primary"
              : "border-white/20 bg-[oklch(0.13_0.012_280/0.84)] text-white/85 hover:border-primary/45 hover:bg-[oklch(0.18_0.014_280/0.94)] hover:text-primary",
          )}
          onClick={() => onOpenChange(!open)}
        >
          {open ? (
            <Minimize2 className="size-3" strokeWidth={1.8} />
          ) : (
            <Layers3 className="size-3" strokeWidth={1.8} />
          )}
          {open ? "收起" : `${visibleVariants.length} ${resultUnit}`}
        </button>
      </div>

      {open && (
        <section
          id={panelId}
          aria-label={`${visibleVariants.length} 个候选结果`}
          className="absolute top-[-2px] flex gap-2"
          style={{ left: cardWidth + 8 }}
        >
          {otherVariants.map(({ variant, url }, displayIndex) => {
            const originalIndex = visibleVariants.findIndex(
              ({ variant: item }) => item.id === variant.id,
            )
            const kind = variant.previewKind || node.previewKind
            return (
              <article
                key={variant.id}
                className="variant-spread-item group/item relative shrink-0 overflow-hidden rounded-xl border border-white/14 bg-black/70"
                style={{
                  width: cardWidth,
                  height: mediaHeight,
                  animationDelay: `${Math.min(displayIndex, 4) * 24}ms`,
                }}
              >
                {kind === "video" ? (
                  <video
                    src={url}
                    className="size-full object-contain"
                    muted
                    loop
                    playsInline
                    preload="metadata"
                    onError={() => markVariantFailed(variant.id, url)}
                  />
                ) : (
                  <img
                    src={url}
                    alt={`候选结果 ${originalIndex + 1}`}
                    className="size-full object-contain"
                    draggable={false}
                    onError={() => markVariantFailed(variant.id, url)}
                  />
                )}

                <span className="pointer-events-none absolute left-1.5 top-1.5 rounded-sm bg-black/60 px-1.5 py-1 text-[8px] text-white/75 backdrop-blur-sm">
                  候选 {originalIndex + 1}
                </span>
                <div className="absolute right-1.5 top-1.5 flex items-center gap-1 opacity-0 transition duration-150 group-hover/item:opacity-100 group-focus-within/item:opacity-100">
                  {url && (
                    <VariantDownloadButton
                      url={url}
                      filename={downloadName(node, originalIndex, kind)}
                      label={`下载候选结果 ${originalIndex + 1}`}
                    />
                  )}
                  <button
                    type="button"
                    className="h-7 rounded-md border border-white/15 bg-black/70 px-2 text-[9px] font-medium text-white transition hover:border-primary/45 hover:bg-primary hover:text-primary-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/55"
                    onClick={() => onSelectVariant(variant.id)}
                  >
                    {node.kind === "gen_video" ? "设为主视频" : "设为主图"}
                  </button>
                </div>
              </article>
            )
          })}
        </section>
      )}
    </div>
  )
}
