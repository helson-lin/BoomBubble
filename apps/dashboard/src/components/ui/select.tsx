import { useEffect, useRef, useState } from "react"
import { Check, ChevronDown } from "lucide-react"

import { cn } from "@/lib/utils"

export type SelectOption = {
  value: string
  label?: string
  disabled?: boolean
}

/**
 * Custom glass dropdown — replaces native <select> everywhere so the
 * canvas config panels share one visual language.
 */
export function Select({
  value,
  onChange,
  options,
  placeholder = "选择…",
  className,
  disabled = false,
  title,
  ariaLabel,
  variant = "default",
  /** Prefer `top` when the control sits near the bottom edge (e.g. Composer). */
  menuPlacement = "bottom",
}: {
  value: string | undefined
  onChange: (value: string) => void
  options: SelectOption[]
  placeholder?: string
  className?: string
  disabled?: boolean
  title?: string
  ariaLabel?: string
  variant?: "default" | "toolbar" | "form"
  menuPlacement?: "bottom" | "top"
}) {
  const [open, setOpen] = useState(false)
  const [hoveredOption, setHoveredOption] = useState<{
    value: string
    top: number
    height: number
  } | null>(null)
  const rootRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => {
      const root = rootRef.current
      if (root && !e.composedPath().includes(root)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false)
    }
    // Canvas and card interactions may stop bubbling pointer events. Capture
    // the event so every Select still observes clicks outside its own root.
    document.addEventListener("pointerdown", onDown, true)
    document.addEventListener("keydown", onKey)
    return () => {
      document.removeEventListener("pointerdown", onDown, true)
      document.removeEventListener("keydown", onKey)
    }
  }, [open])

  const selected = options.find((o) => o.value === value)

  return (
    <div ref={rootRef} className={cn("relative", className)}>
      <button
        type="button"
        disabled={disabled}
        title={title}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={ariaLabel}
        onClick={(e) => {
          e.stopPropagation()
          setOpen((v) => !v)
        }}
        className={cn(
          "flex w-full items-center justify-between gap-1 text-foreground shadow-none transition",
          variant === "toolbar"
            ? "h-8 rounded-md border border-transparent bg-transparent px-2 text-[11px] hover:bg-accent hover:text-accent-foreground"
            : variant === "form"
              ? "h-9 rounded-md border border-input bg-card px-3 text-xs"
              : "h-7 rounded-md border border-input bg-card px-2 py-1 text-[10px]",
          "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
          disabled && "cursor-not-allowed opacity-50",
          open && (variant === "toolbar" ? "bg-accent text-accent-foreground" : "border-primary/40"),
        )}
      >
        <span className={cn("truncate", !selected && "text-muted-foreground/70")}>{selected?.label ?? placeholder}</span>
        <ChevronDown className={cn("size-3 shrink-0 text-muted-foreground transition-transform duration-150", open && "rotate-180")} />
      </button>

      {open && (
        <div
          role="listbox"
          onPointerLeave={() => setHoveredOption(null)}
          className={cn(
            "select-menu animate-spawn-pop absolute left-0 right-0 z-50 max-h-44 overflow-y-auto rounded-md border border-border bg-popover py-0.5 text-popover-foreground shadow-lg backdrop-blur-xl",
            menuPlacement === "top"
              ? "bottom-full mb-1"
              : "top-full mt-1",
          )}
        >
          <div className="select-menu-content relative">
            {hoveredOption && (
              <span
                aria-hidden="true"
                className="select-hover-indicator"
                style={{
                  height: hoveredOption.height,
                  transform: `translateY(${hoveredOption.top}px)`,
                }}
              />
            )}
            {options.map((o) => (
              <button
                key={o.value}
                type="button"
                role="option"
                aria-selected={o.value === value}
                disabled={o.disabled}
                onClick={(e) => {
                  e.stopPropagation()
                  if (o.disabled) return
                  onChange(o.value)
                  setOpen(false)
                }}
                onPointerEnter={(e) => {
                  if (o.disabled) return
                  setHoveredOption({
                    value: o.value,
                    top: e.currentTarget.offsetTop,
                    height: e.currentTarget.offsetHeight,
                  })
                }}
                className={cn(
                  "select-option relative z-10 flex w-full items-center justify-between gap-2 px-2 py-1.5 text-left text-[10px] transition",
                  o.disabled
                    ? "cursor-not-allowed text-muted-foreground/40"
                    : o.value === hoveredOption?.value
                      ? "text-accent-foreground"
                      : o.value === value
                        ? "bg-primary/15 text-foreground"
                        : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
                )}
              >
                <span className="truncate">{o.label ?? o.value}</span>
                {o.value === value && <Check className="size-3 shrink-0 text-primary" />}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
