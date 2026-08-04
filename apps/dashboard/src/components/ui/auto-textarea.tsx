import * as React from "react"

import { cn } from "@/lib/utils"

export type AutoTextareaProps = Omit<
  React.ComponentProps<"textarea">,
  "rows"
> & {
  /** Minimum visible lines (default 1) */
  minRows?: number
  /** Cap growth; extra content scrolls (default 8) */
  maxRows?: number
}

/**
 * Textarea that grows with content up to maxRows.
 * Line height is measured from computed styles so it stays in sync with type scale.
 */
const AutoTextarea = React.forwardRef<HTMLTextAreaElement, AutoTextareaProps>(
  function AutoTextarea(
    {
      className,
      value,
      minRows = 1,
      maxRows = 8,
      onChange,
      style,
      ...props
    },
    forwardedRef,
  ) {
    const innerRef = React.useRef<HTMLTextAreaElement | null>(null)

    const setRefs = React.useCallback(
      (node: HTMLTextAreaElement | null) => {
        innerRef.current = node
        if (typeof forwardedRef === "function") forwardedRef(node)
        else if (forwardedRef) forwardedRef.current = node
      },
      [forwardedRef],
    )

    const resize = React.useCallback(() => {
      const el = innerRef.current
      if (!el) return
      const cs = window.getComputedStyle(el)
      const lineHeight = parseFloat(cs.lineHeight) || 18
      const padY =
        (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0)
      const borderY =
        (parseFloat(cs.borderTopWidth) || 0) +
        (parseFloat(cs.borderBottomWidth) || 0)
      const minH = minRows * lineHeight + padY + borderY
      const maxH = maxRows * lineHeight + padY + borderY

      el.style.height = "0px"
      const next = Math.min(Math.max(el.scrollHeight, minH), maxH)
      el.style.height = `${next}px`
      el.style.overflowY = el.scrollHeight > maxH + 1 ? "auto" : "hidden"
    }, [minRows, maxRows])

    React.useLayoutEffect(() => {
      resize()
    }, [value, resize])

    React.useEffect(() => {
      const onWin = () => resize()
      window.addEventListener("resize", onWin)
      return () => window.removeEventListener("resize", onWin)
    }, [resize])

    return (
      <textarea
        ref={setRefs}
        value={value}
        rows={minRows}
        onChange={(e) => {
          onChange?.(e)
          // Grow on the same frame as keystroke (value may be controlled one tick late)
          requestAnimationFrame(resize)
        }}
        style={style}
        className={cn(
          "flex w-full resize-none rounded-md border border-input bg-transparent px-3 py-2 text-sm shadow-sm",
          "placeholder:text-muted-foreground",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
          "disabled:cursor-not-allowed disabled:opacity-50",
          className,
        )}
        {...props}
      />
    )
  },
)

export { AutoTextarea }
