import { Fragment } from "react"

import { cn } from "@/lib/utils"

/** Inline formatting: `code`, **bold**, plain text. */
function renderInline(s: string) {
  const codeParts = s.split(/(`[^`]+`)/g)
  return codeParts.map((p, i) => {
    if (p.startsWith("`")) {
      return (
        <code
          key={i}
          className="rounded-sm bg-white/10 px-1 font-mono text-[10px] text-primary"
        >
          {p.slice(1, -1)}
        </code>
      )
    }
    const boldParts = p.split(/(\*\*[^*]+\*\*)/g)
    return (
      <Fragment key={i}>
        {boldParts.map((bp, j) =>
          bp.startsWith("**") ? (
            <strong key={j} className="font-semibold text-foreground">
              {bp.slice(2, -2)}
            </strong>
          ) : (
            <Fragment key={j}>{bp}</Fragment>
          ),
        )}
      </Fragment>
    )
  })
}

/** One paragraph / list line, preserving newlines as separate rows. */
function Block({ text }: { text: string }) {
  const ul = text.match(/^[-*]\s+(.*)$/)
  if (ul) {
    return (
      <p className="flex gap-1.5">
        <span className="text-primary">•</span>
        <span className="min-w-0 flex-1">{renderInline(ul[1])}</span>
      </p>
    )
  }
  const ol = text.match(/^(\d+)\.\s+(.*)$/)
  if (ol) {
    return (
      <p className="flex gap-1.5">
        <span className="shrink-0 text-muted-foreground/70">{ol[1]}.</span>
        <span className="min-w-0 flex-1">{renderInline(ol[2])}</span>
      </p>
    )
  }
  return <p className="min-h-[1em]">{renderInline(text)}</p>
}

/**
 * Minimal terminal-style markdown renderer (no deps): fenced code blocks,
 * inline code, bold, `-`/`1.` lists, and line-based paragraphs — enough for
 * the Claude-Code-style Agent conversation surface.
 */
export function MarkdownText({
  text,
  className,
}: {
  text: string
  className?: string
}) {
  const parts = text.split(/(```[\s\S]*?```)/g)
  return (
    <div className={cn("space-y-1", className)}>
      {parts.map((part, i) => {
        if (part.startsWith("```")) {
          const code = part.slice(3, -3).replace(/^\n|\n$/g, "")
          return (
            <pre
              key={i}
              className="overflow-x-auto rounded-md border border-white/8 bg-black/40 px-2.5 py-2 font-mono text-[10px] leading-relaxed text-foreground/90"
            >
              {code}
            </pre>
          )
        }
        return (
          <div key={i} className="space-y-1">
            {part.split("\n").map((line, j) => (
              <Block key={j} text={line} />
            ))}
          </div>
        )
      })}
    </div>
  )
}
