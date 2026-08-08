import { useState } from "react";
import {
  FolderPlus,
  ImageOff,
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
        className="size-full object-cover transition duration-500 group-hover:scale-[1.04]"
        loading="lazy"
        onError={() => setFailed(true)}
      />
      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-[48%] bg-gradient-to-t from-black/85 via-black/40 to-transparent" />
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

function formatTime(iso: string) {
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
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
  onClick: () => void;
  disabled?: boolean;
  title: string;
  children: React.ReactNode;
  primary?: boolean;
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
      <div className="flex items-center justify-between gap-3 border-b border-white/8 px-6 py-4 pl-6 sm:px-8">
        <div>
          <h2 className="text-base font-semibold tracking-tight">项目</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">共 {total} 个</p>
        </div>
        <div className="flex items-center gap-2">
          <CircleBtn title="刷新列表" onClick={onRefresh} disabled={loading}>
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

      <div className="flex-1 overflow-y-auto px-4 py-4 sm:px-6 sm:py-5 lg:px-8">
        {loading && projects.length === 0 ? (
          <div className="flex h-40 items-center justify-center text-sm text-muted-foreground">
            <Loader2 className="mr-2 size-4 animate-spin" />
            加载项目…
          </div>
        ) : projects.length === 0 ? (
          <div className="glass-soft mx-auto flex max-w-sm flex-col items-center justify-center rounded-xl px-8 py-14 text-center">
            <Package className="size-9 text-muted-foreground/60" />
            <p className="mt-4 text-sm font-medium">还没有项目</p>
            <p className="mt-1.5 text-xs text-muted-foreground">
              点击右上角圆形 + 新建，告诉 Agent 你想创作什么
            </p>
            <CircleBtn title="新建项目" onClick={onNew} primary>
              <FolderPlus className="size-4" />
            </CircleBtn>
            <span className="mt-3 text-[10px] text-muted-foreground">
              新建项目
            </span>
          </div>
        ) : (
          <div
            className={cn(
              "grid gap-3 sm:gap-4",
              "grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 2xl:grid-cols-6",
            )}
          >
            {/* New project — compact card so the workspace fits more rows */}
            <button
              type="button"
              onClick={onNew}
              className={cn(
                "group relative aspect-[4/3] w-full overflow-hidden rounded-lg",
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
              const active = activeJobId === p.job_id;
              return (
                <div
                  key={p.job_id}
                  className={cn(
                    "group relative aspect-[4/3] w-full overflow-hidden rounded-lg text-left",
                    "glass-soft transition",
                    "hover:border-primary/40 hover:shadow-[0_12px_40px_oklch(0_0_0/0.45)]",
                    active && "border-primary ring-2 ring-primary/35",
                  )}
                >
                  <button
                    type="button"
                    onClick={() => onOpen(p.job_id)}
                    className="absolute inset-0 overflow-hidden rounded-lg text-left"
                  >
                    {/* Full-bleed 3:4 cover; icon placeholder when missing / broken */}
                    <div className="absolute inset-0">
                      <ProjectCover url={p.cover_url} name={p.name} />
                    </div>

                    <div className="absolute left-2.5 top-2.5 z-10">
                      <Badge
                        variant={statusVariant(p.status)}
                        className={cn(
                          "text-[10px] font-semibold tracking-[0.01em] shadow-[0_2px_12px_oklch(0_0_0/0.48)] backdrop-blur-md",
                          statusBadgeClass(p.status),
                        )}
                      >
                        {statusLabel(p.status)}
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
                    title={`删除项目：${p.name}`}
                    aria-label={`删除项目：${p.name}`}
                    onClick={() => {
                      setDeleteError(null);
                      setDeleteTarget(p);
                    }}
                    className="absolute right-2.5 top-2.5 z-20 flex size-8 items-center justify-center rounded-md border border-white/15 bg-black/55 text-white/75 opacity-100 backdrop-blur transition hover:border-destructive/70 hover:bg-destructive/85 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:opacity-0 sm:group-hover:opacity-100"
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
            className="glass-deep w-full max-w-sm overflow-hidden rounded-lg border border-white/12 shadow-2xl shadow-black/50"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-white/8 px-4 py-3">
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
                className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition hover:bg-white/10 hover:text-foreground disabled:opacity-40"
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
            <div className="flex justify-end gap-2 border-t border-white/8 px-4 py-3">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setDeleteTarget(null)}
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
  );
}
