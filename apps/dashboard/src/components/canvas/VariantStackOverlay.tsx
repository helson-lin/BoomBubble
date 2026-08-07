import { useEffect, useId, useMemo, useRef } from "react"
import { Check, Layers3, X } from "lucide-react"

import { FREE_NODE_W, type FreeNode, type FreeNodeVariant } from "@/lib/freeCanvas"
import { mediaUriUrl } from "@/lib/api"
import { cn } from "@/lib/utils"

function variantUrl(variant: FreeNodeVariant): string | null {
  const raw = variant.previewUrl || variant.remoteUrl || variant.outputUri
  if (!raw) return null
  if (/^(https?:|data:|blob:|\/)/.test(raw)) return raw
  return mediaUriUrl(raw)
}

/**
 * Keeps the node compact while making multi-output image/video runs visible.
 * The tray floats beside the card so opening it never changes canvas layout.
 */
export function VariantStackOverlay({
  node,
  open,
  onOpenChange,
  onSelectVariant,
}: {
  node: FreeNode
  open: boolean
  onOpenChange: (open: boolean) => void
  onSelectVariant: (variantId: string) => void
}) {
  const rootRef = useRef<HTMLDivElement>(null)
  const panelId = useId()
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
    variants.length < 2
  ) {
    return null
  }

  const selectedId =
    node.selectedVariantId &&
    variants.some(({ variant }) => variant.id === node.selectedVariantId)
      ? node.selectedVariantId
      : variants[0].variant.id

  return (
    <div
      ref={rootRef}
      className="absolute z-40"
      style={{ left: node.x + FREE_NODE_W - 38, top: node.y + 34 }}
      onClick={(event) => event.stopPropagation()}
      onPointerDown={(event) => event.stopPropagation()}
    >
      <button
        type="button"
        title={`查看 ${variants.length} 个候选结果`}
        aria-label={`展开 ${variants.length} 个候选结果`}
        aria-expanded={open}
        aria-controls={panelId}
        className={cn(
          "group relative flex size-7 items-center justify-center rounded-md border shadow-lg backdrop-blur-md transition",
          open
            ? "border-primary/55 bg-primary text-primary-foreground"
            : "border-white/20 bg-[oklch(0.13_0.012_280/0.84)] text-white/85 hover:border-primary/45 hover:bg-[oklch(0.18_0.014_280/0.94)] hover:text-primary",
        )}
        onClick={() => onOpenChange(!open)}
      >
        <Layers3 className="size-3.5" strokeWidth={1.8} />
        <span className="absolute -right-1.5 -top-1.5 flex min-w-3.5 items-center justify-center rounded-full border border-black/30 bg-primary px-1 text-[8px] font-semibold leading-3.5 text-primary-foreground shadow-sm">
          {variants.length}
        </span>
      </button>

      {open && (
        <section
          id={panelId}
          aria-label="候选结果"
          className="glass-deep absolute left-9 top-0 w-[216px] overflow-hidden rounded-xl border border-white/14 bg-[oklch(0.13_0.012_280/0.96)] shadow-2xl backdrop-blur-xl"
        >
          <header className="flex h-9 items-center border-b border-white/8 px-2.5">
            <div className="min-w-0 flex-1">
              <p className="text-[10px] font-medium text-foreground">候选结果</p>
              <p className="text-[8px] text-muted-foreground">
                点击切换主预览
              </p>
            </div>
            <span className="mr-1 text-[9px] tabular-nums text-muted-foreground">
              {variants.length} 个
            </span>
            <button
              type="button"
              aria-label="收起候选结果"
              className="flex size-5 items-center justify-center rounded-md text-muted-foreground transition hover:bg-white/10 hover:text-foreground"
              onClick={() => onOpenChange(false)}
            >
              <X className="size-3" />
            </button>
          </header>

          <div className="grid max-h-[250px] grid-cols-2 gap-1.5 overflow-y-auto p-2 [scrollbar-gutter:stable]">
            {variants.map(({ variant, url }, index) => {
              const selected = variant.id === selectedId
              const kind = variant.previewKind || node.previewKind
              return (
                <button
                  key={variant.id}
                  type="button"
                  aria-label={`选择候选结果 ${index + 1}`}
                  aria-pressed={selected}
                  className={cn(
                    "group/item relative aspect-[4/3] min-w-0 overflow-hidden rounded-md border bg-black/45 text-left transition",
                    selected
                      ? "border-primary/65 ring-1 ring-primary/35"
                      : "border-white/10 hover:border-white/30",
                  )}
                  onClick={() => onSelectVariant(variant.id)}
                >
                  {kind === "video" ? (
                    <video
                      src={url}
                      className="size-full object-cover transition duration-200 group-hover/item:scale-[1.03]"
                      muted
                      playsInline
                      preload="metadata"
                    />
                  ) : (
                    <img
                      src={url}
                      alt={`候选结果 ${index + 1}`}
                      className="size-full object-cover transition duration-200 group-hover/item:scale-[1.03]"
                      draggable={false}
                    />
                  )}
                  <span className="pointer-events-none absolute inset-x-0 bottom-0 flex h-5 items-center justify-between bg-gradient-to-t from-black/85 to-transparent px-1.5 pt-1 text-[8px] text-white/80">
                    候选 {index + 1}
                    {selected && (
                      <span className="flex items-center gap-0.5 font-medium text-primary">
                        <Check className="size-2.5" strokeWidth={2.3} />
                        主预览
                      </span>
                    )}
                  </span>
                </button>
              )
            })}
          </div>
        </section>
      )}
    </div>
  )
}
