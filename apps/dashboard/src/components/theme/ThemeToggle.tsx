import { Monitor, Moon, Sun } from "lucide-react"

import { useTheme } from "@/components/theme/ThemeProvider"
import { cn } from "@/lib/utils"

export function ThemeToggle({
  className,
  compact = false,
  compactLabel,
  compactLabelClassName,
}: {
  className?: string
  /** Icon-only control (sidebar rail). */
  compact?: boolean
  /** Optional label for compact controls that expand with their parent rail. */
  compactLabel?: string
  compactLabelClassName?: string
}) {
  const { preference, resolved, label, cyclePreference } = useTheme()
  const Icon =
    preference === "system" ? Monitor : resolved === "light" ? Sun : Moon

  return (
    <button
      type="button"
      title={`外观：${label}（点击切换）`}
      aria-label={`切换外观，当前${label}`}
      onClick={cyclePreference}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-lg transition",
        "text-muted-foreground hover:bg-black/5 hover:text-foreground dark:hover:bg-white/10",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        compact
          ? compactLabel
            ? "h-10 w-full"
            : "size-9"
          : "h-9 px-2.5 text-[11px] font-medium",
        className,
      )}
    >
      {compact && compactLabel ? (
        <span className="flex size-10 shrink-0 items-center justify-center">
          <Icon className="size-4" strokeWidth={1.75} />
        </span>
      ) : (
        <Icon className={cn(compact ? "size-4" : "size-3.5")} strokeWidth={1.75} />
      )}
      {!compact && <span>{label}</span>}
      {compact && compactLabel && (
        <span aria-hidden className={compactLabelClassName}>
          {compactLabel}
        </span>
      )}
    </button>
  )
}
