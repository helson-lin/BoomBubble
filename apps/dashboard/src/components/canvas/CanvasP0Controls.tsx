import { useMemo, useState } from "react"
import {
  ChevronDown,
  CircleStop,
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
  CanvasQueueItem,
  FreeNodeRunRecord,
} from "@/lib/canvasP0"
import { cn } from "@/lib/utils"

export function CanvasP0Controls({
  canUndo,
  canRedo,
  selectedNode,
  selectedCount,
  queue,
  paused,
  versions,
  onUndo,
  onRedo,
  onRunAll,
  onRunDownstream,
  onRunSelected,
  onTogglePause,
  onCancelQueued,
  onToggleLock,
  onRestoreRun,
  onRestoreVersion,
  onRefreshVersions,
}: {
  canUndo: boolean
  canRedo: boolean
  selectedNode?: CanvasP0Node
  selectedCount: number
  queue: CanvasQueueItem[]
  paused: boolean
  versions: CanvasGraphVersion[]
  onUndo: () => void
  onRedo: () => void
  onRunAll: () => void
  onRunDownstream: () => void
  onRunSelected: () => void
  onTogglePause: () => void
  onCancelQueued: (nodeId?: string) => void
  onToggleLock: () => void
  onRestoreRun: (record: FreeNodeRunRecord) => void
  onRestoreVersion: (version: number) => void
  onRefreshVersions: () => void
}) {
  const [runOpen, setRunOpen] = useState(false)
  const [activityOpen, setActivityOpen] = useState(false)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [compareIds, setCompareIds] = useState<string[]>([])
  const activeCount = queue.filter((item) =>
    ["queued", "running"].includes(item.status),
  ).length
  const compared = useMemo(
    () =>
      compareIds
        .map((id) => selectedNode?.runHistory?.find((item) => item.id === id))
        .filter(Boolean) as FreeNodeRunRecord[],
    [compareIds, selectedNode?.runHistory],
  )

  return (
    <div className="absolute right-2 top-14 z-30 flex items-start gap-2 sm:right-4 sm:top-4">
      <div className="glass-deep flex items-center gap-0.5 rounded-lg border border-white/12 p-1 shadow-xl shadow-black/25">
        <button
          type="button"
          title="撤销（Ctrl/Cmd+Z）"
          disabled={!canUndo}
          onClick={onUndo}
          className="flex size-8 items-center justify-center rounded-md text-muted-foreground transition hover:bg-white/10 hover:text-foreground disabled:opacity-30"
        >
          <Undo2 className="size-3.5" />
        </button>
        <button
          type="button"
          title="重做（Ctrl/Cmd+Shift+Z）"
          disabled={!canRedo}
          onClick={onRedo}
          className="flex size-8 items-center justify-center rounded-md text-muted-foreground transition hover:bg-white/10 hover:text-foreground disabled:opacity-30"
        >
          <Redo2 className="size-3.5" />
        </button>
        <span className="mx-1 h-4 w-px bg-white/10" />
        {selectedNode && (
          <button
            type="button"
            onClick={onToggleLock}
            title={selectedNode.locked ? "解锁节点" : "锁定节点"}
            className={cn(
              "flex h-8 items-center gap-1 rounded-md px-2 text-[10px] transition hover:bg-white/10",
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
            onClick={() => setRunOpen((value) => !value)}
            className="flex h-8 items-center gap-1 rounded-md bg-primary px-2.5 text-[10px] font-semibold text-primary-foreground transition hover:brightness-105"
          >
            <Play className="size-3.5 fill-current" />
            运行
            <ChevronDown className="size-3" />
          </button>
          {runOpen && (
            <div className="glass-deep absolute right-0 top-10 w-44 rounded-lg border border-white/12 p-1.5 shadow-2xl">
              <RunAction label="运行全部节点" onClick={() => { setRunOpen(false); onRunAll() }} />
              <RunAction label="运行当前及下游" disabled={!selectedNode} onClick={() => { setRunOpen(false); onRunDownstream() }} />
              <RunAction label={`运行已选节点${selectedCount ? `（${selectedCount}）` : ""}`} disabled={!selectedCount} onClick={() => { setRunOpen(false); onRunSelected() }} />
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={() => setActivityOpen((value) => !value)}
          title="运行队列"
          className="relative flex size-8 items-center justify-center rounded-md text-muted-foreground transition hover:bg-white/10 hover:text-foreground"
        >
          <ListVideo className="size-3.5" />
          {activeCount > 0 && <span className="absolute right-0.5 top-0.5 flex size-3.5 items-center justify-center rounded-full bg-primary text-[8px] font-bold text-primary-foreground">{activeCount}</span>}
        </button>
        <button
          type="button"
          onClick={() => { setHistoryOpen((value) => !value); onRefreshVersions() }}
          title="版本与生成历史"
          className="flex size-8 items-center justify-center rounded-md text-muted-foreground transition hover:bg-white/10 hover:text-foreground"
        >
          <History className="size-3.5" />
        </button>
      </div>

      {activityOpen && (
        <FloatingPanel title="运行队列" onClose={() => setActivityOpen(false)}>
          <div className="mb-2 flex items-center gap-2">
            <Button size="sm" variant="secondary" onClick={onTogglePause}>
              {paused ? <Play className="size-3" /> : <Pause className="size-3" />}
              {paused ? "继续队列" : "暂停队列"}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => onCancelQueued()}>
              <CircleStop className="size-3" />取消待运行
            </Button>
          </div>
          {queue.length === 0 ? (
            <p className="py-5 text-center text-[10px] text-muted-foreground">暂无运行记录</p>
          ) : (
            <div className="max-h-64 space-y-1 overflow-y-auto">
              {queue.map((item, index) => (
                <div key={`${item.nodeId}-${index}`} className="flex items-center gap-2 rounded-md bg-white/[0.04] px-2 py-1.5">
                  <span className={cn("size-1.5 rounded-full", item.status === "running" ? "animate-pulse bg-amber-400" : item.status === "success" || item.status === "cached" ? "bg-emerald-400" : item.status === "failed" ? "bg-red-400" : "bg-white/30")} />
                  <span className="min-w-0 flex-1 truncate text-[10px]">{item.title}</span>
                  <span className="text-[9px] text-muted-foreground">{queueStatus(item.status)}</span>
                  {item.status === "queued" && <button type="button" title="取消该项" onClick={() => onCancelQueued(item.nodeId)}><X className="size-3 text-muted-foreground" /></button>}
                </div>
              ))}
            </div>
          )}
          <p className="mt-2 text-[9px] leading-relaxed text-muted-foreground">运行中任务由第三方模型处理，暂停或取消只影响尚未派发的项目。</p>
        </FloatingPanel>
      )}

      {historyOpen && (
        <FloatingPanel title="版本与生成历史" onClose={() => setHistoryOpen(false)}>
          {selectedNode?.runHistory?.length ? (
            <>
              <p className="mb-1.5 text-[9px] uppercase tracking-wider text-muted-foreground">{selectedNode.title} · 生成历史</p>
              <div className="max-h-40 space-y-1 overflow-y-auto">
                {selectedNode.runHistory.map((record) => (
                  <div key={record.id} className="flex items-center gap-1.5 rounded-md bg-white/[0.04] p-1.5">
                    <input type="checkbox" aria-label="选择比较" checked={compareIds.includes(record.id)} onChange={() => setCompareIds((ids) => ids.includes(record.id) ? ids.filter((id) => id !== record.id) : ids.length < 2 ? [...ids, record.id] : [ids[1], record.id])} />
                    <span className="min-w-0 flex-1 truncate text-[9px]">{new Date(record.createdAt).toLocaleString()} · {record.model || record.provider || "默认配置"}</span>
                    {record.status === "success" && <button type="button" className="text-[9px] text-primary" onClick={() => onRestoreRun(record)}>恢复结果</button>}
                  </div>
                ))}
              </div>
              {compared.length === 2 && <div className="mt-2 grid grid-cols-2 gap-1.5">{compared.map((record) => <HistoryCompareCard key={record.id} record={record} />)}</div>}
            </>
          ) : (
            <p className="py-2 text-[10px] text-muted-foreground">选择节点后可查看生成历史</p>
          )}
          <div className="my-3 h-px bg-white/8" />
          <p className="mb-1.5 text-[9px] uppercase tracking-wider text-muted-foreground">画布版本</p>
          <div className="max-h-40 space-y-1 overflow-y-auto">
            {versions.map((version) => (
              <div key={version.version} className="flex items-center gap-2 rounded-md bg-white/[0.04] px-2 py-1.5 text-[9px]">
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

function RunAction({ label, disabled, onClick }: { label: string; disabled?: boolean; onClick: () => void }) {
  return <button type="button" disabled={disabled} onClick={onClick} className="block w-full rounded-md px-2.5 py-2 text-left text-[10px] text-foreground transition hover:bg-white/8 disabled:opacity-35">{label}</button>
}

function FloatingPanel({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return <div className="glass-deep absolute right-0 top-12 w-[calc(100vw-1rem)] max-w-80 rounded-xl border border-white/12 p-3 shadow-2xl shadow-black/35"><div className="mb-2 flex items-center justify-between"><h3 className="text-[11px] font-semibold">{title}</h3><button type="button" onClick={onClose}><X className="size-3.5 text-muted-foreground" /></button></div>{children}</div>
}

function queueStatus(status: CanvasQueueItem["status"]) {
  return { queued: "等待", running: "运行中", success: "完成", failed: "失败", cached: "已缓存", cancelled: "已取消" }[status]
}

function HistoryCompareCard({ record }: { record: FreeNodeRunRecord }) {
  const variant = record.variants?.find((item) => item.id === record.selectedVariantId) || record.variants?.[0]
  const rawUrl = variant?.remoteUrl || variant?.previewUrl || variant?.outputUri || record.remoteUrl || record.outputUri
  const url = rawUrl ? (rawUrl.startsWith("http") || rawUrl.startsWith("/") ? rawUrl : mediaUriUrl(rawUrl)) : null
  const kind = variant?.previewKind || record.previewKind
  const snapshotPrompt = record.snapshot?.prompt || record.snapshot?.content || record.content
  return <div className="min-w-0 rounded-md border border-white/10 p-2 text-[9px] text-muted-foreground">{url && kind === "video" ? <video src={url} className="mb-1.5 aspect-video w-full rounded object-cover" muted preload="metadata" /> : url && kind === "audio" ? <audio src={url} className="mb-1.5 h-7 w-full" controls preload="metadata" /> : url ? <img src={url} alt="历史生成结果" className="mb-1.5 aspect-square w-full rounded object-cover" /> : record.content ? <p className="mb-1.5 line-clamp-4 rounded bg-black/20 p-1.5 text-foreground/80">{record.content}</p> : null}<p className="truncate font-medium text-foreground">{record.model || "默认模型"}{record.configVersion ? ` · 配置 v${record.configVersion}` : ""}</p>{snapshotPrompt && <p className="mt-1 line-clamp-3 text-foreground/70">输入：{snapshotPrompt}</p>}<p>{record.status === "success" ? "成功" : "失败"}</p><p className="line-clamp-2">{record.message || "无说明"}</p></div>
}

export function CanvasExecutionConfirm({ estimate, onCancel, onConfirm }: { estimate: CanvasEstimate; onCancel: () => void; onConfirm: () => void }) {
  const timeValue = estimate.seconds == null ? `${estimate.known_seconds ? `已知约 ${Math.ceil(estimate.known_seconds)} 秒 + ` : ""}${estimate.unknown_time_nodes} 个未知` : `约 ${Math.ceil(estimate.seconds)} 秒`
  const costValue = estimate.cost_cny == null ? `${estimate.known_cost_cny ? `已知约 ¥${estimate.known_cost_cny.toFixed(2)} + ` : ""}${estimate.unknown_cost_nodes} 个未知` : `约 ¥${estimate.cost_cny.toFixed(2)}`
  return <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"><div role="dialog" aria-modal="true" aria-label="确认批量运行" className="glass-deep w-full max-w-sm rounded-2xl border border-white/12 p-5 shadow-2xl"><h2 className="text-sm font-semibold">确认运行 {estimate.node_count} 个节点</h2><div className="mt-4 grid grid-cols-2 gap-2"><EstimateCell label="预计时间上限" value={timeValue} /><EstimateCell label="预计费用上限" value={costValue} /></div><p className="mt-3 text-[10px] leading-relaxed text-muted-foreground">这是未扣除缓存命中的上限估算，来自管理员配置的渠道费率与典型耗时；实际账单和完成时间以模型平台为准。节点将按依赖顺序串行执行。</p><div className="mt-5 flex justify-end gap-2"><Button variant="ghost" onClick={onCancel}>取消</Button><Button onClick={onConfirm}><Play className="size-3.5" />加入运行队列</Button></div></div></div>
}

function EstimateCell({ label, value }: { label: string; value: string }) {
  return <div className="rounded-lg border border-white/10 bg-white/[0.04] p-3"><p className="text-[9px] text-muted-foreground">{label}</p><p className="mt-1 text-[11px] font-medium">{value}</p></div>
}
