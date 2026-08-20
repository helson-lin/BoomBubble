import { BrainCircuit } from "lucide-react"

import { DotMatrixLoader } from "@/components/ui/dot-matrix-loader"
import { MarkdownText } from "@/components/ui/markdown"
import { cn } from "@/lib/utils"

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

export function AgentThinking({
  label,
  detail,
}: {
  label: string
  detail?: string
}) {
  return (
    <div
      className="flex items-center gap-2.5 rounded-[14px] border border-primary/15 bg-primary/[0.045] px-3 py-2.5 text-[11px] text-muted-foreground"
      role="status"
      aria-live="polite"
      data-testid="agent-thinking"
    >
      <span className="relative flex size-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
        <span className="absolute inset-0 rounded-full border border-primary/25 motion-safe:animate-ping motion-reduce:animate-none" />
        <BrainCircuit className="relative size-3.5" aria-hidden />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1.5 font-medium text-foreground/85">
          <span>{label}</span>
          <DotMatrixLoader size={3} gap={2} className="text-primary" />
        </span>
        {detail ? (
          <span className="mt-0.5 block truncate text-[10px] text-muted-foreground/80">
            {detail}
          </span>
        ) : null}
      </span>
    </div>
  )
}
