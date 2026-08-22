import { useEffect, useRef, useState } from "react"
import { Pencil } from "lucide-react"

import { cn } from "@/lib/utils"

/**
 * Inline-renamable node title: pencil appears on hover, click swaps to an
 * input (Enter / blur commits, Escape cancels). Used by every canvas card so
 * all nodes — free or agent-planned — share the same rename affordance.
 */
export function InlineTitle({
  value,
  onRename,
  className,
  inputClassName,
  renameLabel = "重命名节点",
}: {
  value: string
  onRename: (next: string) => void
  className?: string
  inputClassName?: string
  renameLabel?: string
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(value)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (editing) inputRef.current?.select()
  }, [editing])

  const commit = () => {
    setEditing(false)
    const next = draft.trim()
    if (next && next !== value) onRename(next)
    else setDraft(value)
  }

  if (!editing) {
    return (
      <span
        className={cn(
          "group/title inline-flex min-w-0 items-center gap-1",
          className,
        )}
      >
        <span className="min-w-0 truncate">{value}</span>
        <button
          type="button"
          title={renameLabel}
          aria-label={renameLabel}
          onClick={(e) => {
            e.stopPropagation()
            setDraft(value)
            setEditing(true)
          }}
          className="shrink-0 rounded-sm p-0.5 text-muted-foreground/60 opacity-0 transition hover:bg-accent hover:text-accent-foreground focus:opacity-100 group-hover/title:opacity-100"
        >
          <Pencil className="size-2.5" />
        </button>
      </span>
    )
  }

  return (
    <input
      ref={inputRef}
      value={draft}
      autoFocus
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") commit()
        if (e.key === "Escape") {
          setDraft(value)
          setEditing(false)
        }
      }}
      onClick={(e) => e.stopPropagation()}
      onPointerDown={(e) => e.stopPropagation()}
      aria-label={renameLabel}
      className={cn(
        "min-w-0 flex-1 rounded-md border border-border/80 bg-[var(--node-surface)] px-1 py-0.5 text-[11px] font-medium text-foreground outline-none focus-visible:border-foreground/35 focus-visible:ring-2 focus-visible:ring-foreground/20 focus-visible:ring-offset-1 focus-visible:ring-offset-[var(--node-surface)]",
        inputClassName,
      )}
    />
  )
}
