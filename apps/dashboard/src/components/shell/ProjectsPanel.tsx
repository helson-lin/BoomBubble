import { useEffect, useState } from "react";
import {
  FolderPlus,
  ImageOff,
  LayoutGrid,
  Loader2,
  Package,
  Plus,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { ProjectSummary } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Quiet studio plate when no cover / image fails */
function CoverPlaceholder({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "node-empty-surface flex size-full flex-col items-center justify-center gap-2.5",
        className,
      )}
    >
      <span className="flex size-12 items-center justify-center rounded-full border border-border bg-muted/70">
        <ImageOff
          className="size-5 text-muted-foreground/55"
          strokeWidth={1.4}
        />
      </span>
      <span className="text-[10px] tracking-wide text-muted-foreground/65">
        等待封面
      </span>
    </div>
  );
}

function ProjectCover({
  url,
  name,
}: {
  url: string | null | undefined;
  name: string;
}) {
  const [failed, setFailed] = useState(false);
  const showImg = Boolean(url?.trim()) && !failed;

  if (!showImg) {
    return <CoverPlaceholder />;
  }

  return (
    <>
      <img
        src={url!}
        alt={name}
        className="size-full object-cover transition duration-700 ease-out group-hover:scale-[1.045]"
        loading="lazy"
        onError={() => setFailed(true)}
      />
      <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/90 via-black/25 to-black/20" />
      <div className="pointer-events-none absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-black/45 to-transparent" />
    </>
  );
}

const STATUS_LABELS: Record<string, string> = {
  CREATED: "已创建",
  PLANNING: "规划中",
  PLANNED: "已规划",
  VALIDATING: "校验中",
  SCRIPTING: "脚本生成中",
  STORYBOARDING: "分镜生成中",
  ASSET_PROCESSING: "素材处理中",
  VOICE_SYNTHESIS: "配音合成中",
  VIDEO_RENDERING: "视频渲染中",
  QA_CHECKING: "QA 检查中",
  EXPERIMENTING: "多变体实验中",
  READY: "已完成",
  PUBLISHED: "已发布",
  FAILED_RETRYABLE: "失败·可重试",
  FAILED_MANUAL_REVIEW: "失败·待人工",
}

function statusLabel(status: string) {
  return STATUS_LABELS[status] ?? status
}

function statusVariant(
  status: string,
): "success" | "danger" | "warning" | "secondary" | "muted" {
  if (status === "READY" || status === "PUBLISHED") return "success";
  if (status.startsWith("FAILED")) return "danger";
  if (status === "CREATED") return "muted";
  return "warning";
}

/** High-contrast treatment for badges over arbitrary cover images. */
function statusBadgeClass(status: string) {
  if (status === "READY" || status === "PUBLISHED") {
    return "!border-[color:oklch(0.74_0.12_155/0.8)] !bg-[color:oklch(0.1_0.025_155/0.9)] !text-[color:oklch(0.88_0.1_155)]";
  }
  if (status.startsWith("FAILED")) {
    return "!border-[color:oklch(0.7_0.16_25/0.85)] !bg-[color:oklch(0.15_0.04_25/0.92)] !text-[color:oklch(0.9_0.12_25)]";
  }
  if (status === "CREATED") {
    return "!border-white/35 !bg-black/80 !text-white";
  }
  return "!border-[color:oklch(0.8_0.12_85/0.8)] !bg-[color:oklch(0.14_0.035_85/0.92)] !text-[color:oklch(0.92_0.1_85)]";
}

/** Columns-per-row options; default 8 */
const COL_OPTIONS = [4, 5, 6, 7, 8] as const
const DEFAULT_COLS = 8
const COLS_STORAGE_KEY = "boombuble.projects.cols"

const COL_CLASS: Record<(typeof COL_OPTIONS)[number], string> = {
  4: "grid-cols-4",
  5: "grid-cols-5",
  6: "grid-cols-6",
  7: "grid-cols-7",
  8: "grid-cols-8",
}

function formatTime(iso: string) {
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

/** Square icon button (toolbar) */
function CircleBtn({
  onClick,
  disabled,
  title,
  children,
}: {
  onClick: () => void;
  disabled?: boolean;
  title: string;
  children: React.ReactNode;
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
  );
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
  projects: ProjectSummary[];
  total: number;
  loading: boolean;
  activeJobId?: string;
  onRefresh: () => void;
  onOpen: (jobId: string) => void;
  onNew: () => void;
  onDelete: (jobId: string) => Promise<void>;
}) {
  const [deleteTarget, setDeleteTarget] = useState<ProjectSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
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

  async function confirmDelete() {
    if (!deleteTarget || deleting) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await onDelete(deleteTarget.job_id);
      setDeleteTarget(null);
    } catch (error) {
      setDeleteError(error instanceof Error ? error.message : String(error));
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="flex h-full flex-col">
      {/* Header glass strip */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3 sm:px-6">
        <div className="min-w-0">
          <h2 className="flex items-center gap-1.5 text-sm font-semibold tracking-tight">
            <Package className="size-3.5 text-muted-foreground" strokeWidth={1.7} />
            项目
          </h2>
          <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
            共 {total}
            <span className="text-muted-foreground/70"> · 点击打开画布</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-1.5">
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

          <CircleBtn title="刷新列表" onClick={onRefresh} disabled={loading}>
            {loading ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <RefreshCw className="size-3.5" />
            )}
          </CircleBtn>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-4 sm:px-6 sm:py-5 lg:px-8">
        {loading && projects.length === 0 ? (
          <div className="flex h-40 items-center justify-center text-sm text-muted-foreground">
            <Loader2 className="mr-2 size-4 animate-spin" />
            加载项目…
          </div>
        ) : projects.length === 0 ? (
          <div className="mx-auto flex max-w-5xl flex-col gap-6 border-y border-border/70 bg-gradient-to-r from-primary/[0.055] via-transparent to-transparent px-3 py-8 sm:flex-row sm:items-center sm:justify-between sm:px-6 sm:py-9">
            <div className="flex min-w-0 items-start gap-4">
              <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-xl border border-primary/20 bg-primary/[0.09] text-primary">
                <Package className="size-[17px]" strokeWidth={1.6} />
              </span>
              <div className="min-w-0">
                <p className="text-[16px] font-semibold tracking-tight text-foreground">
                  从这里开始，把第一个想法放上画布
                </p>
                <p className="mt-1.5 max-w-xl text-[12px] leading-relaxed text-muted-foreground">
                  新建一个项目，直接添加节点、连接素材并开始创作；需要时再让 Agent 协助。
                </p>
                <div className="mt-3 flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-[10px] text-muted-foreground/75">
                  <span>创建项目</span>
                  <span className="text-border" aria-hidden="true">·</span>
                  <span>添加节点</span>
                  <span className="text-border" aria-hidden="true">·</span>
                  <span>运行并迭代</span>
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={onNew}
              className="inline-flex min-h-9 shrink-0 items-center justify-center gap-2 self-start rounded-xl bg-primary px-4 py-2 text-[12px] font-semibold text-primary-foreground shadow-[0_6px_18px_oklch(0.86_0.04_95/0.16)] transition hover:-translate-y-px hover:opacity-95 active:translate-y-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background sm:self-center"
            >
              <FolderPlus className="size-3.5" />
              新建项目
            </button>
          </div>
        ) : (
          <div
            className={cn(
              "grid gap-3 sm:gap-4",
              /* Portrait covers — media leads (DESIGN: 3:4) */
              COL_CLASS[cols],
            )}
          >
            <button
              type="button"
              onClick={onNew}
              className={cn(
                "project-cover-card group relative aspect-[3/4] w-full overflow-hidden rounded-xl",
                "border border-dashed border-border",
                "flex flex-col items-center justify-center gap-3",
                "text-muted-foreground",
                "hover:border-primary/40 hover:text-primary",
              )}
            >
              <span className="flex size-12 items-center justify-center rounded-full border border-border bg-muted/70 transition group-hover:border-primary/40 group-hover:bg-primary/12">
                <Plus className="size-5" strokeWidth={1.75} />
              </span>
              <span className="text-[13px] font-medium tracking-tight">
                新建项目
              </span>
            </button>

            {projects.map((p) => {
              const active = activeJobId === p.job_id;
              const hasCover = Boolean(p.cover_url?.trim());
              return (
                <div
                  key={p.job_id}
                  data-active={active ? "true" : "false"}
                  className={cn(
                    "project-cover-card group relative aspect-[3/4] w-full overflow-hidden rounded-xl text-left",
                    "border border-border",
                    active && "border-primary/55",
                  )}
                >
                  <button
                    type="button"
                    onClick={() => onOpen(p.job_id)}
                    className="absolute inset-0 overflow-hidden rounded-xl text-left"
                  >
                    <div className="absolute inset-0">
                      <ProjectCover url={p.cover_url} name={p.name} />
                    </div>

                    <div className="absolute left-2.5 top-2.5 z-10">
                      <Badge
                        variant={statusVariant(p.status)}
                        className={cn(
                          "text-[10px] font-semibold tracking-[0.01em] backdrop-blur-md",
                          hasCover
                            ? cn(
                                "shadow-[0_2px_12px_oklch(0_0_0/0.48)]",
                                statusBadgeClass(p.status),
                              )
                            : "shadow-none",
                        )}
                      >
                        {statusLabel(p.status)}
                      </Badge>
                    </div>

                    <div className="absolute inset-x-0 bottom-0 z-10 space-y-1 p-3.5">
                      <p
                        className={cn(
                          "line-clamp-2 text-[13px] font-semibold leading-snug tracking-tight",
                          hasCover
                            ? "text-white drop-shadow"
                            : "text-card-foreground",
                        )}
                      >
                        {p.name}
                      </p>
                      <p
                        className={cn(
                          "truncate text-[10px]",
                          hasCover ? "text-white/65" : "text-muted-foreground",
                        )}
                      >
                        {[
                          p.platform && p.platform !== "general"
                            ? p.platform
                            : null,
                          p.image_count > 0 ? `${p.image_count} 图` : null,
                          formatTime(p.updated_at),
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </p>
                    </div>
                  </button>
                  <button
                    type="button"
                    title={`删除项目：${p.name}`}
                    aria-label={`删除项目：${p.name}`}
                    onClick={() => {
                      setDeleteError(null);
                      setDeleteTarget(p);
                    }}
                    className={cn(
                      "absolute right-2.5 top-2.5 z-20 flex size-8 items-center justify-center rounded-lg opacity-100 backdrop-blur-sm transition hover:border-destructive/70 hover:bg-destructive/85 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:opacity-0 sm:group-hover:opacity-100",
                      hasCover
                        ? "border border-white/12 bg-black/55 text-white/75"
                        : "border border-border bg-card text-muted-foreground",
                    )}
                  >
                    <Trash2 className="size-3.5" />
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {deleteTarget && (
        <div
          className="fixed inset-0 z-[300] flex items-center justify-center bg-black/60 px-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-label="删除项目"
          onClick={() => !deleting && setDeleteTarget(null)}
        >
          <div
            className="glass-deep w-full max-w-sm overflow-hidden rounded-lg border border-border shadow-lg"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-border px-4 py-3">
              <span className="flex items-center gap-2 text-sm font-semibold">
                <Trash2 className="size-4 text-destructive" />
                删除项目
              </span>
              <button
                type="button"
                title="关闭"
                aria-label="关闭"
                disabled={deleting}
                onClick={() => setDeleteTarget(null)}
                className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground disabled:opacity-40"
              >
                <X className="size-4" />
              </button>
            </div>
            <div className="px-4 py-4">
              <p className="text-sm leading-relaxed text-foreground">
                确定删除「{deleteTarget.name}」吗？
              </p>
              <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
                项目、执行记录和画布会被删除，关联资产会从资产库隐藏。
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
                onClick={() => setDeleteTarget(null)}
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
  );
}
