import { type InputHTMLAttributes, type ReactNode, useEffect, useRef } from "react"
import { FileText, ImagePlus, Loader2, Play, X } from "lucide-react"

import { Button } from "@/components/ui/button"
import { DotMatrixLoader } from "@/components/ui/dot-matrix-loader"
import {
  ReferenceStack,
  type ReferenceStackItem,
} from "@/components/ui/reference-stack"
import { cn } from "@/lib/utils"

export type InspectorDocumentChip = {
  id: string
  name: string
}

/** Shared floating config popup chrome for every canvas node inspector. */
export function NodeInspectorShell({
  x,
  y,
  width,
  anchorX,
  ariaLabel,
  variant = "free",
  onClose,
  locked = false,
  className,
  children,
}: {
  x: number
  y: number
  width: number
  anchorX?: number
  ariaLabel: string
  variant?: "free" | "pipeline"
  onClose?: () => void
  locked?: boolean
  className?: string
  children: ReactNode
}) {
  useEffect(() => {
    if (!onClose) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return
      if (document.querySelector('[aria-modal="true"]')) return
      onClose()
    }
    window.addEventListener("keydown", closeOnEscape)
    return () => window.removeEventListener("keydown", closeOnEscape)
  }, [onClose])

  return (
    <aside
      {...(variant === "pipeline"
        ? { "data-node-inspector": true }
        : { "data-free-inspector": true })}
      role="dialog"
      aria-label={ariaLabel}
      onPointerDown={(event) => event.stopPropagation()}
      onClick={(event) => event.stopPropagation()}
      onWheel={(event) => event.stopPropagation()}
      style={{ left: x, top: y, width }}
      className={cn(
        "inspector-enter glass-deep absolute z-40 rounded-lg border border-border shadow-2xl shadow-black/40",
        className,
      )}
    >
      <div
        style={{ left: anchorX ?? width / 2 }}
        className="pointer-events-none absolute -top-1.5 size-3 -translate-x-1/2 rotate-45 border-l border-t border-border bg-card"
        aria-hidden
      />
      <fieldset
        disabled={locked}
        className={cn("m-0 w-full min-w-0 border-0 p-0", locked && "opacity-65")}
      >
        {children}
      </fieldset>
    </aside>
  )
}

/** Shared attachment strip: add control, image stack, optional document chips. */
export function InspectorAttachments({
  accept = "image/jpeg,image/png,image/webp",
  multiple = true,
  uploading = false,
  disabled = false,
  addLabel = "添加附件",
  addTitle,
  count,
  max,
  images = [],
  documents = [],
  onAddFiles,
  onPreviewImage,
  onRemoveImage,
  onRemoveDocument,
  error,
  emptyLabel,
  fileInputProps,
}: {
  accept?: string
  multiple?: boolean
  uploading?: boolean
  disabled?: boolean
  addLabel?: string
  addTitle?: string
  count?: number
  max?: number
  images?: ReferenceStackItem[]
  documents?: InspectorDocumentChip[]
  onAddFiles?: (files: File[]) => void
  onPreviewImage?: (item: ReferenceStackItem) => void
  onRemoveImage?: (item: ReferenceStackItem) => void
  onRemoveDocument?: (id: string) => void
  error?: string | null
  emptyLabel?: string
  fileInputProps?: InputHTMLAttributes<HTMLInputElement> &
    Record<`data-${string}`, string | boolean | undefined>
}) {
  const fileRef = useRef<HTMLInputElement>(null)
  const canAdd = Boolean(onAddFiles) && !disabled && !uploading
  const showCount =
    typeof count === "number" && typeof max === "number" && count > 0

  if (!onAddFiles && images.length === 0 && documents.length === 0 && !error) {
    if (!emptyLabel) return null
    return (
      <div className="flex min-h-11 items-center px-3 pt-2 pb-1">
        <div className="flex h-12 flex-1 items-center justify-center rounded-lg border border-dashed border-border text-[10px] text-muted-foreground">
          {emptyLabel}
        </div>
      </div>
    )
  }

  return (
    <div>
      <div className="flex min-h-11 items-start gap-2 overflow-visible px-3 pt-2 pb-1">
        {onAddFiles ? (
          <>
            <input
              ref={fileRef}
              type="file"
              accept={accept}
              multiple={multiple}
              className="sr-only"
              disabled={!canAdd}
              onChange={(event) => {
                void onAddFiles(Array.from(event.target.files ?? []))
                event.target.value = ""
              }}
              {...fileInputProps}
            />
            <button
              type="button"
              disabled={!canAdd}
              className="flex size-12 shrink-0 flex-col items-center justify-center gap-0.5 rounded-lg border border-border bg-muted text-[9px] text-muted-foreground transition hover:border-primary/35 hover:bg-primary/[0.06] hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-55"
              onClick={() => fileRef.current?.click()}
              title={addTitle || addLabel}
              aria-label={addLabel}
            >
              {uploading ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <ImagePlus className="size-3.5 text-primary" />
              )}
              {showCount ? (
                <span className="text-[8px] tabular-nums text-foreground/65">
                  {count}/{max}
                </span>
              ) : null}
            </button>
          </>
        ) : null}

        <ReferenceStack
          references={images}
          onPreview={onPreviewImage}
          onRemove={onRemoveImage}
        />

        {documents.map((document) => (
          <div
            key={document.id}
            className="flex h-12 max-w-40 items-center gap-1 rounded-lg border border-border bg-muted pl-2 pr-1 text-[10px] text-foreground/80"
            title={document.name}
          >
            <FileText className="size-3.5 shrink-0 text-primary" />
            <span className="truncate">{document.name}</span>
            {onRemoveDocument ? (
              <button
                type="button"
                className="flex size-6 shrink-0 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                onClick={() => onRemoveDocument(document.id)}
                aria-label={`移除附件 ${document.name}`}
              >
                <X className="size-3.5" />
              </button>
            ) : null}
          </div>
        ))}
      </div>
      {error ? (
        <p className="px-3 pt-1 text-[9px] leading-snug text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  )
}

/** Shared inspector action bar: model/params on the left, run control on the right. */
export function InspectorFooter({
  children,
  actionLabel,
  actionBusy = false,
  actionDisabled = false,
  actionTitle,
  onAction,
  hint,
}: {
  children?: ReactNode
  actionLabel: string
  actionBusy?: boolean
  actionDisabled?: boolean
  actionTitle?: string
  onAction: () => void
  hint?: string
}) {
  return (
    <footer className="relative flex min-h-12 items-center gap-1.5 border-t border-border px-2.5 py-2">
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1">
        {children}
      </div>
      <div className="ml-auto flex shrink-0 items-center gap-1.5">
        {hint ? (
          <span className="max-w-20 truncate text-[9px] text-muted-foreground">
            {hint}
          </span>
        ) : null}
        <Button
          type="button"
          size="icon"
          className="inspector-run-button size-9 shrink-0 rounded-lg"
          data-busy={actionBusy ? "true" : "false"}
          disabled={actionDisabled}
          onClick={onAction}
          aria-label={actionBusy ? "运行中" : actionLabel}
          title={actionTitle || (actionBusy ? "运行中" : actionLabel)}
        >
          {actionBusy ? (
            <DotMatrixLoader size={4} />
          ) : (
            <Play className="size-4" />
          )}
        </Button>
      </div>
    </footer>
  )
}
