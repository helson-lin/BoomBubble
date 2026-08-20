import { useEffect, useMemo, useRef, useState } from "react"
import {
  ArrowLeft,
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
  RotateCcw,
  Trash2,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import {
  MediaImage,
  MediaPlayer,
  downloadMediaFile,
  mediaDownloadFilename,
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
        "text-foreground hover:bg-accent hover:text-accent-foreground",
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
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3 sm:px-6">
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
            className="glass-soft rounded-md px-2.5 py-2 text-[11px] font-medium text-muted-foreground transition hover:bg-accent hover:text-accent-foreground disabled:pointer-events-none disabled:opacity-40"
          >
            {allFilteredSelected ? "取消全选" : "全选当前"}
          </button>
          {selectedIds.size > 0 && (
            <>
              <button
                type="button"
                onClick={() => setSelectedIds(new Set())}
                disabled={deleting}
                className="rounded-md px-2 py-2 text-[11px] font-medium text-muted-foreground transition hover:bg-accent hover:text-accent-foreground disabled:opacity-40"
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
                    : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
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
          <div className="mx-auto flex max-w-5xl items-center border-y border-border/70 bg-gradient-to-r from-primary/[0.045] via-transparent to-transparent px-3 py-8 sm:px-6 sm:py-9">
            <div className="flex min-w-0 items-start gap-4">
              <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-xl border border-primary/20 bg-primary/[0.09] text-primary">
                <ImageIcon className="size-[17px]" strokeWidth={1.6} />
              </span>
              <div className="min-w-0">
                <p className="text-[16px] font-semibold tracking-tight text-foreground">
                  素材会在这里汇集
                </p>
                <p className="mt-1.5 max-w-xl text-[12px] leading-relaxed text-muted-foreground">
                  在项目中生成或上传图片、视频，完成后的素材会自动收纳到资产库，随时可以预览和复用。
                </p>
                <div className="mt-3 flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-[10px] text-muted-foreground/75">
                  <span>生成或上传</span>
                  <span className="text-border" aria-hidden="true">·</span>
                  <span>预览整理</span>
                  <span className="text-border" aria-hidden="true">·</span>
                  <span>回到画布复用</span>
                </div>
              </div>
            </div>
          </div>
        ) : filtered.length === 0 ? (
          <div className="mx-auto flex max-w-sm flex-col items-center justify-center rounded-xl border border-dashed border-border px-6 py-12 text-center">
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
          className="fixed inset-0 z-[300] flex items-center justify-center bg-[var(--scrim)] px-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-label="删除资产"
          onClick={() => !deleting && setDeleteTargets([])}
        >
          <div
            className="glass-deep w-full max-w-sm overflow-hidden rounded-lg border border-border shadow-lg"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-border px-4 py-3">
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
                className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground disabled:opacity-40"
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
            <div className="flex justify-end gap-2 border-t border-border px-4 py-3">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setDeleteTargets([])}
                className="rounded-md px-3 py-1.5 text-xs text-muted-foreground transition hover:bg-accent hover:text-accent-foreground disabled:opacity-40"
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

/** Same-origin poster API — FFmpeg still, cached per storage URI. */
function assetVideoPosterUrl(uri: string): string {
  return `/api/v1/media/poster?uri=${encodeURIComponent(uri)}`
}

/**
 * Asset grid video cover.
 *
 * Uses a single always-visible <video> with a server poster. Do NOT use the
 * media-load `data-ready` opacity hide here — cached posters often skip
 * `onLoad`, which left every card pure black after the previous approach.
 *
 * - Idle: browser paints `poster` (non-black mid-clip still from the API).
 * - Hover: muted loop playback.
 * - Lazy: only set src/poster once the card is near the viewport.
 */
function AssetVideoCover({
  src,
  uri,
  active,
  onFailed,
}: {
  src: string
  uri: string
  active: boolean
  onFailed: () => void
}) {
  const rootRef = useRef<HTMLDivElement | null>(null)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const [inView, setInView] = useState(false)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const el = rootRef.current
    if (!el || typeof IntersectionObserver === "undefined") {
      setInView(true)
      return
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setInView(true)
          io.disconnect()
        }
      },
      { rootMargin: "240px 0px", threshold: 0.01 },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [])

  useEffect(() => {
    setFailed(false)
  }, [src, uri])

  useEffect(() => {
    const video = videoRef.current
    if (!video || !inView || failed) return
    video.muted = true
    if (active) {
      void video.play().catch(() => {
        /* keep poster frame */
      })
      return
    }
    video.pause()
    // Park near the start of real content after hover so idle isn't t=0 black.
    try {
      if (Number.isFinite(video.duration) && video.duration > 0.5) {
        const park = Math.min(0.8, video.duration * 0.15)
        if (video.currentTime < 0.05 || video.currentTime > park + 0.5) {
          video.currentTime = park
        }
      }
    } catch {
      /* ignore seek errors before metadata */
    }
  }, [active, inView, failed, src])

  const poster = uri && inView ? assetVideoPosterUrl(uri) : undefined
  const mediaSrc = inView && !failed ? src : undefined

  return (
    <div ref={rootRef} className="media-void absolute inset-0">
      {failed ? (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 text-muted-foreground/70">
          <Film className="size-6 opacity-50" />
          <span className="text-[10px]">视频不可用</span>
        </div>
      ) : (
        <video
          ref={videoRef}
          // Native poster stays visible without opacity hacks; src loads lazily.
          src={mediaSrc}
          poster={poster}
          className="absolute inset-0 size-full object-cover"
          muted
          loop
          playsInline
          preload={active ? "auto" : "metadata"}
          onError={() => {
            setFailed(true)
            onFailed()
          }}
        />
      )}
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
        className="media-void relative aspect-square overflow-hidden"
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
            uri={a.uri}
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

        <div className="chrome-fade-bottom pointer-events-none absolute inset-x-0 bottom-0 z-[3] h-2/5" />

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
              : "bg-[var(--scrim)] chrome-on-media opacity-0 group-hover:opacity-100",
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
          <p className="chrome-on-media truncate text-[10px] font-medium leading-tight">
            {a.name}
          </p>
        </div>
      </div>

      <div className="flex h-7 shrink-0 items-center border-t border-border px-1.5">
        {hasProject && a.job_id ? (
          <button
            type="button"
            title={`打开项目：${a.project_name || a.job_id}`}
            onClick={() => onOpenProject?.(a.job_id!)}
            className={cn(
              "flex min-w-0 flex-1 items-center gap-1 rounded-md px-1 py-0.5 text-left",
              "text-[10px] text-muted-foreground transition hover:bg-accent hover:text-primary",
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
    <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-muted text-muted-foreground/70">
      <span className="flex size-10 items-center justify-center rounded-full border border-border bg-card">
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
  const [imageZoom, setImageZoom] = useState(1)
  const [imagePan, setImagePan] = useState({ x: 0, y: 0 })
  const [draggingImage, setDraggingImage] = useState(false)
  const playerRef = useRef<MediaPlayerHandle>(null)
  const stageRef = useRef<HTMLDivElement>(null)
  const imageDragRef = useRef<{
    pointerId: number
    x: number
    y: number
    pan: { x: number; y: number }
  } | null>(null)

  const clampImageZoom = (value: number) =>
    Math.min(4, Math.max(1, Math.round(value * 4) / 4))

  const clampImagePan = (pan: { x: number; y: number }, zoom: number) => {
    const stage = stageRef.current
    if (!stage || zoom <= 1) return { x: 0, y: 0 }
    const maxX = (stage.clientWidth * (zoom - 1)) / 2
    const maxY = (stage.clientHeight * (zoom - 1)) / 2
    return {
      x: Math.min(maxX, Math.max(-maxX, pan.x)),
      y: Math.min(maxY, Math.max(-maxY, pan.y)),
    }
  }

  function setImageZoomAround(nextZoom: number) {
    const next = clampImageZoom(nextZoom)
    setImageZoom(next)
    setImagePan((current) => clampImagePan(current, next))
  }

  function resetImageView() {
    setImageZoom(1)
    setImagePan({ x: 0, y: 0 })
  }

  useEffect(() => {
    const prev = document.body.style.overflow
    document.body.style.overflow = "hidden"
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
      if (isVideo) return
      if (e.key === "+" || e.key === "=") {
        e.preventDefault()
        setImageZoomAround(imageZoom + 0.25)
      } else if (e.key === "-") {
        e.preventDefault()
        setImageZoomAround(imageZoom - 0.25)
      } else if (e.key === "0") {
        e.preventDefault()
        resetImageView()
      }
    }
    window.addEventListener("keydown", onKey)
    return () => {
      document.body.style.overflow = prev
      window.removeEventListener("keydown", onKey)
    }
  }, [imageZoom, isVideo, onClose])

  useEffect(() => {
    setMediaFailed(false)
    resetImageView()
    setDraggingImage(false)
  }, [asset.url])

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
      className="fixed inset-0 z-[80] flex flex-col bg-[var(--scrim-heavy)] backdrop-blur-md"
      role="dialog"
      aria-modal="true"
      aria-label={isVideo ? "视频预览" : "图片预览"}
      onClick={onClose}
    >
      {/* Toolbar */}
      <div
        className="flex shrink-0 items-center gap-3 px-4 py-3"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          title="返回资产列表"
          onClick={onClose}
          className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-md bg-white/10 px-3 text-[11px] font-medium text-white transition hover:bg-white/15"
        >
          <ArrowLeft className="size-3.5" />
          返回资产列表
        </button>
        <div className="min-w-0">
          <p className="chrome-on-media truncate text-sm font-medium">{asset.name}</p>
          <p className="chrome-on-media-muted truncate text-[11px]">
            {asset.label || asset.kind}
            {asset.project_name ? ` · ${asset.project_name}` : ""}
            {asset.size_bytes
              ? ` · ${formatBytes(asset.size_bytes)}`
              : ""}
            <span className="opacity-70">
              · Esc 关闭
              {!isVideo && " · 滚轮缩放 · 拖拽平移"}
            </span>
          </p>
        </div>
        <div className="ml-auto flex shrink-0 items-center gap-1.5">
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
          {!isVideo && (
            <div
              className="flex h-9 items-center gap-0.5 rounded-md bg-white/10 p-0.5"
              role="group"
              aria-label="图片缩放"
              onClick={(event) => event.stopPropagation()}
            >
              <button
                type="button"
                title="缩小图片"
                aria-label="缩小图片"
                onClick={() => setImageZoomAround(imageZoom - 0.25)}
                disabled={imageZoom <= 1}
                className="inline-flex size-8 items-center justify-center rounded-[5px] text-white transition hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-35"
              >
                <ZoomOut className="size-3.5" />
              </button>
              <button
                type="button"
                title="重置图片视图"
                aria-label={`重置图片视图，当前 ${Math.round(imageZoom * 100)}%`}
                onClick={resetImageView}
                className="min-w-12 rounded-[5px] px-1.5 text-[10px] font-medium tabular-nums text-white transition hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                {Math.round(imageZoom * 100)}%
              </button>
              <button
                type="button"
                title="放大图片"
                aria-label="放大图片"
                onClick={() => setImageZoomAround(imageZoom + 0.25)}
                disabled={imageZoom >= 4}
                className="inline-flex size-8 items-center justify-center rounded-[5px] text-white transition hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-35"
              >
                <ZoomIn className="size-3.5" />
              </button>
              <button
                type="button"
                title="重置图片视图"
                aria-label="重置图片视图"
                onClick={resetImageView}
                className="inline-flex size-8 items-center justify-center rounded-[5px] text-white transition hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                <RotateCcw className="size-3" />
              </button>
            </div>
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
        className={cn(
          "media-void relative flex min-h-0 min-w-0 flex-1 items-center justify-center overflow-hidden p-3 sm:p-6",
          !isVideo && imageZoom > 1 && !draggingImage
            ? "cursor-grab"
            : !isVideo && imageZoom > 1
              ? "cursor-grabbing"
              : "",
        )}
        onClick={(e) => e.stopPropagation()}
        onWheel={(event) => {
          if (isVideo) return
          event.preventDefault()
          setImageZoomAround(imageZoom - Math.sign(event.deltaY) * 0.25)
        }}
        onPointerDown={(event) => {
          if (isVideo || imageZoom <= 1 || event.button !== 0) return
          event.currentTarget.setPointerCapture(event.pointerId)
          imageDragRef.current = {
            pointerId: event.pointerId,
            x: event.clientX,
            y: event.clientY,
            pan: imagePan,
          }
          setDraggingImage(true)
        }}
        onPointerMove={(event) => {
          const drag = imageDragRef.current
          if (!drag || drag.pointerId !== event.pointerId) return
          setImagePan(
            clampImagePan(
              {
                x: drag.pan.x + event.clientX - drag.x,
                y: drag.pan.y + event.clientY - drag.y,
              },
              imageZoom,
            ),
          )
        }}
        onPointerUp={(event) => {
          if (imageDragRef.current?.pointerId !== event.pointerId) return
          imageDragRef.current = null
          setDraggingImage(false)
          event.currentTarget.releasePointerCapture(event.pointerId)
        }}
        onPointerCancel={() => {
          imageDragRef.current = null
          setDraggingImage(false)
        }}
      >
        {mediaFailed ? (
          <MediaPlaceholder />
        ) : isVideo ? (
          <MediaPlayer
            ref={playerRef}
            src={asset.url}
            poster={asset.uri ? assetVideoPosterUrl(asset.uri) : undefined}
            aspectRatio="16/9"
            fit="contain"
            controls
            autoPlay
            muted
            playsInline
            preload="auto"
            className="max-h-full max-w-full rounded-lg"
            onError={() => setMediaFailed(true)}
          />
        ) : (
          <div
            className="flex size-full items-center justify-center"
            onDoubleClick={() =>
              setImageZoomAround(imageZoom > 1 ? 1 : 2)
            }
            style={{
              transform: `translate3d(${imagePan.x}px, ${imagePan.y}px, 0) scale(${imageZoom})`,
              transformOrigin: "center",
              transition: draggingImage ? "none" : "transform 180ms ease-out",
            }}
          >
            <MediaImage
              src={asset.url}
              alt={asset.name}
              fit="contain"
              loading="eager"
              className="size-full"
              mediaClassName="pointer-events-none"
              onError={() => setMediaFailed(true)}
            />
          </div>
        )}
      </div>
    </div>
  )
}
