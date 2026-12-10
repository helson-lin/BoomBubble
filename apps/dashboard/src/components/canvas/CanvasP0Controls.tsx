import { useEffect, useMemo, useRef, useState } from "react"
import {
  ChevronDown,
  Check,
  CircleStop,
  CloudAlert,
  Clock3,
  History,
  ListVideo,
  Lock,
  Pause,
  Play,
  Redo2,
  RotateCcw,
  Unlock,
  Undo2,
  X,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import { mediaUriUrl, type CanvasGraphVersion } from "@/lib/api"
import type {
  CanvasEstimate,
  CanvasP0Node,
  FreeNodeRunRecord,
} from "@/lib/canvasP0"
import { CANVAS_P0_CONTROLS_CLASSNAME } from "@/lib/canvasP0"
import {
  canvasTaskStatusLabel,
  canvasTaskFailureHint,
  canvasTaskFailureText,
  type CanvasTaskActivity,
  type CanvasTaskConnection,
} from "@/lib/canvasTasks"
import { cn } from "@/lib/utils"
import type { CanvasPersistenceStatus } from "@/lib/canvasPersistence"
import { compareCanvasHistory } from "@/lib/canvasHistory"

export function CanvasP0Controls({
  canUndo,
  canRedo,
  selectedNode,
  selectedCount,
  tasks,
  taskTitles,
  activityConnection,
  activityLoaded,
  paused,
  versions,
  saveStatus,
  onUndo,
  onRedo,
  onRunAll,
  onRunDownstream,
  onRunSelected,
  onTogglePause,
  onCancelTask,
  onRetryTask,
  onToggleLock,
  onRestoreRun,
  onRerunFromHistory,
  onRestoreVersion,
  onRefreshVersions,
  onRetrySave,
  onKeepLocal: _onKeepLocal,
  onLoadServer: _onLoadServer,
}: {
  canUndo: boolean
  canRedo: boolean
  selectedNode?: CanvasP0Node
  selectedCount: number
  tasks: CanvasTaskActivity[]
  taskTitles: Record<string, string>
  activityConnection: CanvasTaskConnection
  activityLoaded: boolean
  paused: boolean
  versions: CanvasGraphVersion[]
  saveStatus: CanvasPersistenceStatus
  onUndo: () => void
  onRedo: () => void
  onRunAll: () => void
  onRunDownstream: () => void
  onRunSelected: () => void
  onTogglePause: () => void
  onCancelTask: (taskId?: string) => void
  onRetryTask: (taskId: string) => void
  onToggleLock: () => void
  onRestoreRun: (record: FreeNodeRunRecord) => void
  onRerunFromHistory: (record: FreeNodeRunRecord) => void
  onRestoreVersion: (version: number) => void
  onRefreshVersions: () => void
  onRetrySave: () => void
  /** Kept for call-site stability; resolve actions render in CanvasConflictBanner. */
  onKeepLocal: () => void
  onLoadServer: () => void
}) {
  void _onKeepLocal
  void _onLoadServer
  const [runOpen, setRunOpen] = useState(false)
  const [activityOpen, setActivityOpen] = useState(false)
  const [historyOpen, setHistoryOpen] = useState(false)
  const controlsRef = useRef<HTMLDivElement>(null)
  const [compareIds, setCompareIds] = useState<string[]>([])
  const activeCount = tasks.filter((item) =>
    ["pending", "running"].includes(item.status),
  ).length
  const compared = useMemo(
    () =>
      compareIds
        .map((id) => selectedNode?.runHistory?.find((item) => item.id === id))
        .filter(Boolean) as FreeNodeRunRecord[],
    [compareIds, selectedNode?.runHistory],
  )
  const differences = useMemo(
    () => compared.length === 2 ? compareCanvasHistory(compared[0], compared[1]) : [],
    [compared],
  )

  useEffect(() => {
    if (!runOpen && !activityOpen && !historyOpen) return
    const closeFromOutside = (event: PointerEvent) => {
      if (controlsRef.current?.contains(event.target as Node)) return
      setRunOpen(false)
      setActivityOpen(false)
      setHistoryOpen(false)
    }
    const closeFromKeyboard = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return
      setRunOpen(false)
      setActivityOpen(false)
      setHistoryOpen(false)
    }
    document.addEventListener("pointerdown", closeFromOutside, true)
    document.addEventListener("keydown", closeFromKeyboard)
    return () => {
      document.removeEventListener("pointerdown", closeFromOutside, true)
      document.removeEventListener("keydown", closeFromKeyboard)
    }
  }, [activityOpen, historyOpen, runOpen])

  return (
    <div ref={controlsRef} className={CANVAS_P0_CONTROLS_CLASSNAME}>
      {/*
        Save status is a compact indicator only. Conflict resolution lives in the
        top-center CanvasConflictBanner — not in this toolbar or the bottom dock.
      */}
      <div
        className={cn(
          "glass-soft flex min-h-10 items-center gap-2 rounded-xl border px-3 text-[10px] shadow-[var(--shadow-elevated)]",
          saveStatus === "conflict"
            ? "border-warning/40 text-warning"
            : saveStatus === "failed"
              ? "border-destructive/35 text-destructive"
              : "border-border/80 text-muted-foreground",
        )}
        title={
          saveStatus === "conflict"
            ? "版本冲突：请使用画布顶部的横幅选择保留本地或加载服务器"
            : undefined
        }
      >
        {saveStatus === "saving" ? (
          <Clock3 className="size-3 animate-pulse" />
        ) : saveStatus === "saved" ? (
          <Check className="size-3 text-emerald-400" />
        ) : (
          <CloudAlert
            className={cn(
              "size-3.5",
              saveStatus === "conflict" || saveStatus === "failed"
                ? "text-amber-400"
                : "text-muted-foreground",
            )}
          />
        )}
        <span>{saveStatusLabel(saveStatus)}</span>
        {saveStatus === "failed" && (
          <button type="button" className="rounded px-1 text-primary transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary" onClick={onRetrySave}>
            重试
          </button>
        )}
      </div>
      <div className="glass-soft flex items-center gap-0.5 rounded-xl border border-border/80 p-1 shadow-[var(--shadow-elevated)]">
        <button
          type="button"
          title="撤销（Ctrl/Cmd+Z）"
          disabled={!canUndo}
          onClick={onUndo}
          className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:pointer-events-none disabled:opacity-30"
        >
          <Undo2 className="size-3.5" />
        </button>
        <button
          type="button"
          title="重做（Ctrl/Cmd+Shift+Z）"
          disabled={!canRedo}
          onClick={onRedo}
          className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:pointer-events-none disabled:opacity-30"
        >
          <Redo2 className="size-3.5" />
        </button>
        <span className="mx-1 h-5 w-px bg-border/70" />
        {selectedNode && (
          <button
            type="button"
            onClick={onToggleLock}
            title={selectedNode.locked ? "解锁节点" : "锁定节点"}
            className={cn(
              "flex h-8 items-center gap-1 rounded-lg px-2 text-[10px] transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
              selectedNode.locked ? "text-primary" : "text-muted-foreground",
            )}
          >
            {selectedNode.locked ? <Lock className="size-3.5" /> : <Unlock className="size-3.5" />}
            {selectedNode.locked ? "已锁" : "锁定"}
          </button>
        )}
        <div className="relative">
          <button
            type="button"
            onClick={() => {
              setActivityOpen(false)
              setHistoryOpen(false)
              setRunOpen((value) => !value)
            }}
            className="flex h-8 items-center gap-1 rounded-lg bg-primary px-2.5 text-[10px] font-semibold text-primary-foreground shadow-sm transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-1 focus-visible:ring-offset-card"
          >
            <Play className="size-3.5 fill-current" />
            运行
            <ChevronDown className="size-3" />
          </button>
          {runOpen && (
            <div className="animate-spawn-pop glass-deep absolute right-0 top-10 w-44 rounded-xl border border-border/80 p-1.5 shadow-[var(--shadow-elevated)]">
              <RunAction label="运行全部节点" onClick={() => { setRunOpen(false); onRunAll() }} />
              <RunAction label="运行当前及下游" disabled={!selectedNode} onClick={() => { setRunOpen(false); onRunDownstream() }} />
              <RunAction label={`运行已选节点${selectedCount ? `（${selectedCount}）` : ""}`} disabled={!selectedCount} onClick={() => { setRunOpen(false); onRunSelected() }} />
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={() => {
            setRunOpen(false)
            setHistoryOpen(false)
            setActivityOpen((value) => !value)
          }}
          title={
            activityConnection === "offline"
              ? "运行队列（离线）"
              : paused
                ? "运行队列（已暂停提交）"
                : "运行队列"
          }
          className="relative flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <ListVideo className="size-3.5" />
          {activeCount > 0 && <span className="absolute right-0.5 top-0.5 flex size-3.5 items-center justify-center rounded-full bg-primary text-[8px] font-bold text-primary-foreground">{activeCount}</span>}
        </button>
        <button
          type="button"
          onClick={() => {
            setRunOpen(false)
            setActivityOpen(false)
            setHistoryOpen((value) => !value)
            onRefreshVersions()
          }}
          title="版本与生成历史"
          className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <History className="size-3.5" />
        </button>
      </div>

      {activityOpen && (
        <FloatingPanel title="运行队列" onClose={() => setActivityOpen(false)}>
          <div className="mb-2 flex items-center gap-2">
            <Button size="sm" variant="secondary" onClick={onTogglePause}>
              {paused ? <Play className="size-3" /> : <Pause className="size-3" />}
              {paused ? "恢复提交" : "暂停提交"}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => onCancelTask()}>
              <CircleStop className="size-3" />取消可取消任务
            </Button>
          </div>
          {activityConnection === "offline" && (
            <p className="mb-2 rounded-md border border-warning/25 bg-warning/10 px-2 py-1.5 text-[9px] text-warning">
              当前离线，展示最近一次服务器活动；恢复网络后会自动同步。
            </p>
          )}
          {!activityLoaded && activityConnection === "online" ? (
            <p className="py-5 text-center text-[10px] text-muted-foreground">正在加载服务器活动…</p>
          ) : tasks.length === 0 ? (
            <p className="py-5 text-center text-[10px] text-muted-foreground">暂无运行记录</p>
          ) : (
            <div className="max-h-64 space-y-1 overflow-y-auto">
              {tasks.map((item) => (
                <div key={item.id} className="rounded-md bg-muted px-2 py-1.5">
                  <div className="flex items-center gap-2">
                  <span className={cn("size-1.5 rounded-full", item.status === "running" ? "animate-pulse bg-warning" : item.status === "success" || item.status === "cached" ? "bg-success" : item.status === "failed" ? "bg-destructive" : "bg-muted-foreground/40")} />
                  <span className="min-w-0 flex-1 truncate text-[10px]">{taskTitles[item.node_id] || item.node_id}</span>
                  <span className="text-[9px] text-muted-foreground">{canvasTaskStatusLabel(item)}</span>
                  {item.cancellable && <button type="button" title="取消任务" onClick={() => onCancelTask(item.id)}><X className="size-3 text-muted-foreground" /></button>}
                  {item.retryable && <button type="button" className="text-[9px] text-primary" onClick={() => onRetryTask(item.id)}>重试</button>}
                  </div>
                  {item.status === "running" && item.progress != null && (
                    <div className="mt-1 h-0.5 overflow-hidden rounded bg-border">
                      <div className="h-full bg-primary transition-[width]" style={{ width: `${Math.max(0, Math.min(100, item.progress))}%` }} />
                    </div>
                  )}
                  {(item.provider || item.model || item.config_version) && (
                    <p className="mt-1 truncate text-[8px] text-muted-foreground/80">
                      {item.provider || "默认渠道"} · {item.model || "默认模型"} · 配置 v{item.config_version || 0}
                    </p>
                  )}
                  {(item.user_message || item.error) && <p className="mt-1 line-clamp-2 text-[9px] text-red-300">{canvasTaskFailureText(item)}</p>}
                  {canvasTaskFailureHint(item) && <p className="mt-0.5 truncate text-[8px] text-muted-foreground">{canvasTaskFailureHint(item)}</p>}
                </div>
              ))}
            </div>
          )}
          <p className="mt-2 text-[9px] leading-relaxed text-muted-foreground">暂停仅阻止提交新批次。取消运行中任务后，平台会阻止结果写回；只有渠道确认时才会标记为物理取消。</p>
        </FloatingPanel>
      )}

      {historyOpen && (
        <FloatingPanel title="版本与生成历史" onClose={() => setHistoryOpen(false)}>
          {selectedNode?.runHistory?.length ? (
            <>
              <p className="mb-1.5 text-[9px] uppercase tracking-wider text-muted-foreground">{selectedNode.title} · 生成历史</p>
              <div className="max-h-40 space-y-1 overflow-y-auto">
                {selectedNode.runHistory.map((record) => (
                  <div key={record.id} className="flex items-center gap-1.5 rounded-md bg-muted p-1.5">
                    <input type="checkbox" aria-label="选择比较" checked={compareIds.includes(record.id)} onChange={() => setCompareIds((ids) => ids.includes(record.id) ? ids.filter((id) => id !== record.id) : ids.length < 2 ? [...ids, record.id] : [ids[1], record.id])} />
                    <span className="min-w-0 flex-1 truncate text-[9px]">{new Date(record.createdAt).toLocaleString()} · {record.model || record.provider || "默认配置"}</span>
                    {record.status === "success" && <button type="button" className="text-[9px] text-primary" onClick={() => onRestoreRun(record)}>恢复结果</button>}
                    {record.taskId && <button type="button" className="text-[9px] text-foreground/70" onClick={() => onRerunFromHistory(record)}>按此配置重跑</button>}
                  </div>
                ))}
              </div>
              {compared.length === 2 && <><div className="mt-2 grid grid-cols-2 gap-1.5">{compared.map((record) => <HistoryCompareCard key={record.id} record={record} />)}</div><div className="mt-2 rounded-md border border-border bg-muted p-2 text-[9px]"><p className="mb-1 font-medium text-foreground">输入差异</p>{differences.length ? differences.map((item) => <p key={item.key} className="truncate text-muted-foreground">{item.label}：{formatDifference(item.before)} → {formatDifference(item.after)}</p>) : <p className="text-muted-foreground">影响生成的字段没有变化</p>}</div></>}
            </>
          ) : (
            <p className="py-2 text-[10px] text-muted-foreground">选择节点后可查看生成历史</p>
          )}
          <div className="my-3 h-px bg-border" />
          <p className="mb-1.5 text-[9px] uppercase tracking-wider text-muted-foreground">画布版本</p>
          <div className="max-h-40 space-y-1 overflow-y-auto">
            {versions.map((version) => (
              <div key={version.version} className="flex items-center gap-2 rounded-md bg-muted px-2 py-1.5 text-[9px]">
                <Clock3 className="size-3 text-muted-foreground" />
                <span className="min-w-0 flex-1">v{version.version} · {version.node_count} 节点 · {new Date(version.created_at).toLocaleString()}</span>
                {version.is_head ? <span className="text-primary">当前</span> : <button type="button" className="text-primary" onClick={() => onRestoreVersion(version.version)}><RotateCcw className="size-3" /></button>}
              </div>
            ))}
          </div>
        </FloatingPanel>
      )}
    </div>
  )
}

function saveStatusLabel(status: CanvasPersistenceStatus) {
  return {
    unsaved: "未保存",
    saving: "保存中…",
    saved: "已保存",
    failed: "保存失败",
    conflict: "版本冲突",
  }[status]
}

/** Top-of-canvas resolution UI for revision conflicts (not bottom dock). */
export function CanvasConflictBanner({
  onKeepLocal,
  onLoadServer,
}: {
  onKeepLocal: () => void
  onLoadServer: () => void
}) {
  return (
    <div
      role="alertdialog"
      aria-modal="false"
      aria-label="画布版本冲突"
      className="pointer-events-auto absolute left-1/2 top-16 z-[92] w-[min(28rem,calc(100vw-1.5rem))] -translate-x-1/2"
    >
      <div className="glass-deep rounded-xl border border-warning/40 bg-card text-card-foreground px-4 py-3 shadow-2xl shadow-black/45">
        <div className="flex items-start gap-3">
          <CloudAlert className="mt-0.5 size-4 shrink-0 text-warning" />
          <div className="min-w-0 flex-1">
            <p className="text-[12px] font-semibold text-foreground">
              画布存在版本冲突
            </p>
            <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
              服务器上的画布已更新。请选择保留你的本地修改，或加载服务器版本（将放弃本地冲突草稿）。
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button
                type="button"
                size="sm"
                onClick={onKeepLocal}
                className="h-8"
              >
                保留本地
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={onLoadServer}
                className="h-8"
              >
                加载服务器
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

function RunAction({ label, disabled, onClick }: { label: string; disabled?: boolean; onClick: () => void }) {
  return <button type="button" disabled={disabled} onClick={onClick} className="block w-full rounded-lg px-2.5 py-2 text-left text-[10px] text-foreground transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:pointer-events-none disabled:opacity-35">{label}</button>
}

function FloatingPanel({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return <div className="animate-spawn-pop glass-deep absolute right-0 top-12 w-[calc(100vw-1rem)] max-w-80 rounded-xl border border-border/80 p-3 shadow-[var(--shadow-elevated)]"><div className="mb-2 flex items-center justify-between"><h3 className="text-[11px] font-semibold">{title}</h3><button type="button" aria-label={`关闭${title}`} title="关闭" onClick={onClose} className="flex size-7 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"><X className="size-3.5" /></button></div>{children}</div>
}

function HistoryCompareCard({ record }: { record: FreeNodeRunRecord }) {
  const [previewFailed, setPreviewFailed] = useState(false)
  const variant = record.variants?.find((item) => item.id === record.selectedVariantId) || record.variants?.[0]
  const rawUrl = variant?.remoteUrl || variant?.previewUrl || variant?.outputUri || record.remoteUrl || record.outputUri
  const url = rawUrl ? (rawUrl.startsWith("http") || rawUrl.startsWith("/") ? rawUrl : mediaUriUrl(rawUrl)) : null
  const kind = variant?.previewKind || record.previewKind
  const request = record.snapshot?.request || {}
  const prompt = String(request.prompt || request.content || "")
  return <div className="min-w-0 rounded-md border border-border p-2 text-[9px] text-muted-foreground">{previewFailed ? <p className="mb-1.5 rounded bg-warning/10 p-1.5 text-warning">历史资产已删除或不可访问，运行参数仍可查看和重用。</p> : url && kind === "video" ? <video src={url} className="mb-1.5 aspect-video w-full rounded object-cover" muted preload="metadata" onError={() => setPreviewFailed(true)} /> : url && kind === "audio" ? <audio src={url} className="mb-1.5 h-7 w-full" controls preload="metadata" onError={() => setPreviewFailed(true)} /> : url ? <img src={url} alt="历史生成结果" className="mb-1.5 aspect-square w-full rounded object-cover" onError={() => setPreviewFailed(true)} /> : record.content ? <p className="mb-1.5 line-clamp-4 rounded bg-muted p-1.5 text-foreground/80">{record.content}</p> : null}<p className="truncate font-medium text-foreground">{record.model || "默认模型"}</p><p>{record.status === "success" ? "成功" : "失败"} · 配置 v{record.configVersion || 0}</p>{record.durationMs != null && <p>{(record.durationMs / 1000).toFixed(1)} 秒{record.costCny != null ? ` · ¥${record.costCny.toFixed(3)}` : ""}</p>}{prompt && <p className="line-clamp-3 text-foreground/70">{prompt}</p>}<p className="line-clamp-2">{record.message || "无说明"}</p></div>
}

function formatDifference(value: unknown): string {
  if (value == null || value === "") return "未设置"
  if (typeof value === "string") return value
  return JSON.stringify(value)
}

export function CanvasExecutionConfirm({ estimate, onCancel, onConfirm }: { estimate: CanvasEstimate; onCancel: () => void; onConfirm: () => void }) {
  const timeValue = estimate.seconds == null ? `${estimate.known_seconds ? `已知约 ${Math.ceil(estimate.known_seconds)} 秒 + ` : ""}${estimate.unknown_time_nodes} 个未知` : `约 ${Math.ceil(estimate.seconds)} 秒`
  const costValue = estimate.cost_cny == null ? `${estimate.known_cost_cny ? `已知约 ¥${estimate.known_cost_cny.toFixed(2)} + ` : ""}${estimate.unknown_cost_nodes} 个未知` : `约 ¥${estimate.cost_cny.toFixed(2)}`
  return <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"><div role="dialog" aria-modal="true" aria-label="确认批量运行" className="glass-deep w-full max-w-sm rounded-xl border border-border p-5 shadow-2xl"><h2 className="text-sm font-semibold">确认运行 {estimate.node_count} 个节点</h2><div className="mt-4 grid grid-cols-2 gap-2"><EstimateCell label="预计时间上限" value={timeValue} /><EstimateCell label="预计费用上限" value={costValue} /></div><p className="mt-3 text-[10px] leading-relaxed text-muted-foreground">这是未扣除缓存命中的上限估算，来自管理员配置的渠道费率与典型耗时；实际账单和完成时间以模型平台为准。节点将按依赖顺序串行执行。</p><div className="mt-5 flex justify-end gap-2"><Button variant="ghost" onClick={onCancel}>取消</Button><Button onClick={onConfirm}><Play className="size-3.5" />加入运行队列</Button></div></div></div>
}

function EstimateCell({ label, value }: { label: string; value: string }) {
  return <div className="rounded-lg border border-border bg-muted p-3"><p className="text-[9px] text-muted-foreground">{label}</p><p className="mt-1 text-[11px] font-medium">{value}</p></div>
}
