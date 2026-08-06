import { useEffect, useMemo, useRef, useState } from "react"
import {
  Check,
  ExternalLink,
  Film,
  FolderOpen,
  ImagePlus,
  ImageIcon,
  LayoutGrid,
  Loader2,
  Maximize,
  RefreshCw,
  Upload,
  X,
  ZoomIn,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { uploadProductImages, type AssetItem } from "@/lib/api"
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
        "glass-soft inline-flex size-9 items-center justify-center rounded-full transition",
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
}: {
  assets: AssetItem[]
  total: number
  videoCount?: number
  imageCount?: number
  loading: boolean
  onRefresh: () => void
  onOpenProject?: (jobId: string) => void
}) {
  const [filter, setFilter] = useState<Filter>("all")
  const [preview, setPreview] = useState<AssetItem | null>(null)
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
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

  function openFilePicker() {
    fileInputRef.current?.click()
  }

  function acceptFiles(files: FileList | null) {
    if (!files?.length || uploading) return
    setUploading(true)
    setUploadError(null)
    void uploadProductImages(files)
      .then(() => onRefresh())
      .catch((error) => {
        setUploadError(error instanceof Error ? error.message : String(error))
      })
      .finally(() => setUploading(false))
    if (fileInputRef.current) fileInputRef.current.value = ""
  }

  const firstUse = total === 0 && filter === "all"

  return (
    <div className="flex h-full flex-col">
      <input
        ref={fileInputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        multiple
        className="sr-only"
        onChange={(event) => acceptFiles(event.target.files)}
      />
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-white/8 px-4 py-3 sm:px-6">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold tracking-tight">资产</h2>
          <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
            共 {total}
            {videoCount > 0 || imageCount > 0
              ? ` · 视频 ${videoCount} · 图 ${imageCount}`
              : ""}
            <span className="text-muted-foreground/70"> · 点击预览</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-1.5">
          {!firstUse && (
            <button
              type="button"
              onClick={openFilePicker}
              disabled={uploading}
              className={cn(
                "inline-flex h-9 items-center gap-1.5 rounded-md px-3 text-[11px] font-semibold transition",
                "bg-primary text-primary-foreground shadow-[0_4px_18px_oklch(0.86_0.04_95/0.16)]",
                "hover:brightness-105 active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                "disabled:pointer-events-none disabled:opacity-50",
              )}
            >
              {uploading ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Upload className="size-3.5" />
              )}
              {uploading ? "上传中" : "导入图片"}
            </button>
          )}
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
                  "rounded-full px-2.5 py-1 text-[11px] font-medium transition",
                  filter === key
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Layout columns control */}
          <div
            className="glass-soft flex items-center gap-0.5 rounded-full p-0.5"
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
        {uploadError && (
          <div className="mb-4 flex items-start justify-between gap-3 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive-foreground" role="alert">
            <span>{uploadError}</span>
            <button
              type="button"
              className="shrink-0 text-[11px] underline underline-offset-2"
              onClick={() => setUploadError(null)}
            >
              关闭
            </button>
          </div>
        )}
        {loading && assets.length === 0 ? (
          <div className="flex h-32 items-center justify-center text-sm text-muted-foreground">
            <Loader2 className="mr-2 size-4 animate-spin" />
            加载资产…
          </div>
        ) : firstUse ? (
          <AssetOnboarding
            dragging={dragging}
            uploading={uploading}
            onChoose={openFilePicker}
            onDragEnter={(event) => {
              event.preventDefault()
              setDragging(true)
            }}
            onDragLeave={(event) => {
              if (event.currentTarget === event.target) setDragging(false)
            }}
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault()
              setDragging(false)
              acceptFiles(event.dataTransfer.files)
            }}
          />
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
                onPreview={() => setPreview(a)}
                onOpenProject={onOpenProject}
              />
            ))}
          </div>
        )}
      </div>

      {preview && (
        <AssetLightbox
          asset={preview}
          onClose={() => setPreview(null)}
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
    </div>
  )
}

function AssetOnboarding({
  dragging,
  uploading,
  onChoose,
  onDragEnter,
  onDragLeave,
  onDragOver,
  onDrop,
}: {
  dragging: boolean
  uploading: boolean
  onChoose: () => void
  onDragEnter: (event: React.DragEvent<HTMLButtonElement>) => void
  onDragLeave: (event: React.DragEvent<HTMLButtonElement>) => void
  onDragOver: (event: React.DragEvent<HTMLButtonElement>) => void
  onDrop: (event: React.DragEvent<HTMLButtonElement>) => void
}) {
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-8 py-8 sm:py-14 lg:flex-row lg:items-center lg:gap-12 lg:px-8">
      <div className="min-w-0 flex-1">
        <h3 className="max-w-md text-2xl font-semibold tracking-[-0.035em] text-foreground sm:text-3xl">
          先放一张参考图，
          <br />
          让创作有一个起点
        </h3>
        <p className="mt-4 max-w-md text-sm leading-6 text-muted-foreground">
          商品图、角色设定或风格参考都可以。上传后，它们会进入统一资产库，在项目和画布里随时复用。
        </p>

        <div className="mt-7 grid max-w-md gap-3 sm:grid-cols-3">
          {[
            "支持 JPG / PNG / WebP",
            "一次最多上传 10 张",
            "项目和画布均可引用",
          ].map((item) => (
            <div key={item} className="flex items-start gap-2 text-[11px] leading-4 text-muted-foreground">
              <Check className="mt-0.5 size-3.5 shrink-0 text-primary" />
              <span>{item}</span>
            </div>
          ))}
        </div>

      </div>

      <button
        type="button"
        aria-label="拖放图片到这里，或选择本地图片"
        aria-busy={uploading}
        onClick={onChoose}
        onDragEnter={onDragEnter}
        onDragLeave={onDragLeave}
        onDragOver={onDragOver}
        onDrop={onDrop}
        className={cn(
          "group relative flex min-h-[260px] flex-1 cursor-pointer flex-col items-center justify-center overflow-hidden rounded-2xl border border-dashed px-6 py-10 text-center transition",
          "bg-white/[0.025] hover:border-primary/55 hover:bg-primary/[0.045]",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/70 focus-visible:ring-offset-2 focus-visible:ring-offset-background",
          dragging && "border-primary bg-primary/[0.08]",
        )}
      >
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_28%,oklch(0.86_0.04_95/0.1),transparent_48%)] opacity-70 transition group-hover:opacity-100" />
        <div className="relative flex items-center gap-2.5">
          <span className="flex size-14 items-center justify-center rounded-xl border border-white/12 bg-white/[0.06] text-primary shadow-[0_12px_32px_oklch(0_0_0/0.22)]">
            {uploading ? <Loader2 className="size-6 animate-spin" /> : <Upload className="size-6" />}
          </span>
          <span className="flex size-11 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-muted-foreground transition group-hover:-translate-y-1">
            <Film className="size-5" />
          </span>
        </div>
        <p className="relative mt-6 text-sm font-semibold text-foreground">
          {uploading ? "正在整理你的图片…" : dragging ? "松开即可导入" : "拖放图片到这里"}
        </p>
        <p className="relative mt-2 text-xs text-muted-foreground">或点击选择本地文件</p>
        <span className="relative mt-6 inline-flex h-9 items-center gap-1.5 rounded-md bg-primary px-4 text-xs font-semibold text-primary-foreground transition group-hover:brightness-105 group-active:translate-y-px">
          <ImagePlus className="size-3.5" />
          选择图片
        </span>
      </button>
    </div>
  )
}

function AssetCard({
  asset: a,
  onPreview,
  onOpenProject,
}: {
  asset: AssetItem
  onPreview: () => void
  onOpenProject?: (jobId: string) => void
}) {
  const isVideo = a.kind === "video"
  const hasProject = Boolean(a.job_id)

  return (
    <div
      className={cn(
        "group flex flex-col overflow-hidden rounded-xl transition",
        "glass-soft hover:border-primary/40",
      )}
    >
      <button
        type="button"
        onClick={onPreview}
        title={isVideo ? "全屏预览播放" : "放大查看"}
        className="relative aspect-square cursor-zoom-in overflow-hidden bg-black/50 text-left"
      >
        {isVideo ? (
          <video
            src={a.url}
            className="absolute inset-0 size-full object-cover"
            muted
            playsInline
            preload="metadata"
            onMouseEnter={(e) => {
              void e.currentTarget.play().catch(() => {})
            }}
            onMouseLeave={(e) => {
              e.currentTarget.pause()
              e.currentTarget.currentTime = 0
            }}
          />
        ) : (
          <img
            src={a.url}
            alt={a.name}
            className="absolute inset-0 size-full object-cover transition duration-300 group-hover:scale-[1.04]"
            loading="lazy"
          />
        )}

        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-2/5 bg-gradient-to-t from-black/75 to-transparent" />

        <div className="absolute left-1.5 top-1.5">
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

        <span className="absolute right-1.5 top-1.5 flex size-6 items-center justify-center rounded-full bg-black/50 text-white opacity-0 backdrop-blur transition group-hover:opacity-100">
          {isVideo ? (
            <Maximize className="size-3" />
          ) : (
            <ZoomIn className="size-3" />
          )}
        </span>

        <div className="absolute inset-x-0 bottom-0 px-1.5 pb-1.5 pt-4">
          <p className="truncate text-[10px] font-medium leading-tight text-white drop-shadow">
            {a.name}
          </p>
        </div>
      </button>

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
      </div>
    </div>
  )
}

/** Full-screen image zoom / video player */
function AssetLightbox({
  asset,
  onClose,
  onOpenProject,
}: {
  asset: AssetItem
  onClose: () => void
  onOpenProject?: () => void
}) {
  const isVideo = asset.kind === "video"
  const videoRef = useRef<HTMLVideoElement>(null)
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
    if (!isVideo || !videoRef.current) return
    const v = videoRef.current
    void v.play().catch(() => {})
  }, [isVideo, asset.url])

  async function enterFullscreen() {
    const el = videoRef.current || stageRef.current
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
      if (videoRef.current) void videoRef.current.play().catch(() => {})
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
              className="inline-flex h-9 items-center gap-1.5 rounded-full bg-white/10 px-3 text-[11px] font-medium text-white transition hover:bg-white/15"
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
              className="inline-flex h-9 items-center gap-1.5 rounded-full bg-white/10 px-3 text-[11px] font-medium text-white transition hover:bg-white/15"
            >
              <FolderOpen className="size-3.5" />
              项目
            </button>
          )}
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
        {isVideo ? (
          <video
            ref={videoRef}
            src={asset.url}
            controls
            autoPlay
            playsInline
            className="max-h-full max-w-full rounded-lg bg-black shadow-2xl outline-none"
            style={{ maxHeight: "calc(100vh - 7rem)" }}
          />
        ) : (
          <img
            src={asset.url}
            alt={asset.name}
            className="max-h-full max-w-full rounded-lg object-contain shadow-2xl"
            style={{ maxHeight: "calc(100vh - 7rem)" }}
          />
        )}
      </div>
    </div>
  )
}
