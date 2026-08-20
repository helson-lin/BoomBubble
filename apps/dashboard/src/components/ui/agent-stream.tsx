import { useEffect, useState } from "react"
import { ChevronDown, Code2, Search, Wrench } from "lucide-react"

import { MarkdownText } from "@/components/ui/markdown"
import { cn } from "@/lib/utils"

const chevron = Array.from({ length: 9 }, (_, index) => {
  const row = Math.floor(index / 3)
  const column = index % 3
  return (column + Math.abs(row - 1)) * 90
})

const orbitOrder = [0, 1, 2, 5, 8, 7, 6, 3]
const orbit = Array.from({ length: 9 }, (_, index) => {
  const position = orbitOrder.indexOf(index)
  return position === -1 ? null : position * 110
})

const PATTERNS = {
  Drive: { delays: chevron, duration: 650, round: false },
  Dots: { delays: chevron, duration: 650, round: true },
  Orbit: { delays: orbit, duration: 950, round: false },
} as const

function LoaderGrid({
  delays,
  duration,
  round,
}: {
  delays: (number | null)[]
  duration: number
  round: boolean
}) {
  return (
    <span aria-hidden className="grid shrink-0 grid-cols-[repeat(3,4px)] gap-[1.5px]">
      {delays.map((delay, index) => (
        <span
          key={index}
          className={cn(
            "agent-thinking-grid-cell size-[4px] bg-primary",
            round ? "rounded-full" : "rounded-[1px]",
          )}
          style={{
            opacity: delay === null ? 0.07 : 0.15,
            animation: delay === null ? "none" : `agent-pixel-on ${duration}ms ease-in-out ${delay}ms infinite`,
          }}
        />
      ))}
    </span>
  )
}

function useElapsed() {
  const [ticks, setTicks] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => setTicks((value) => value + 1), 100)
    return () => window.clearInterval(timer)
  }, [])
  const total = ticks / 10
  if (total < 60) return `${total.toFixed(1)}s`
  return `${Math.floor(total / 60)}m ${(total % 60).toFixed(1)}s`
}

/**
 * A quiet, streaming-only cursor. The server already controls the text
 * cadence, so this intentionally does not re-play the whole message on every
 * SSE delta.
 */
export function StreamingAgentMessage({
  text,
  streaming = false,
  className,
}: {
  text: string
  streaming?: boolean
  className?: string
}) {
  return (
    <div
      className={cn(
        "relative rounded-[14px] border border-border/70 bg-muted/55 px-3 py-2.5 text-foreground/90 shadow-sm shadow-black/[0.03]",
        streaming && "border-primary/20 bg-primary/[0.045]",
        className,
      )}
      data-streaming={streaming ? "true" : "false"}
    >
      <MarkdownText text={text || " "} className="leading-relaxed" />
      {streaming ? (
        <span
          className="ml-0.5 inline-block h-[1.05em] w-[2px] translate-y-[0.18em] rounded-full bg-primary align-baseline motion-safe:animate-pulse"
          aria-label="正在输出"
        />
      ) : null}
    </div>
  )
}

export function AgentThinkingTrace({
  label,
  text,
  details,
  status = "running",
}: {
  label: string
  text: string
  details?: string
  status?: "running" | "success" | "failed" | "skipped" | "planned"
}) {
  const [expanded, setExpanded] = useState(false)
  const Icon = /搜索|search/i.test(label)
    ? Search
    : /代码|code|编写|修改/i.test(label)
      ? Code2
      : Wrench
  const active = status === "running" || status === "planned"
  const tone = status === "failed" ? "text-destructive" : active ? "text-primary" : "text-muted-foreground"

  return (
    <div className="overflow-hidden rounded-[10px] border border-border/60 bg-muted/30 text-[11px]">
      <button
        type="button"
        className="flex h-9 w-full items-center gap-2 px-2.5 text-left transition-colors hover:bg-accent/60"
        aria-expanded={expanded}
        onClick={() => details && setExpanded((value) => !value)}
      >
        <Icon className={cn("size-3.5 shrink-0", tone)} aria-hidden />
        <span className="min-w-0 flex-1 truncate font-medium text-foreground/85">{label}</span>
        <span className="min-w-0 max-w-[55%] truncate text-muted-foreground/80">{text}</span>
        {details ? <ChevronDown className={cn("size-3.5 shrink-0 text-muted-foreground/60 transition-transform", expanded && "rotate-180")} aria-hidden /> : null}
      </button>
      {details && expanded ? (
        <div className="border-t border-border/60 bg-background/35 px-2.5 py-2">
          <pre className="max-h-36 overflow-auto whitespace-pre-wrap font-mono text-[9px] leading-relaxed text-muted-foreground/80">{details}</pre>
        </div>
      ) : null}
    </div>
  )
}

export function AgentToolChip({
  label,
  text,
  status,
}: {
  label: string
  text: string
  status: "running" | "success" | "failed" | "skipped" | "planned"
}) {
  return (
    <div className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-border/60 bg-muted/35 px-2.5 py-1 text-[10px] text-muted-foreground">
      <span className={cn("size-1.5 shrink-0 rounded-full", status === "running" ? "bg-primary motion-safe:animate-pulse" : status === "failed" ? "bg-destructive" : status === "success" ? "bg-[color:var(--success)]" : "bg-muted-foreground/50")} />
      <span className="shrink-0 font-medium text-foreground/80">{label}</span>
      <span className="truncate">{text}</span>
    </div>
  )
}

export function AgentThinking({
  label,
  detail,
  variant = "Drive",
}: {
  label: string
  detail?: string
  variant?: keyof typeof PATTERNS
}) {
  const elapsed = useElapsed()
  const pattern = PATTERNS[variant] ?? PATTERNS.Drive

  return (
    <div
      className="agent-execution-status agent-execution-status-running flex w-full max-w-full items-center gap-2.5 rounded-[10px] px-2.5 py-2"
      role="status"
      aria-live="polite"
      data-testid="agent-thinking"
    >
      <LoaderGrid {...pattern} />
      <span className="agent-thinking-shimmer min-w-0 truncate text-[13px] font-medium" title={detail || label}>
        {label}
      </span>
      <span className="shrink-0 font-mono text-[12px] tabular-nums text-muted-foreground/70">
        {elapsed}
      </span>
    </div>
  )
}
