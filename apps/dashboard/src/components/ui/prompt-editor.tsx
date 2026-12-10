import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
} from "react"

import { cn } from "@/lib/utils"

export type PromptEditorHandle = {
  /** Insert a 「图N」 chip at the caret (falls back to the end of the text). */
  insertReference: (index: number, url: string) => void
}

function esc(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;")
}

/** Render prompt text → HTML where 「图N」 tokens become non-editable chips. */
function renderPromptHtml(
  value: string,
  references: { url: string }[],
): string {
  return value
    .split(/(图\d+)/)
    .map((part) => {
      const m = /^图(\d+)$/.exec(part)
      if (m) {
        const ref = references[Number(m[1]) - 1]
        return ref
          ? `<span class="ref-chip" contenteditable="false"><img src="${esc(
              ref.url,
            )}" alt="图${m[1]}" />图${m[1]}</span>`
          : esc(part)
      }
      return esc(part)
    })
    .join("")
}

/**
 * Content-editable prompt field with inline reference chips: typing `@` opens
 * a picker (managed by the parent), picking a reference inserts a non-editable
 * 「图N」 chip; the underlying value stays plain text (e.g. "画面里有图1").
 */
export const PromptEditor = forwardRef<
  PromptEditorHandle,
  {
    value: string
    /** Reference images backing 图N chips (index 0 → 图1). */
    references: { url: string }[]
    onChange: (next: string) => void
    /** Fired when the text contains `@` (parent opens the reference picker). */
    onAtTrigger?: () => void
    /** Fired when `@` is removed from the text (parent closes the picker). */
    onAtClear?: () => void
    onKeyDown?: (e: React.KeyboardEvent<HTMLDivElement>) => void
    placeholder?: string
    className?: string
  }
>(function PromptEditor(
  {
    value,
    references,
    onChange,
    onAtTrigger,
    onAtClear,
    onKeyDown,
    placeholder,
    className,
  },
  ref,
) {
  const elRef = useRef<HTMLDivElement>(null)

  // Sync when the external value differs from what the user is currently
  // editing (node switch / hydration). Keystrokes never rebuild the DOM, so
  // the caret stays put while typing.
  useEffect(() => {
    const el = elRef.current
    if (!el) return
    if ((el.textContent ?? "") !== value) {
      el.innerHTML = renderPromptHtml(value, references)
    }
  }, [value, references])

  const handleInput = useCallback(() => {
    const el = elRef.current
    if (!el) return
    const text = el.textContent ?? ""
    if (!text && el.innerHTML) el.innerHTML = ""
    onChange(text)
    if (text.includes("@")) onAtTrigger?.()
    else onAtClear?.()
  }, [onChange, onAtTrigger, onAtClear])

  useImperativeHandle(
    ref,
    () => ({
      insertReference(index, url) {
        const el = elRef.current
        if (!el) return
        const sel = window.getSelection()
        let range: Range
        if (sel && sel.rangeCount > 0 && el.contains(sel.anchorNode)) {
          range = sel.getRangeAt(0)
        } else {
          range = document.createRange()
          range.selectNodeContents(el)
          range.collapse(false)
        }
        const chip = document.createElement("span")
        chip.contentEditable = "false"
        chip.className = "ref-chip"
        chip.innerHTML = `<img src="${esc(url)}" alt="图${index}" />图${index}`
        range.insertNode(chip)
        // Drop the trigger `@` and re-render chips (caret moves to the end —
        // acceptable for an explicit pick action).
        const text = el.textContent ?? ""
        if (text.includes("@")) {
          el.innerHTML = renderPromptHtml(text.replace(/@/g, ""), references)
          const r = document.createRange()
          r.selectNodeContents(el)
          r.collapse(false)
          sel?.removeAllRanges()
          sel?.addRange(r)
        } else {
          range.setStartAfter(chip)
          range.collapse(true)
          sel?.removeAllRanges()
          sel?.addRange(range)
        }
        handleInput()
      },
    }),
    [handleInput, references],
  )

  return (
    <div
      ref={elRef}
      contentEditable
      role="textbox"
      aria-multiline="true"
      data-placeholder={placeholder}
      onInput={handleInput}
      onKeyDown={onKeyDown}
      className={cn(
        "prompt-editor w-full resize-none overflow-y-auto rounded-none border-0 bg-transparent px-4 py-3 text-[13px] leading-relaxed shadow-none focus-visible:outline-none",
        className,
      )}
    />
  )
})
