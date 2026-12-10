import { useEffect, useState } from "react"
import { ChevronDown, ChevronRight, Code2, Search, Wrench } from "lucide-react"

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
  const tone =
    status === "failed"
      ? "text-destructive"
      : status === "success"
        ? "text-[color:var(--success)]"
        : active
          ? "text-primary"
          : "text-muted-foreground/70"

  return (
    <div className="max-w-full text-[11px]">
      <button
        type="button"
        className="group/row -mx-0.5 flex h-7 w-[calc(100%+4px)] min-w-0 items-center gap-2 rounded-[7px] px-0.5 text-left transition-colors hover:bg-accent/60"
        aria-expanded={expanded}
        aria-label={`${label}${details ? "，展开详情" : ""}`}
        onClick={() => details && setExpanded((value) => !value)}
      >
        <span className={cn("flex size-4 shrink-0 items-center justify-center", tone)}>
          <Icon className="size-3.5" aria-hidden />
        </span>
        <span className={cn("shrink-0 font-medium", tone)}>{label}</span>
        <span className="min-w-0 flex-1 truncate text-muted-foreground/80">{text}</span>
        {details ? <ChevronDown className={cn("size-3.5 shrink-0 text-muted-foreground/60 transition-transform duration-150", expanded && "rotate-180")} aria-hidden /> : null}
      </button>
      {details && expanded ? (
        <div className="ml-2 border-l border-border/60 pl-3">
          <pre className="mb-1 mt-0.5 max-h-36 overflow-auto whitespace-pre-wrap py-0.5 font-mono text-[10px] leading-[1.6] text-muted-foreground">{details}</pre>
        </div>
      ) : null}
    </div>
  )
}

export function AgentToolChip({
  label,
  text,
  status,
  details,
}: {
  label: string
  text: string
  status: "running" | "success" | "failed" | "skipped" | "planned"
  details?: string
}) {
  const [expanded, setExpanded] = useState(false)
  const interactive = Boolean(details)
  const statusTone =
    status === "failed"
      ? "text-destructive"
      : status === "success"
        ? "text-[color:var(--success)]"
        : status === "running"
          ? "text-primary"
          : "text-muted-foreground/70"

  return (
    <div className="max-w-full">
      <button
        type="button"
        className="group/row -mx-0.5 flex h-7 w-[calc(100%+4px)] min-w-0 items-center gap-2 rounded-[7px] px-0.5 text-left text-[12px] transition-colors hover:bg-accent/60"
        aria-expanded={expanded}
        aria-label={`${label}${interactive ? "，展开详情" : ""}`}
        onClick={() => interactive && setExpanded((value) => !value)}
      >
        <span className={cn("flex size-4 shrink-0 items-center justify-center", statusTone)}>
          {expanded ? (
            <ChevronDown className="size-3.5" aria-hidden />
          ) : (
            <ChevronRight className="size-3.5" aria-hidden />
          )}
        </span>
        <span className={cn("shrink-0 font-medium", statusTone)}>{label}</span>
        <span
          className={cn(
            "inline-flex h-[22px] min-w-0 flex-1 cursor-pointer items-center truncate rounded-[6px] bg-muted/45 px-1.5 text-[11px] text-muted-foreground transition-colors hover:bg-accent",
            status === "failed" && "text-destructive",
          )}
        >
          {text}
        </span>
      </button>
      {interactive && expanded ? (
        <div className="grid grid-cols-[1fr] transition-[grid-template-rows,opacity] duration-300">
          <div className="min-h-0 overflow-hidden">
            <pre className="mb-1 ml-2 mt-0.5 max-h-44 overflow-auto border-l border-border py-0.5 pl-3.5 font-mono text-[10px] leading-[1.6] text-muted-foreground">
            {details}
            </pre>
          </div>
        </div>
      ) : null}
    </div>
  )
}

export type AgentToolChipData = {
  label: string
  text: string
  status: "running" | "success" | "failed" | "skipped" | "planned"
  details?: string
}

export function AgentToolGroup({ calls }: { calls: AgentToolChipData[] }) {
  const [expanded, setExpanded] = useState(true)

  return (
    <div className="max-w-full">
      <button
        type="button"
        className="-mx-1 flex h-7 w-[calc(100%+8px)] items-center gap-1.5 rounded-[7px] px-1 text-left text-[11px] text-muted-foreground transition-colors hover:bg-accent/60"
        aria-expanded={expanded}
        aria-label={`${calls.length} 次连续工具调用${expanded ? "，收起" : "，展开"}`}
        onClick={() => setExpanded((value) => !value)}
      >
        {expanded ? (
          <ChevronDown className="size-3.5" aria-hidden />
        ) : (
          <ChevronRight className="size-3.5" aria-hidden />
        )}
        <span className="tabular-nums">{calls.length} 次工具调用</span>
      </button>
      {expanded ? (
        <div className="ml-1 border-l border-border/60 pl-2">
          {calls.map((call, index) => (
            <AgentToolChip key={`${call.label}-${index}`} {...call} />
          ))}
        </div>
      ) : null}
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
