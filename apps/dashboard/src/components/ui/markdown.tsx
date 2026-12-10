import { createElement, Fragment, type ReactNode } from "react"
import MarkdownIt from "markdown-it"
import type { Token } from "markdown-it"

import { cn } from "@/lib/utils"

const markdown = new MarkdownIt({
  html: false,
  breaks: true,
  linkify: true,
  typographer: false,
})

const SAFE_LINK_PROTOCOL = /^(?:https?:|mailto:|tel:|\/|#)/i

/** Remove model-emitted HTML while keeping visible text for MarkdownIt. */
export function normalizeAgentMarkdown(text: string) {
  const parts = (text || "").split(/(```[\s\S]*?```)/g)
  return parts
    .map((part, index) => {
      if (part.startsWith("```")) return part
      const normalized = part
        .replace(/<strong[^>]*>([\s\S]*?)<\/strong>/gi, "**$1**")
        .replace(/<(?:em|i)[^>]*>([\s\S]*?)<\/(?:em|i)>/gi, "_$1_")
        .replace(/<(?:del|s)[^>]*>([\s\S]*?)<\/(?:del|s)>/gi, "~~$1~~")
        .replace(/<h([1-6])[^>]*>([\s\S]*?)<\/h\1>/gi, (_, level, content) => `${"#".repeat(Number(level))} ${content}\n`)
        .replace(/<li[^>]*>/gi, "- ")
        .replace(/<\/li>/gi, "\n")
        .replace(/<\/p>/gi, "\n")
        .replace(/<!--[\s\S]*?-->/g, "")
        .replace(/<br\s*\/?\s*>/gi, "\n")
        .replace(/<\/?[^>]*>/g, "")
      return index > 0 && !parts[index - 1].startsWith("```")
        ? normalized.replace(/^\n/, "")
        : normalized
    })
    .join("")
    .trim()
}

function safeHref(raw: string) {
  const href = raw.trim()
  return SAFE_LINK_PROTOCOL.test(href) ? href : null
}

function tokenAttr(token: Token, name: string) {
  const value = token.attrGet(name)
  return typeof value === "string" && value ? value : undefined
}

function findClosingToken(tokens: Token[], openIndex: number, tag: string) {
  let depth = 0
  for (let index = openIndex; index < tokens.length; index += 1) {
    const token = tokens[index]
    if (token.tag === tag && token.nesting === 1) depth += 1
    if (token.tag === tag && token.nesting === -1) {
      depth -= 1
      if (depth === 0) return index
    }
  }
  return tokens.length
}

function inlineNodes(tokens: Token[], keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = []
  for (let index = 0; index < tokens.length; index += 1) {
    const token = tokens[index]
    const key = `${keyPrefix}-${index}`
    if (token.type === "text") nodes.push(token.content)
    else if (token.type === "code_inline") {
      nodes.push(<code key={key} className="rounded-sm bg-muted px-1 font-mono text-[10px] text-primary">{token.content}</code>)
    } else if (token.type === "softbreak" || token.type === "hardbreak") {
      nodes.push(<br key={key} />)
    } else if (token.type === "image") {
      const src = safeHref(tokenAttr(token, "src") || "")
      nodes.push(src ? <img key={key} src={src} alt={token.content} className="max-h-64 max-w-full rounded-md object-contain" /> : token.content)
    } else if (token.type === "link_open") {
      const closeIndex = findClosingToken(tokens, index, "a")
      const href = safeHref(tokenAttr(token, "href") || "")
      const content = inlineNodes(tokens.slice(index + 1, closeIndex), `${key}-link`)
      nodes.push(href ? <a key={key} href={href} target="_blank" rel="noreferrer" className="break-all text-primary underline underline-offset-2 [overflow-wrap:anywhere]">{content}</a> : <Fragment key={key}>{content}</Fragment>)
      index = closeIndex
    } else if (token.nesting === 1) {
      const closeIndex = findClosingToken(tokens, index, token.tag)
      const content = inlineNodes(tokens.slice(index + 1, closeIndex), `${key}-${token.tag}`)
      const element = token.tag === "strong" ? "strong" : token.tag === "em" ? "em" : token.tag === "s" ? "del" : null
      if (element) nodes.push(createElement(element, { key }, content))
      else nodes.push(...content)
      index = closeIndex
    }
  }
  return nodes
}

function blockClass(token: Token) {
  if (token.type === "paragraph_open") return "min-h-[1em] min-w-0 max-w-full"
  if (token.type === "heading_open") return token.tag === "h1" ? "text-base font-semibold" : token.tag === "h2" ? "text-sm font-semibold" : "text-xs font-semibold"
  if (token.type === "table_open") return "w-full min-w-max border-collapse text-left text-[11px]"
  if (token.type === "thead_open") return "bg-muted/60"
  if (token.type === "th_open") return "border-b border-border px-2.5 py-1.5 font-semibold text-foreground"
  if (token.type === "td_open") return "px-2.5 py-1.5 align-top text-foreground/85"
  if (token.type === "tr_open") return "border-b border-border last:border-b-0"
  if (token.type === "blockquote_open") return "border-l-2 border-border pl-3 text-muted-foreground"
  return undefined
}

function renderTokenSequence(tokens: Token[], start = 0, stopTag?: string): [ReactNode[], number] {
  const nodes: ReactNode[] = []
  let index = start
  while (index < tokens.length) {
    const token = tokens[index]
    if (token.nesting === -1 && token.tag === stopTag) return [nodes, index + 1]
    const key = `block-${index}`
    if (token.type === "inline") {
      nodes.push(<Fragment key={key}>{inlineNodes(token.children || [], key)}</Fragment>)
      index += 1
      continue
    }
    if (token.type === "fence" || token.type === "code_block") {
      nodes.push(<pre key={key} className="overflow-x-auto rounded-md border border-border bg-muted px-2.5 py-2 font-mono text-[10px] leading-relaxed text-foreground/90"><code>{token.content}</code></pre>)
      index += 1
      continue
    }
    if (token.type === "hr") {
      nodes.push(<hr key={key} className="border-border" />)
      index += 1
      continue
    }
    if (token.nesting === 1) {
      const [children, nextIndex] = renderTokenSequence(tokens, index + 1, token.tag)
      const props: Record<string, unknown> = { key }
      const className = blockClass(token)
      if (className) props.className = className
      if (token.tag === "table") props.className = "overflow-x-auto rounded-md border border-border"
      if (token.tag === "th" || token.tag === "td") {
        const align = tokenAttr(token, "style")?.match(/text-align:\s*(left|center|right)/)?.[1]
        if (align) props.style = { textAlign: align }
      }
      nodes.push(createElement(token.tag, props, children))
      index = nextIndex
      continue
    }
    index += 1
  }
  return [nodes, index]
}

export function MarkdownText({ text, className }: { text: string; className?: string }) {
  const tokens = markdown.parse(normalizeAgentMarkdown(text), {})
  const [nodes] = renderTokenSequence(tokens)
  return <div className={cn("min-w-0 max-w-full space-y-1 break-words", className)}>{nodes}</div>
}
