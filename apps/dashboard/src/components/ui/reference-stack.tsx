import { useState } from "react";
import { ImageOff, Loader2, Trash2 } from "lucide-react";

import { cn } from "@/lib/utils";

export type ReferenceStackItem = {
  id: string;
  url: string;
  label: string;
  /** Original storage URI, kept for callers that need to persist/remove it. */
  source?: string;
  pending?: boolean;
  removable?: boolean;
};

/** Horizontal reference cards with an anchored hover preview. */
export function ReferenceStack({
  references,
  onPreview,
  onRemove,
  className,
  size = "md",
}: {
  references: ReferenceStackItem[];
  onPreview?: (reference: ReferenceStackItem) => void;
  onRemove?: (reference: ReferenceStackItem) => void;
  className?: string;
  size?: "sm" | "md";
}) {
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const previewSize = size === "sm" ? "h-36 w-56" : "h-44 w-72";
  // Compact thumbnails keep the prompt surface open; hover preview remains large.
  const cardSize = size === "sm" ? "size-9" : "size-12";

  if (!references.length) return null;

  return (
    <div
      className={cn(
        "flex shrink-0 items-center gap-2 overflow-visible",
        className,
      )}
      aria-label={`${references.length} 张参考图`}
    >
      {references.map((reference) => {
        const lifted = hoveredId === reference.id;
        const canPreview = Boolean(
          onPreview && reference.url && !reference.pending,
        );

        return (
          <div
            key={reference.id}
            className={cn(
              "group/reference relative shrink-0 rounded-lg border bg-[oklch(0.16_0.012_280/0.96)]  shadow-lg shadow-black/35 transition-[border-color,box-shadow] duration-180 ease-out",
              cardSize,
              reference.pending
                ? "border-primary/30"
                : "border-white/15 hover:border-primary/55",
              lifted && "z-[120] border-primary/70 shadow-2xl shadow-black/60",
            )}
            title={reference.label}
            onMouseEnter={() => setHoveredId(reference.id)}
            onMouseLeave={() => setHoveredId(null)}
            onFocus={() => setHoveredId(reference.id)}
            onBlur={(event) => {
              if (
                !event.currentTarget.contains(
                  event.relatedTarget as Node | null,
                )
              ) {
                setHoveredId(null);
              }
            }}
          >
            {reference.pending ? (
              <div className="flex size-full items-center justify-center rounded-md bg-primary/[0.06] text-primary/75">
                <Loader2 className="size-3.5 animate-spin" />
              </div>
            ) : reference.url ? (
              <>
                <span
                  aria-hidden
                  className="pointer-events-none absolute left-1.5 top-1.5 z-10 flex min-w-5 items-center justify-center rounded-md bg-black/70 px-1 py-0.5 text-[10px] font-semibold tabular-nums text-white shadow-sm backdrop-blur-sm"
                >
                  {references.indexOf(reference) + 1}
                </span>
                <button
                  type="button"
                  className="block size-full cursor-zoom-in overflow-hidden rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  onClick={(event) => {
                    event.stopPropagation();
                    onPreview?.(reference);
                  }}
                  aria-label={`全屏预览${reference.label}`}
                  disabled={!canPreview}
                >
                  <img
                    src={reference.url}
                    alt={reference.label}
                    loading="lazy"
                    className="size-full object-cover"
                  />
                </button>

                {lifted && (
                  <div
                    className={cn(
                      "pointer-events-none absolute bottom-full left-1/2 z-[130] -translate-x-1/2 pb-2",
                      previewSize,
                    )}
                  >
                    <button
                      type="button"
                      className="pointer-events-auto relative size-full overflow-hidden rounded-lg border border-white/20 bg-[oklch(0.13_0.012_280/0.98)] p-1 shadow-2xl shadow-black/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                      onClick={(event) => {
                        event.stopPropagation();
                        onPreview?.(reference);
                      }}
                      aria-label={`全屏预览${reference.label}`}
                    >
                      <img
                        src={reference.url}
                        alt={reference.label}
                        className="size-full rounded-lg object-contain"
                      />
                      <span className="absolute inset-x-2 bottom-2 truncate rounded-md bg-black/60 px-2 py-1 text-left text-[10px] text-white/85">
                        {reference.label}
                      </span>
                    </button>
                  </div>
                )}
              </>
            ) : (
              <div className="flex size-full items-center justify-center rounded-md bg-black/20 text-muted-foreground/70">
                <ImageOff className="size-3.5" />
              </div>
            )}

            {reference.removable && onRemove && (
              <button
                type="button"
                className={cn(
                  "absolute -right-2 -top-2 z-[140] flex size-5 items-center justify-center rounded-full border border-white/20 bg-black/90 text-white/85 opacity-0 shadow-lg transition-opacity hover:bg-destructive hover:text-white focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
                  lifted && "opacity-100",
                )}
                onClick={(event) => {
                  event.stopPropagation();
                  onRemove(reference);
                  setHoveredId(null);
                }}
                aria-label={`删除${reference.label}`}
                title={`删除${reference.label}`}
              >
                <Trash2 className="size-2.5" />
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}
