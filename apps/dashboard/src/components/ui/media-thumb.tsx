import { useState } from "react"
import { ImageOff, X } from "lucide-react"

import { mediaUriUrl } from "@/lib/api"
import { MediaImage } from "@/components/ui/media-player"
import { cn } from "@/lib/utils"

/**
 * Shared media thumbnail for uploaded references / attachments.
 *
 * Accepts storage URIs (s3://…, file://…) or plain http(s) URLs; renders the
 * image (via the API proxy when needed), supports click-to-preview and
 * hover-to-remove.
 */
export function MediaThumb({
  uri,
  label,
  size = "md",
  onRemove,
  onPreview,
  className,
}: {
  uri: string
  label?: string
  size?: "sm" | "md"
  onRemove?: () => void
  onPreview?: (uri: string) => void
  className?: string
}) {
  const [failed, setFailed] = useState(false)
  const url =
    uri.startsWith("http") || uri.startsWith("/") ? uri : mediaUriUrl(uri)
  const sizeCls = size === "sm" ? "size-7" : "size-9"

  return (
    <div
      className={cn(
        "group relative shrink-0 overflow-hidden rounded-md border border-white/10 bg-muted",
        sizeCls,
        className,
      )}
      title={label || uri}
    >
      {!failed ? (
        <MediaImage
          src={url}
          alt={label || ""}
          fit="cover"
          className="size-full"
          mediaClassName={cn(onPreview && "cursor-zoom-in")}
          onError={() => setFailed(true)}
          onClick={(e) => {
            e.stopPropagation()
            onPreview?.(uri)
          }}
        />
      ) : (
        <span className="flex size-full items-center justify-center">
          <ImageOff
            className={size === "sm" ? "size-3" : "size-3.5"}
          />
        </span>
      )}
      {onRemove && (
        <button
          type="button"
          className="absolute inset-0 z-[2] flex items-center justify-center bg-black/60 text-white opacity-0 transition group-hover:opacity-100"
          onClick={(e) => {
            e.stopPropagation()
            onRemove()
          }}
          title="移除"
          aria-label="移除"
        >
          <X className="size-3" />
        </button>
      )}
    </div>
  )
}
