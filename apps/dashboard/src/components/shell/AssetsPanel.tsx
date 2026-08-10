import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import {
  Check,
  Download,
  ExternalLink,
  Film,
  FolderOpen,
  ImageOff,
  ImageIcon,
  LayoutGrid,
  Loader2,
  Maximize,
  RefreshCw,
  Trash2,
  X,
  ZoomIn,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import {
  MediaImage,
  MediaLoadOverlay,
  MediaPlayer,
  downloadMediaFile,
  mediaDownloadFilename,
  videoLoadPhaseFromElement,
  type MediaPlayerHandle,
} from "@/components/ui/media-player"
import { type AssetItem } from "@/lib/api"
import { cn } from "@/lib/utils"

/** Columns-per-row options; default 6 */
const COL_OPTIONS = [4, 5, 6, 7, 8] as const
const DEFAULT_COLS = 6
const COLS_STORAGE_KEY = "boombuble.assets.cols"

const COL_CLASS: Record<(typeof COL_OPTIONS)[number], string> = {
  4: "grid-cols-4",
  5: "grid-cols-5",
  6: "grid-cols-6",
  7: "grid-cols-7",
  8: "grid-cols-8",
}

function formatBytes(n: number) {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

function CircleBtn({
  onClick,
  disabled,
  title,
  children,
}: {
  onClick: () => void
  disabled?: boolean
  title: string
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "glass-soft inline-flex size-9 items-center justify-center rounded-md transition",
        "text-foreground hover:bg-white/10",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        "disabled:pointer-events-none disabled:opacity-40",
      )}
    >
      {children}
    </button>
  )
}

type Filter = "all" | "video" | "image"

export function AssetsPanel({
  assets,
  total,
  videoCount = 0,
  imageCount = 0,
  loading,
  onRefresh,
  onOpenProject,
  onDelete,
  onDeleteMany,
}: {
  assets: AssetItem[]
  total: number
  videoCount?: number
  imageCount?: number
  loading: boolean
  onRefresh: () => void
  onOpenProject?: (jobId: string) => void
  onDelete: (assetId: string) => Promise<void>
  onDeleteMany: (assetIds: string[]) => Promise<void>
}) {
  const [filter, setFilter] = useState<Filter>("all")
  const [preview, setPreview] = useState<AssetItem | null>(null)
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set())
  const [deleteTargets, setDeleteTargets] = useState<AssetItem[]>([])
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [cols, setCols] = useState<(typeof COL_OPTIONS)[number]>(() => {
    try {
      const raw = localStorage.getItem(COLS_STORAGE_KEY)
      const n = Number(raw)
      if (COL_OPTIONS.includes(n as (typeof COL_OPTIONS)[number])) {
        return n as (typeof COL_OPTIONS)[number]
      }
    } catch {
      /* ignore */
    }
    return DEFAULT_COLS
  })

  useEffect(() => {
    try {
      localStorage.setItem(COLS_STORAGE_KEY, String(cols))
    } catch {
      /* ignore */
    }
  }, [cols])

  const filtered = useMemo(() => {
    if (filter === "all") return assets
    return assets.filter((a) => a.kind === filter)
  }, [assets, filter])

  const assetTotal = Math.max(total, assets.length)
  const selectableFiltered = filtered.filter((asset) => Boolean(asset.id))
  const allFilteredSelected =
    selectableFiltered.length > 0 &&
    selectableFiltered.every((asset) => selectedIds.has(asset.id!))

  useEffect(() => {
    const availableIds = new Set(
      assets.flatMap((asset) => (asset.id ? [asset.id] : [])),
    )
    setSelectedIds((current) => {
      const next = new Set([...current].filter((id) => availableIds.has(id)))
      return next.size === current.size ? current : next
    })
  }, [assets])

  function toggleSelected(assetId: string) {
    setSelectedIds((current) => {
      const next = new Set(current)
      if (next.has(assetId)) next.delete(assetId)
      else next.add(assetId)
      return next
    })
  }

  function toggleAllFiltered() {
    setSelectedIds((current) => {
      const next = new Set(current)
      selectableFiltered.forEach((asset) => {
        if (allFilteredSelected) next.delete(asset.id!)
        else next.add(asset.id!)
      })
      return next
    })
  }

  async function confirmDelete() {
    const ids = deleteTargets.flatMap((asset) => (asset.id ? [asset.id] : []))
    if (ids.length === 0 || deleting) return
    setDeleting(true)
    setDeleteError(null)
    try {
      if (ids.length === 1) await onDelete(ids[0])
      else await onDeleteMany(ids)
      setSelectedIds((current) => {
        const next = new Set(current)
        ids.forEach((id) => next.delete(id))
        return next
      })
      setDeleteTargets([])
    } catch (error) {
      setDeleteError(error instanceof Error ? error.message : String(error))
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-white/8 px-4 py-3 sm:px-6">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold tracking-tight">资产</h2>
          <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
            共 {assetTotal}
            {videoCount > 0 || imageCount > 0
              ? ` · 视频 ${videoCount} · 图 ${imageCount}`
              : ""}
            <span className="text-muted-foreground/70">
              {" "}· 点击预览 · ⌘/Ctrl 点击多选
            </span>
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-1.5">
          <div className="glass-soft flex rounded-lg p-0.5">
            {(
              [
                ["all", "全部"],
                ["video", "视频"],
                ["image", "图片"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setFilter(key)}
                className={cn(
                  "rounded-md px-2.5 py-1 text-[11px] font-medium transition",
                  filter === key
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                {label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={toggleAllFiltered}
            disabled={selectableFiltered.length === 0 || deleting}
            className="glass-soft rounded-md px-2.5 py-2 text-[11px] font-medium text-muted-foreground transition hover:bg-white/10 hover:text-foreground disabled:pointer-events-none disabled:opacity-40"
          >
            {allFilteredSelected ? "取消全选" : "全选当前"}
          </button>
          {selectedIds.size > 0 && (
            <>
              <button
                type="button"
                onClick={() => setSelectedIds(new Set())}
                disabled={deleting}
                className="rounded-md px-2 py-2 text-[11px] font-medium text-muted-foreground transition hover:bg-white/10 hover:text-foreground disabled:opacity-40"
              >
                清空选择
              </button>
              <button
                type="button"
                onClick={() => {
                  setDeleteError(null)
                  setDeleteTargets(
                    assets.filter(
                      (asset) => asset.id && selectedIds.has(asset.id),
                    ),
                  )
                }}
                disabled={deleting}
                className="inline-flex items-center gap-1.5 rounded-md bg-destructive px-2.5 py-2 text-[11px] font-semibold text-white transition hover:bg-destructive/90 disabled:opacity-50"
              >
                <Trash2 className="size-3.5" />
                删除已选（{selectedIds.size}）
              </button>
            </>
          )}

          {/* Layout columns control */}
          <div
            className="glass-soft flex items-center gap-0.5 rounded-lg p-0.5"
            title="每行显示数量"
          >
            <span className="flex size-7 items-center justify-center text-muted-foreground">
              <LayoutGrid className="size-3.5" />
            </span>
            {COL_OPTIONS.map((n) => (
              <button
                key={n}
                type="button"
                title={`每行 ${n} 个`}
                aria-label={`每行 ${n} 个`}
                aria-pressed={cols === n}
                onClick={() => setCols(n)}
                className={cn(
                  "flex size-7 items-center justify-center rounded-md text-[11px] font-semibold transition",
                  cols === n
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:bg-white/10 hover:text-foreground",
                )}
              >
                {n}
              </button>
            ))}
          </div>

          <CircleBtn title="刷新资产" onClick={onRefresh} disabled={loading}>
            {loading ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <RefreshCw className="size-3.5" />
            )}
          </CircleBtn>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3 sm:px-6">
        {loading && assets.length === 0 ? (
          <div className="flex h-32 items-center justify-center text-sm text-muted-foreground">
            <Loader2 className="mr-2 size-4 animate-spin" />
            加载资产…
          </div>
        ) : assets.length === 0 ? (
          <div className="flex min-h-[280px] items-center justify-center">
            <ImageIcon
              aria-label="暂无资产"
              className="size-8 text-muted-foreground/35"
            />
          </div>
        ) : filtered.length === 0 ? (
          <div className="mx-auto flex max-w-sm flex-col items-center justify-center rounded-xl border border-dashed border-white/12 px-6 py-12 text-center">
            <ImageIcon className="size-7 text-muted-foreground/60" />
            <p className="mt-3 text-sm font-medium">没有匹配的{filter === "video" ? "视频" : "图片"}</p>
            <p className="mt-1 text-xs text-muted-foreground">
              换一个筛选，或导入新的参考图
            </p>
            <button
              type="button"
              onClick={() => setFilter("all")}
              className="mt-4 text-xs font-medium text-primary underline-offset-4 hover:underline"
            >
              查看全部资产
            </button>
          </div>
        ) : (
          <div className={cn("grid gap-2.5", COL_CLASS[cols])}>
            {filtered.map((a) => (
              <AssetCard
                key={a.id || a.uri}
                asset={a}
                selected={Boolean(a.id && selectedIds.has(a.id))}
                onToggleSelected={a.id ? () => toggleSelected(a.id!) : undefined}
                onPreview={() => setPreview(a)}
                onOpenProject={onOpenProject}
                onRequestDelete={
                  a.id
                    ? () => {
                        setDeleteError(null)
                        setDeleteTargets([a])
                      }
                    : undefined
                }
              />
            ))}
          </div>
        )}
      </div>

      {preview && (
        <AssetLightbox
          asset={preview}
          onClose={() => setPreview(null)}
          onRequestDelete={
            preview.id
              ? () => {
                  setPreview(null)
                  setDeleteError(null)
                  setDeleteTargets([preview])
                }
              : undefined
          }
          onOpenProject={
            preview.job_id
              ? () => {
                  const id = preview.job_id!
                  setPreview(null)
                  onOpenProject?.(id)
                }
              : undefined
          }
        />
      )}

      {deleteTargets.length > 0 && (
        <div
          className="fixed inset-0 z-[300] flex items-center justify-center bg-black/60 px-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-label="删除资产"
          onClick={() => !deleting && setDeleteTargets([])}
        >
          <div
            className="glass-deep w-full max-w-sm overflow-hidden rounded-lg border border-white/12 shadow-2xl shadow-black/50"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-white/8 px-4 py-3">
              <span className="flex items-center gap-2 text-sm font-semibold">
                <Trash2 className="size-4 text-destructive" />
                {deleteTargets.length > 1 ? "批量删除资产" : "删除资产"}
              </span>
              <button
                type="button"
                title="关闭"
                aria-label="关闭"
                disabled={deleting}
                onClick={() => setDeleteTargets([])}
                className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition hover:bg-white/10 hover:text-foreground disabled:opacity-40"
              >
                <X className="size-4" />
              </button>
            </div>
            <div className="px-4 py-4">
              <p className="text-sm leading-relaxed text-foreground">
                {deleteTargets.length > 1
                  ? `确定删除已选的 ${deleteTargets.length} 个资产吗？`
                  : `确定删除「${deleteTargets[0].name}」吗？`}
              </p>
              <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
                资产会从资产库隐藏，原始文件不会被物理删除。
              </p>
              {deleteError && (
                <p className="mt-3 text-xs text-destructive" role="alert">
                  删除失败：{deleteError}
                </p>
              )}
            </div>
            <div className="flex justify-end gap-2 border-t border-white/8 px-4 py-3">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setDeleteTargets([])}
                className="rounded-md px-3 py-1.5 text-xs text-muted-foreground transition hover:bg-white/10 hover:text-foreground disabled:opacity-40"
              >
                取消
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={() => void confirmDelete()}
                className="inline-flex items-center gap-1.5 rounded-md bg-destructive px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-destructive/90 disabled:opacity-50"
              >
                {deleting && <Loader2 className="size-3 animate-spin" />}
                {deleting ? "删除中" : "确认删除"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

/**
 * Avoid parking on t=0 — many generated MP4s open on a black (or empty) frame.
 * Prefer a mid-intro sample rather than a hair past zero.
 */
const ASSET_VIDEO_COVER_T = 0.35

function stripMediaFragment(url: string): string {
  return url.split("#")[0] || url
}

function coverCandidateTimes(duration: number): number[] {
  if (!(duration > 0) || !Number.isFinite(duration)) {
    // Prefer mid-intro samples before a hair-past-zero.
    return [0.8, ASSET_VIDEO_COVER_T, 1.5]
  }
  const mid = Math.min(Math.max(duration * 0.2, ASSET_VIDEO_COVER_T), duration * 0.45)
  const late = Math.min(Math.max(duration * 0.4, 0.8), Math.max(duration - 0.05, 0.05))
  const early = Math.min(ASSET_VIDEO_COVER_T, Math.max(duration * 0.08, 0.05))
  const half = Math.min(1.0, duration * 0.5)
  // Prefer mid first (least likely pure-black lead-in on generated MP4s).
  const ordered = [mid, half, late, early]
  const seen = new Set<number>()
  const out: number[] = []
  for (const t of ordered) {
    const key = Math.round(t * 1000) / 1000
    if (t < 0 || t >= duration || seen.has(key)) continue
    seen.add(key)
    out.push(t)
  }
  return out
}

function seekVideo(video: HTMLVideoElement, time: number, timeoutMs = 900): Promise<void> {
  return new Promise((resolve) => {
    if (!Number.isFinite(time)) {
      resolve()
      return
    }
    if (Math.abs(video.currentTime - time) <= 0.04 && video.readyState >= 2) {
      resolve()
      return
    }
    let settled = false
    const done = () => {
      if (settled) return
      settled = true
      video.removeEventListener("seeked", onSeeked)
      window.clearTimeout(timer)
      resolve()
    }
    const onSeeked = () => done()
    video.addEventListener("seeked", onSeeked)
    const timer = window.setTimeout(done, timeoutMs)
    try {
      video.currentTime = time
    } catch {
      done()
    }
  })
}

/** Wait until the browser has presented at least one decoded frame. */
function waitForPaintedFrame(video: HTMLVideoElement, timeoutMs = 500): Promise<void> {
  return new Promise((resolve) => {
    let settled = false
    const done = () => {
      if (settled) return
      settled = true
      window.clearTimeout(timer)
      resolve()
    }
    const timer = window.setTimeout(done, timeoutMs)
    const anyVideo = video as HTMLVideoElement & {
      requestVideoFrameCallback?: (
        cb: (now: number, meta: { mediaTime: number }) => void,
      ) => number
    }
    if (typeof anyVideo.requestVideoFrameCallback === "function") {
      anyVideo.requestVideoFrameCallback(() => done())
      return
    }
    // Fallback: two rAFs + a short wall-clock gap so the decoder can paint.
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        window.setTimeout(done, 120)
      })
    })
  })
}

/**
 * Sample mean luma of the current video frame (0–255).
 * Returns null when canvas is tainted / unavailable (cross-origin CDN, etc.).
 */
function sampleFrameLuma(video: HTMLVideoElement): number | null {
  const w = video.videoWidth
  const h = video.videoHeight
  if (!(w > 0 && h > 0)) return null
  try {
    const canvas = document.createElement("canvas")
    // Tiny sample is enough for "is this pure black?"
    canvas.width = 24
    canvas.height = 24
    const ctx = canvas.getContext("2d", { willReadFrequently: true })
    if (!ctx) return null
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
    const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height)
    let sum = 0
    const pixels = data.length / 4
    for (let i = 0; i < data.length; i += 4) {
      // Rec. 601 luma
      sum += 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]
    }
    return sum / pixels
  } catch {
    return null
  }
}

/**
 * Asset grid video cover: land on a non-black frame, force a real decode,
 * snapshot a poster so idle cards never depend on paused <video> paint,
 * then hover-play from the card surface.
 */
function AssetVideoCover({
  src,
  active,
  onFailed,
}: {
  src: string
  /** When true, play muted loop; when false, show poster / parked cover. */
  active: boolean
  onFailed: () => void
}) {
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const onFailedRef = useRef(onFailed)
  const coverTimeRef = useRef(ASSET_VIDEO_COVER_T)
  const revealTokenRef = useRef(0)
  const revealStartedForTokenRef = useRef(-1)
  const posterUrlRef = useRef<string | null>(null)
  const [ready, setReady] = useState(false)
  const [posterUrl, setPosterUrl] = useState<string | null>(null)
  onFailedRef.current = onFailed

  const revokePoster = () => {
    if (posterUrlRef.current?.startsWith("blob:")) {
      URL.revokeObjectURL(posterUrlRef.current)
    }
    posterUrlRef.current = null
  }

  const capturePoster = (video: HTMLVideoElement): string | null => {
    const w = video.videoWidth
    const h = video.videoHeight
    if (!(w > 0 && h > 0)) return null
    try {
      const canvas = document.createElement("canvas")
      // Cap poster resolution for grid thumbs — keeps memory in check.
      const maxEdge = 480
      const scale = Math.min(1, maxEdge / Math.max(w, h))
      canvas.width = Math.max(1, Math.round(w * scale))
      canvas.height = Math.max(1, Math.round(h * scale))
      const ctx = canvas.getContext("2d")
      if (!ctx) return null
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
      return canvas.toDataURL("image/jpeg", 0.82)
    } catch {
      return null
    }
  }

  /**
   * Decode a real painted frame:
   * 1) try cover candidates off zero  2) short muted play + frame callback
   * 3) skip pure-black samples when canvas is readable  4) freeze poster.
   */
  const revealCover = (video: HTMLVideoElement, token: number) => {
    if (video.readyState < 1) return
    if (token !== revealTokenRef.current) return
    // metadata / loadeddata / canplay all fire — only reveal once per src.
    if (revealStartedForTokenRef.current === token) return
    revealStartedForTokenRef.current = token

    let finished = false
    const finish = (poster: string | null) => {
      if (finished || token !== revealTokenRef.current) return
      finished = true
      try {
        video.pause()
      } catch {
        /* ignore */
      }
      const target = coverTimeRef.current
      if (Math.abs(video.currentTime - target) > 0.08) {
        try {
          video.currentTime = target
        } catch {
          /* ignore */
        }
      }
      if (poster) {
        revokePoster()
        posterUrlRef.current = poster
        setPosterUrl(poster)
      }
      setReady(true)
    }

    const run = async () => {
      let bestPoster: string | null = null
      try {
        // Property mute (not only attribute) — required for autoplay policies.
        video.muted = true
        video.playsInline = true

        const duration = Number.isFinite(video.duration) ? video.duration : 0
        const candidates = coverCandidateTimes(duration)

        for (const candidate of candidates) {
          if (token !== revealTokenRef.current) return
          coverTimeRef.current = candidate
          await seekVideo(video, candidate)
          if (token !== revealTokenRef.current) return

          // Force decode even when a still seek paints black.
          try {
            await video.play()
          } catch {
            /* autoplay blocked — still try to sample paused frame */
          }
          if (token !== revealTokenRef.current) {
            try {
              video.pause()
            } catch {
              /* ignore */
            }
            return
          }
          await waitForPaintedFrame(video)
          if (token !== revealTokenRef.current) {
            try {
              video.pause()
            } catch {
              /* ignore */
            }
            return
          }

          try {
            video.pause()
          } catch {
            /* ignore */
          }

          const luma = sampleFrameLuma(video)
          const poster = capturePoster(video)
          if (poster) bestPoster = poster

          // Luma unreadable (tainted / no size): accept first painted candidate.
          // Luma readable: skip near-black lead-ins common in gen MP4s.
          if (luma === null || luma >= 12) {
            coverTimeRef.current = candidate
            finish(bestPoster)
            return
          }
        }

        // All candidates black — still show the last capture / parked frame.
        if (candidates.length > 0) {
          coverTimeRef.current = candidates[candidates.length - 1]
        }
      } catch {
        /* decode errors — show whatever we captured */
      } finally {
        finish(bestPoster)
      }
    }

    void run()
  }

  useLayoutEffect(() => {
    const token = ++revealTokenRef.current
    setReady(false)
    setPosterUrl(null)
    revokePoster()
    coverTimeRef.current = ASSET_VIDEO_COVER_T
    const video = videoRef.current
    if (!video) return
    const cached = videoLoadPhaseFromElement(video)
    if (cached === "error") {
      onFailedRef.current()
      return
    }
    if (video.readyState >= 1) {
      revealCover(video, token)
    }
    return () => {
      revealTokenRef.current += 1
      try {
        video.pause()
      } catch {
        /* unmount */
      }
      revokePoster()
    }
    // revealCover closes over latest token helpers; src is the real reset key.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [src])

  useEffect(() => {
    const video = videoRef.current
    if (!video || !ready) return
    if (active) {
      video.muted = true
      void video.play().catch(() => {
        /* keep poster */
      })
      return
    }
    video.pause()
    const target = coverTimeRef.current
    if (Math.abs(video.currentTime - target) > 0.08) {
      try {
        video.currentTime = target
      } catch {
        /* ignore */
      }
    }
  }, [active, ready, src])

  const cleanSrc = stripMediaFragment(src)
  // Media fragment hints progressive demuxers to start away from t=0 before JS runs.
  const videoSrc = `${cleanSrc}#t=${ASSET_VIDEO_COVER_T}`

  return (
    <div className="media-load-frame absolute inset-0">
      <MediaLoadOverlay visible={!ready} label="视频加载中" />
      {/* Poster image is the idle surface — paused <video> paint is unreliable. */}
      {posterUrl && !active && (
        <img
          src={posterUrl}
          alt=""
          draggable={false}
          className="media-load-media absolute inset-0 size-full object-cover"
          data-ready={ready ? "true" : "false"}
        />
      )}
      <video
        ref={videoRef}
        src={videoSrc}
        className="media-load-media absolute inset-0 size-full object-cover"
        // Hide under the poster until hover; when no poster, this is the cover.
        data-ready={ready && (active || !posterUrl) ? "true" : "false"}
        muted
        loop
        playsInline
        preload="auto"
        onLoadedMetadata={(event) =>
          revealCover(event.currentTarget, revealTokenRef.current)
        }
        onLoadedData={(event) =>
          revealCover(event.currentTarget, revealTokenRef.current)
        }
        onCanPlay={(event) =>
          revealCover(event.currentTarget, revealTokenRef.current)
        }
        onError={() => onFailedRef.current()}
      />
    </div>
  )
}

function AssetCard({
  asset: a,
  selected,
  onToggleSelected,
  onPreview,
  onOpenProject,
  onRequestDelete,
}: {
  asset: AssetItem
  selected: boolean
  onToggleSelected?: () => void
  onPreview: () => void
  onOpenProject?: (jobId: string) => void
  onRequestDelete?: () => void
}) {
  const isVideo = a.kind === "video"
  const hasProject = Boolean(a.job_id)
  const [mediaFailed, setMediaFailed] = useState(false)
  const [hoverPlay, setHoverPlay] = useState(false)

  useEffect(() => {
    setMediaFailed(false)
    setHoverPlay(false)
  }, [a.url])

  return (
    <div
      className={cn(
        "group flex flex-col overflow-hidden rounded-lg transition",
        "glass-soft hover:border-primary/40",
        selected &&
          "border-primary ring-2 ring-primary ring-offset-2 ring-offset-background shadow-[0_10px_28px_oklch(0_0_0/0.45)]",
      )}
    >
      <div
        className="relative aspect-square overflow-hidden bg-black/50"
        onMouseEnter={() => {
          if (isVideo && !mediaFailed) setHoverPlay(true)
        }}
        onMouseLeave={() => setHoverPlay(false)}
      >
        {/* Media layer — not nested inside the hit-target button (invalid + breaks hover). */}
        {mediaFailed ? (
          <MediaPlaceholder />
        ) : isVideo ? (
          <AssetVideoCover
            src={a.url}
            active={hoverPlay}
            onFailed={() => setMediaFailed(true)}
          />
        ) : (
          <MediaImage
            src={a.url}
            alt={a.name}
            fit="cover"
            className="absolute inset-0 size-full"
            mediaClassName="transition duration-300 group-hover:scale-[1.04]"
            onError={() => setMediaFailed(true)}
          />
        )}

        <button
          type="button"
          onClick={(event) => {
            if ((event.metaKey || event.ctrlKey) && onToggleSelected) {
              onToggleSelected()
              return
            }
            onPreview()
          }}
          aria-pressed={selected}
          title={`${isVideo ? "全屏预览播放" : "放大查看"}；⌘/Ctrl 点击多选`}
          className="absolute inset-0 z-[2] size-full cursor-zoom-in bg-transparent text-left"
        >
          <span className="sr-only">
            {isVideo ? `预览视频 ${a.name}` : `预览图片 ${a.name}`}
          </span>
        </button>

        {selected && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 z-[3] rounded-[7px] border-2 border-primary bg-primary/10 shadow-[inset_0_0_0_1px_oklch(0_0_0/0.35)]"
          />
        )}

        <div className="pointer-events-none absolute inset-x-0 bottom-0 z-[3] h-2/5 bg-gradient-to-t from-black/75 to-transparent" />

        <div className="pointer-events-none absolute left-1.5 top-1.5 z-[4]">
          <Badge
            variant={isVideo ? "warning" : "secondary"}
            className="px-1.5 py-0 text-[9px] leading-4 backdrop-blur-md"
          >
            {isVideo ? (
              <span className="inline-flex items-center gap-0.5">
                <Film className="size-2.5" />
                {a.label || "视频"}
              </span>
            ) : (
              a.label || (a.source === "upload" ? "上传" : "图片")
            )}
          </Badge>
        </div>

        <span
          aria-hidden
          className={cn(
            "pointer-events-none absolute right-1.5 top-1.5 z-[4] flex size-6 items-center justify-center rounded-full backdrop-blur transition",
            selected
              ? "bg-primary text-primary-foreground shadow-[0_2px_8px_oklch(0_0_0/0.45)]"
              : "bg-black/50 text-white opacity-0 group-hover:opacity-100",
          )}
        >
          {selected ? (
            <Check className="size-3.5" strokeWidth={3} />
          ) : isVideo ? (
            <Maximize className="size-3" />
          ) : (
            <ZoomIn className="size-3" />
          )}
        </span>

        <div className="pointer-events-none absolute inset-x-0 bottom-0 z-[4] px-1.5 pb-1.5 pt-4">
          <p className="truncate text-[10px] font-medium leading-tight text-white drop-shadow">
            {a.name}
          </p>
        </div>
      </div>

      <div className="flex h-7 shrink-0 items-center border-t border-white/8 px-1.5">
        {hasProject && a.job_id ? (
          <button
            type="button"
            title={`打开项目：${a.project_name || a.job_id}`}
            onClick={() => onOpenProject?.(a.job_id!)}
            className={cn(
              "flex min-w-0 flex-1 items-center gap-1 rounded-md px-1 py-0.5 text-left",
              "text-[10px] text-muted-foreground transition hover:bg-white/8 hover:text-primary",
            )}
          >
            <FolderOpen className="size-3 shrink-0 opacity-80" />
            <span className="truncate font-medium">
              {a.project_name || a.job_id.slice(0, 8)}
            </span>
          </button>
        ) : (
          <span className="flex min-w-0 flex-1 items-center gap-1 px-1 text-[10px] text-muted-foreground/60">
            <ImageIcon className="size-3 shrink-0" />
            <span className="truncate">
              {formatBytes(a.size_bytes || 0)} · 未关联
            </span>
          </span>
        )}
        {onRequestDelete && (
          <button
            type="button"
            title={`删除资产：${a.name}`}
            aria-label={`删除资产：${a.name}`}
            onClick={(event) => {
              event.stopPropagation()
              onRequestDelete()
            }}
            className="ml-auto flex size-6 shrink-0 items-center justify-center rounded-md text-muted-foreground/60 transition hover:bg-destructive/15 hover:text-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Trash2 className="size-3" />
          </button>
        )}
      </div>
    </div>
  )
}

function MediaPlaceholder() {
  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-[linear-gradient(160deg,oklch(0.22_0.015_280),oklch(0.16_0.01_280))] text-muted-foreground/70">
      <span className="flex size-10 items-center justify-center rounded-full border border-white/10 bg-white/5">
        <ImageOff className="size-5" strokeWidth={1.5} />
      </span>
      <span className="text-[10px]">预览不可用</span>
    </div>
  )
}

/** Full-screen image zoom / video player */
function AssetLightbox({
  asset,
  onClose,
  onOpenProject,
  onRequestDelete,
}: {
  asset: AssetItem
  onClose: () => void
  onOpenProject?: () => void
  onRequestDelete?: () => void
}) {
  const isVideo = asset.kind === "video"
  const [mediaFailed, setMediaFailed] = useState(false)
  const [downloading, setDownloading] = useState(false)
  const playerRef = useRef<MediaPlayerHandle>(null)
  const stageRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const prev = document.body.style.overflow
    document.body.style.overflow = "hidden"
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
    }
    window.addEventListener("keydown", onKey)
    return () => {
      document.body.style.overflow = prev
      window.removeEventListener("keydown", onKey)
    }
  }, [onClose])

  useEffect(() => {
    if (!isVideo) return
    void playerRef.current?.play().catch(() => {})
  }, [isVideo, asset.url])

  async function enterFullscreen() {
    const el = playerRef.current?.video || stageRef.current
    if (!el) return
    try {
      if (el.requestFullscreen) {
        await el.requestFullscreen()
      } else if (
        "webkitRequestFullscreen" in el &&
        typeof (el as HTMLElement & { webkitRequestFullscreen: () => void })
          .webkitRequestFullscreen === "function"
      ) {
        ;(
          el as HTMLElement & { webkitRequestFullscreen: () => void }
        ).webkitRequestFullscreen()
      }
      void playerRef.current?.play().catch(() => {})
    } catch {
      /* ignore */
    }
  }

  return (
    <div
      className="fixed inset-0 z-[80] flex flex-col bg-black/85 backdrop-blur-md"
      role="dialog"
      aria-modal="true"
      aria-label={isVideo ? "视频预览" : "图片预览"}
      onClick={onClose}
    >
      {/* Toolbar */}
      <div
        className="flex shrink-0 items-center justify-between gap-3 px-4 py-3"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-white">{asset.name}</p>
          <p className="truncate text-[11px] text-white/55">
            {asset.label || asset.kind}
            {asset.project_name ? ` · ${asset.project_name}` : ""}
            {asset.size_bytes
              ? ` · ${formatBytes(asset.size_bytes)}`
              : ""}
            <span className="text-white/35"> · Esc 关闭</span>
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {isVideo && (
            <button
              type="button"
              title="浏览器全屏"
              onClick={() => void enterFullscreen()}
            className="inline-flex h-9 items-center gap-1.5 rounded-md bg-white/10 px-3 text-[11px] font-medium text-white transition hover:bg-white/15"
            >
              <Maximize className="size-3.5" />
              全屏
            </button>
          )}
          {onOpenProject && (
            <button
              type="button"
              title="打开关联项目"
              onClick={onOpenProject}
            className="inline-flex h-9 items-center gap-1.5 rounded-md bg-white/10 px-3 text-[11px] font-medium text-white transition hover:bg-white/15"
            >
              <FolderOpen className="size-3.5" />
              项目
            </button>
          )}
          {onRequestDelete && (
            <button
              type="button"
              title="删除资产"
              aria-label="删除资产"
              onClick={onRequestDelete}
              className="inline-flex size-9 items-center justify-center rounded-full bg-white/10 text-white transition hover:bg-destructive/80"
            >
              <Trash2 className="size-3.5" />
            </button>
          )}
          <button
            type="button"
            title={isVideo ? "下载视频" : "下载图片"}
            aria-label={isVideo ? "下载视频" : "下载图片"}
            disabled={downloading || !asset.url}
            onClick={() => {
              if (!asset.url || downloading) return
              setDownloading(true)
              void downloadMediaFile(
                asset.url,
                mediaDownloadFilename(isVideo ? "video" : "image", {
                  title: asset.name,
                  url: asset.url,
                }),
              ).finally(() => setDownloading(false))
            }}
            className="inline-flex h-9 items-center gap-1.5 rounded-md bg-white/10 px-3 text-[11px] font-medium text-white transition hover:bg-white/15 disabled:opacity-50"
          >
            {downloading ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <Download className="size-3.5" />
            )}
            下载
          </button>
          <a
            href={asset.url}
            target="_blank"
            rel="noreferrer"
            title="新窗口打开"
            className="inline-flex size-9 items-center justify-center rounded-full bg-white/10 text-white transition hover:bg-white/15"
          >
            <ExternalLink className="size-3.5" />
          </a>
          <button
            type="button"
            title="关闭"
            onClick={onClose}
            className="inline-flex size-9 items-center justify-center rounded-full bg-white/10 text-white transition hover:bg-white/15"
          >
            <X className="size-4" />
          </button>
        </div>
      </div>

      {/* Stage */}
      <div
        ref={stageRef}
        className="relative flex min-h-0 flex-1 items-center justify-center p-3 sm:p-6"
        onClick={(e) => e.stopPropagation()}
      >
        {mediaFailed ? (
          <MediaPlaceholder />
        ) : isVideo ? (
          <MediaPlayer
            ref={playerRef}
            src={asset.url}
            aspectRatio="16/9"
            fit="contain"
            controls
            autoPlay
            muted={false}
            preload="auto"
            onError={() => setMediaFailed(true)}
            className="w-full max-w-5xl rounded-lg shadow-2xl ring-1 ring-white/10 outline-none"
            aria-label={asset.name}
          />
        ) : (
          <MediaImage
            src={asset.url}
            alt={asset.name}
            fit="contain"
            loading="eager"
            className="max-h-full max-w-full rounded-lg shadow-2xl"
            mediaClassName="max-h-[calc(100vh-7rem)] max-w-full"
            onError={() => setMediaFailed(true)}
          />
        )}
      </div>
    </div>
  )
}
