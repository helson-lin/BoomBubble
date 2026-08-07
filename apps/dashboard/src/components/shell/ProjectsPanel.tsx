import { useState } from "react"
import {
  FolderPlus,
  ImageOff,
  Loader2,
  Package,
  Plus,
  RefreshCw,
  Trash2,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import type { ProjectSummary } from "@/lib/api"
import { cn } from "@/lib/utils"

/** Centered icon when no cover / image fails */
function CoverPlaceholder({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "flex size-full flex-col items-center justify-center gap-2",
        "bg-[linear-gradient(160deg,oklch(0.22_0.015_280),oklch(0.16_0.01_280))]",
        className,
      )}
    >
      <span className="flex size-14 items-center justify-center rounded-full border border-white/10 bg-white/5">
        <ImageOff
          className="size-6 text-muted-foreground/70"
          strokeWidth={1.5}
        />
      </span>
      <span className="text-[10px] text-muted-foreground/80">暂无参考图</span>
    </div>
  )
}

function ProjectCover({
  url,
  name,
}: {
  url: string | null | undefined
  name: string
}) {
  const [failed, setFailed] = useState(false)
  const showImg = Boolean(url?.trim()) && !failed

  if (!showImg) {
    return <CoverPlaceholder />
  }

  return (
    <>
      <img
        src={url!}
        alt={name}
        className="size-full object-cover transition duration-500 group-hover:scale-[1.04]"
        loading="lazy"
        onError={() => setFailed(true)}
      />
      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-[48%] bg-gradient-to-t from-black/85 via-black/40 to-transparent" />
    </>
  )
}

function statusVariant(
  status: string,
): "success" | "danger" | "warning" | "secondary" | "muted" {
  if (status === "READY" || status === "PUBLISHED") return "success"
  if (status.startsWith("FAILED")) return "danger"
  if (status === "CREATED") return "muted"
  return "warning"
}

function formatTime(iso: string) {
  try {
    return new Date(iso).toLocaleString()
  } catch {
    return iso
  }
}

/** Circular icon button (toolbar) */
function CircleBtn({
  onClick,
  disabled,
  title,
  children,
  primary,
}: {
  onClick: () => void
  disabled?: boolean
  title: string
  children: React.ReactNode
  primary?: boolean
}) {
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "inline-flex size-10 items-center justify-center rounded-full transition",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        "disabled:pointer-events-none disabled:opacity-40",
        primary
          ? "bg-primary text-primary-foreground shadow-[0_4px_18px_oklch(0.86_0.04_95/0.28)] hover:opacity-90"
          : "glass-soft text-foreground hover:bg-white/10",
      )}
    >
      {children}
    </button>
  )
}

export function ProjectsPanel({
  projects,
  total,
  loading,
  activeJobId,
  onRefresh,
  onOpen,
  onNew,
  onDelete,
}: {
  projects: ProjectSummary[]
  total: number
  loading: boolean
  activeJobId?: string
  onRefresh: () => void
  onOpen: (jobId: string) => void
  onNew: () => void
  onDelete: (jobId: string) => Promise<void>
}) {
  return (
    <div className="flex h-full flex-col">
      {/* Header glass strip */}
      <div className="flex items-center justify-between gap-3 border-b border-white/8 px-6 py-4 pl-6 sm:px-8">
        <div>
          <h2 className="text-base font-semibold tracking-tight">项目</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            共 {total} 个 · 3:4 封面 · 点选打开画布
          </p>
        </div>
        <div className="flex items-center gap-2">
          <CircleBtn
            title="刷新列表"
            onClick={onRefresh}
            disabled={loading}
          >
            {loading ? (
              <Loader2 className="size-4 animate-spin" />
            ) : (
              <RefreshCw className="size-4" />
            )}
          </CircleBtn>
          <CircleBtn title="新建项目" onClick={onNew} primary>
            <Plus className="size-4" strokeWidth={2.25} />
          </CircleBtn>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-6 pl-6 sm:px-8">
        {loading && projects.length === 0 ? (
          <div className="flex h-40 items-center justify-center text-sm text-muted-foreground">
            <Loader2 className="mr-2 size-4 animate-spin" />
            加载项目…
          </div>
        ) : projects.length === 0 ? (
          <div className="glass-soft mx-auto flex max-w-sm flex-col items-center justify-center rounded-3xl px-8 py-14 text-center">
            <Package className="size-9 text-muted-foreground/60" />
            <p className="mt-4 text-sm font-medium">还没有项目</p>
            <p className="mt-1.5 text-xs text-muted-foreground">
              点击右上角圆形 + 新建，在画布底部填写商品信息
            </p>
            <CircleBtn title="新建项目" onClick={onNew} primary>
              <FolderPlus className="size-4" />
            </CircleBtn>
            <span className="mt-3 text-[10px] text-muted-foreground">新建项目</span>
          </div>
        ) : (
          <div
            className={cn(
              "grid gap-4",
              "grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6",
            )}
          >
            {/* New project — full 3:4 glass card */}
            <button
              type="button"
              onClick={onNew}
              className={cn(
                "group relative aspect-[3/4] w-full overflow-hidden rounded-2xl",
                "glass-soft border border-dashed border-white/15",
                "flex flex-col items-center justify-center gap-3",
                "text-muted-foreground transition",
                "hover:border-primary/45 hover:text-primary",
              )}
            >
              <span className="flex size-12 items-center justify-center rounded-full border border-white/15 bg-white/5 transition group-hover:border-primary/40 group-hover:bg-primary/15">
                <Plus className="size-5" strokeWidth={2} />
              </span>
              <span className="text-sm font-medium">新建项目</span>
            </button>

            {projects.map((p) => {
              const active = activeJobId === p.job_id
              return (
                <div
                  key={p.job_id}
                  className={cn(
                    "group relative aspect-[3/4] w-full overflow-hidden rounded-2xl text-left",
                    "glass-soft transition",
                    "hover:border-primary/40 hover:shadow-[0_12px_40px_oklch(0_0_0/0.45)]",
                    active && "border-primary ring-2 ring-primary/35",
                  )}
                >
                  <button
                    type="button"
                    onClick={() => onOpen(p.job_id)}
                    className="absolute inset-0 overflow-hidden rounded-2xl text-left"
                  >
                    {/* Full-bleed 3:4 cover; icon placeholder when missing / broken */}
                    <div className="absolute inset-0">
                      <ProjectCover url={p.cover_url} name={p.name} />
                    </div>

                    <div className="absolute left-2.5 top-2.5 z-10">
                      <Badge
                        variant={statusVariant(p.status)}
                        className="text-[10px] shadow-sm backdrop-blur-md"
                      >
                        {p.status}
                      </Badge>
                    </div>

                    <div className="absolute inset-x-0 bottom-0 z-10 space-y-0.5 p-3">
                      <p className="truncate text-[13px] font-semibold leading-tight text-white drop-shadow">
                        {p.name}
                      </p>
                      <p className="truncate text-[10px] text-white/70">
                        {p.platform} · {p.duration_sec}s · {p.image_count} 图
                      </p>
                      <p className="truncate font-mono text-[9px] text-white/45">
                        {formatTime(p.updated_at)}
                      </p>
                    </div>
                  </button>
                  <button
                    type="button"
                    title="删除项目"
                    aria-label="删除项目"
                    onClick={(event) => {
                      event.stopPropagation()
                      if (window.confirm("确定删除项目「" + p.name + "」吗？")) void onDelete(p.job_id)
                    }}
                    className="absolute right-2.5 top-2.5 z-20 flex size-8 items-center justify-center rounded-md border border-white/15 bg-black/55 text-white/75 opacity-100 backdrop-blur transition hover:border-destructive/70 hover:bg-destructive/85 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:opacity-0 sm:group-hover:opacity-100"
                  >
                    <Trash2 className="size-3.5" />
                  </button>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
