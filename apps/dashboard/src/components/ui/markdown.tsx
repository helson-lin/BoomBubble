import { Fragment } from "react"

import { cn } from "@/lib/utils"

const HTML_TAG_RE = /<\/?([a-z][a-z0-9-]*)(?:\s[^>]*)?>/gi

/**
 * Convert the small subset of HTML commonly emitted by agents to Markdown.
 * This deliberately returns text instead of injecting HTML into the page.
 */
export function normalizeAgentMarkdown(text: string) {
  return text
    .split(/(```[\s\S]*?```)/g)
    .map((part) => {
      if (part.startsWith("```")) return part

      return part
        .replace(/<!--[\s\S]*?-->/g, "")
        .replace(/<br\s*\/?\s*>/gi, "\n")
        .replace(/<h([1-6])\b[^>]*>/gi, (_, level: string) => `${"#".repeat(Number(level))} `)
        .replace(/<\/h[1-6]\s*>/gi, "\n")
        .replace(/<\/p\s*>/gi, "\n")
        .replace(/<li\b[^>]*>/gi, "- ")
        .replace(/<\/li\s*>/gi, "\n")
        .replace(/<\/?(?:p|div|section|article|header|footer|ul|ol|pre|table|tr)\b[^>]*>/gi, "")
        .replace(/<blockquote\b[^>]*>/gi, "> ")
        .replace(/<\/blockquote\s*>/gi, "\n")
        .replace(/<strong\b[^>]*>/gi, "**")
        .replace(/<\/strong\s*>/gi, "**")
        .replace(/<(?:b)\b[^>]*>/gi, "**")
        .replace(/<\/b\s*>/gi, "**")
        .replace(/<em\b[^>]*>/gi, "*")
        .replace(/<\/em\s*>/gi, "*")
        .replace(/<i\b[^>]*>/gi, "*")
        .replace(/<\/i\s*>/gi, "*")
        .replace(/<code\b[^>]*>/gi, "`")
        .replace(/<\/code\s*>/gi, "`")
        .replace(HTML_TAG_RE, "")
        .replace(/[ \t]+\n/g, "\n")
        .replace(/\n{2,}/g, "\n")
    })
    .join("")
    .trim()
}

/** Inline formatting: `code`, **bold**, *italic*, links, plain text. */
function renderInline(s: string) {
  const codeParts = s.split(/(`[^`]+`)/g)
  return codeParts.map((p, i) => {
    if (p.startsWith("`")) {
      return (
        <code
          key={i}
          className="rounded-sm bg-muted px-1 font-mono text-[10px] text-primary"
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
            <Fragment key={j}>{renderItalicAndLinks(bp)}</Fragment>
          ),
        )}
      </Fragment>
    )
  })
}

function renderItalicAndLinks(text: string) {
  const parts = text.split(/(\[[^\]]+\]\([^\s)]+\))/g)
  return parts.map((part, index) => {
    const link = part.match(/^\[([^\]]+)\]\(([^\s)]+)\)$/)
    if (link) {
      return (
        <a
          key={index}
          href={link[2]}
          target="_blank"
          rel="noreferrer"
          className="text-primary underline underline-offset-2"
        >
          {link[1]}
        </a>
      )
    }
    const italicParts = part.split(/(\*[^*]+\*)/g)
    return italicParts.map((italicPart, italicIndex) =>
      italicPart.startsWith("*") ? (
        <em key={`${index}-${italicIndex}`} className="italic">
          {italicPart.slice(1, -1)}
        </em>
      ) : (
        <Fragment key={`${index}-${italicIndex}`}>{italicPart}</Fragment>
      ),
    )
  })
}

/** One paragraph / list line, preserving newlines as separate rows. */
function Block({ text }: { text: string }) {
  const heading = text.match(/^(#{1,6})\s+(.*)$/)
  if (heading) {
    const level = heading[1].length
    const headingClass =
      level === 1
        ? "text-base font-semibold"
        : level === 2
          ? "text-sm font-semibold"
          : "text-xs font-semibold"
    return <p className={cn("min-h-[1em]", headingClass)}>{renderInline(heading[2])}</p>
  }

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
  const parts = normalizeAgentMarkdown(text).split(/(```[\s\S]*?```)/g)
  return (
    <div className={cn("space-y-1", className)}>
      {parts.map((part, i) => {
        if (part.startsWith("```")) {
          const code = part.slice(3, -3).replace(/^\n|\n$/g, "")
          return (
            <pre
              key={i}
              className="overflow-x-auto rounded-md border border-border bg-muted px-2.5 py-2 font-mono text-[10px] leading-relaxed text-foreground/90"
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
