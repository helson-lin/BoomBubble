import type { FreeNode } from "@/lib/freeCanvas"

export type CanvasTaskStatus =
  | "pending"
  | "running"
  | "success"
  | "cached"
  | "skipped"
  | "failed"
  | "cancelled"

export type CanvasCancellationMode = "logical" | "physical" | null

export type CanvasTaskActivity = {
  id: string
  source: string
  node_id: string
  kind: string
  batch_id: string | null
  batch_sequence: number
  run_scope: string
  status: CanvasTaskStatus
  progress: number | null
  stage: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  cancel_requested_at: string | null
  cancellation_mode: CanvasCancellationMode
  cancellable: boolean
  retryable: boolean
  retry_of_task_id: string | null
  error: string | null
  error_code?: string | null
  error_category?: string | null
  user_message?: string | null
  provider_request_id?: string | null
  input_fingerprint?: string | null
  provider?: string | null
  model?: string | null
  config_version?: number
  input_snapshot?: Record<string, unknown>
  duration_ms?: number | null
  cost_cny?: number | null
  output?: Record<string, unknown>
  attempts: Array<{
    attempt_no: number
    status: string
    worker_id?: string | null
    started_at?: string | null
    finished_at?: string | null
    error?: string | null
  }>
}

export type CanvasTaskConnection = "online" | "offline"

export type CanvasTaskActivityState = {
  tasks: CanvasTaskActivity[]
  connection: CanvasTaskConnection
  loaded: boolean
  lastSyncedAt: number | null
}

const TERMINAL = new Set<CanvasTaskStatus>([
  "success",
  "cached",
  "skipped",
  "failed",
  "cancelled",
])

export function isCanvasTaskActive(task: CanvasTaskActivity): boolean {
  return task.status === "pending" || task.status === "running"
}

export function isCanvasTaskTerminal(task: CanvasTaskActivity): boolean {
  return TERMINAL.has(task.status)
}

export function canvasTaskFailureText(task: CanvasTaskActivity): string {
  return task.user_message || task.error || "运行失败，请稍后重试"
}

export function canvasTaskFailureHint(task: CanvasTaskActivity): string | null {
  if (!task.error_code) return null
  const request = task.provider_request_id ? ` · Request ID ${task.provider_request_id}` : ""
  return `${task.error_code}${request}`
}

/**
 * Activity polling is deliberately independent from the parent JobStatus.
 * Pausing the run toolbar only blocks new submissions; server work keeps polling.
 */
export function canvasTaskPollDelay(
  tasks: CanvasTaskActivity[],
  options: { online: boolean; visible: boolean },
): number | null {
  if (!options.online || !options.visible) return null
  return tasks.some(isCanvasTaskActive) ? 1_000 : 5_000
}

export function reconcileCanvasTasks(
  previous: CanvasTaskActivityState,
  tasks: CanvasTaskActivity[],
  now = Date.now(),
): CanvasTaskActivityState {
  const byId = new Map(previous.tasks.map((task) => [task.id, task]))
  for (const task of tasks) byId.set(task.id, task)
  const next = [...byId.values()].sort((a, b) => {
    const sequence = a.batch_sequence - b.batch_sequence
    if (a.batch_id && a.batch_id === b.batch_id && sequence !== 0) return sequence
    return Date.parse(b.created_at) - Date.parse(a.created_at)
  })
  return {
    tasks: next,
    connection: "online",
    loaded: true,
    lastSyncedAt: now,
  }
}

function taskCreatedAt(task: CanvasTaskActivity): number {
  const timestamp = Date.parse(task.created_at)
  return Number.isFinite(timestamp) ? timestamp : 0
}

function completedNodePatch(
  task: CanvasTaskActivity,
): Partial<FreeNode> | null {
  const patch = task.output?.node_patch
  if (!patch || typeof patch !== "object" || Array.isArray(patch)) return null
  const patchId = String((patch as { id?: unknown }).id || "")
  if (patchId && patchId !== task.node_id) return null
  return patch as Partial<FreeNode>
}

function hasMediaResult(node: FreeNode): boolean {
  return Boolean(
    (node.artifactIds && node.artifactIds.length > 0) ||
      node.previewUrl ||
      node.outputUri ||
      node.remoteUrl ||
      node.variants?.some(
        (variant) =>
          variant.artifactId ||
          variant.previewUrl ||
          variant.outputUri ||
          variant.remoteUrl,
      ),
  )
}

/**
 * Some task payloads use sparse runtime patches and serialize absent media
 * fields as null/[]. Do not let that representation erase a result that is
 * already rendered on the node; a later authoritative graph refresh can
 * still replace it when it contains a real result.
 */
function preserveExistingMediaResultPatch(
  node: FreeNode,
  patch: Partial<FreeNode>,
): Partial<FreeNode> {
  if (!hasMediaResult(node)) return patch
  const next = { ...patch } as Record<string, unknown>
  for (const key of ["previewUrl", "outputUri", "remoteUrl", "artifactId"]) {
    const value = next[key]
    if (value === null || value === undefined || value === "") delete next[key]
  }
  if (Array.isArray(next.artifactIds) && next.artifactIds.length === 0) {
    delete next.artifactIds
  }
  if (Array.isArray(next.variants) && next.variants.length === 0) {
    delete next.variants
  }
  if (next.previewKind === null || next.previewKind === undefined) {
    delete next.previewKind
  }
  return next as Partial<FreeNode>
}

/**
 * Keep the canvas node's visible runtime state aligned with durable server
 * tasks. The task result is a second completion source when graph refresh is
 * delayed or a stale local runtime snapshot would otherwise keep a node busy.
 */
export function reconcileCanvasNodeTaskStates(
  nodes: FreeNode[],
  tasks: CanvasTaskActivity[],
): FreeNode[] {
  const latestByNode = new Map<string, CanvasTaskActivity>()
  for (const task of tasks) {
    const previous = latestByNode.get(task.node_id)
    if (!previous || taskCreatedAt(task) > taskCreatedAt(previous)) {
      latestByNode.set(task.node_id, task)
    }
  }

  return nodes.map((node) => {
    const task = latestByNode.get(node.id)
    if (!task) return node
    if (task.status === "pending") {
      return { ...node, status: "idle", message: "等待服务器派发…" }
    }
    if (task.status === "running") {
      return {
        ...node,
        status: "running",
        message: task.stage
          ? `${task.stage}${task.progress == null ? "" : ` ${task.progress}%`}`
          : "服务器正在运行…",
      }
    }
    if (task.status === "success" || task.status === "cached") {
      const patch = completedNodePatch(task)
      const safePatch = patch
        ? preserveExistingMediaResultPatch(node, patch)
        : null
      return {
        ...node,
        ...safePatch,
        status: "success",
        message:
          (typeof safePatch?.message === "string" && safePatch.message) ||
          (task.status === "cached" ? "已使用缓存结果" : "生成完成"),
      }
    }
    if (task.status === "failed") {
      return { ...node, status: "failed", message: task.error || "任务失败" }
    }
    if (
      (task.status === "cancelled" || task.status === "skipped") &&
      node.status === "running"
    ) {
      return {
        ...node,
        status: "idle",
        message:
          task.status === "cancelled"
            ? "任务已取消，结果不会写回"
            : "任务已跳过",
      }
    }
    return node
  })
}

export function markCanvasTasksOffline(
  previous: CanvasTaskActivityState,
): CanvasTaskActivityState {
  return { ...previous, connection: "offline" }
}

export function canvasCancellationMessage(task: CanvasTaskActivity): string {
  if (task.cancellation_mode === "physical") {
    return "任务已取消，平台已确认停止模型处理"
  }
  if (task.status === "cancelled") {
    return "任务已在平台侧取消；模型渠道可能仍会完成处理，但结果不会写回画布"
  }
  return "取消请求已提交，平台将阻止任务结果写回画布"
}

export function canvasRetryMessage(): string {
  return "已创建新的重试任务，原任务记录保持不变"
}

export function canSubmitCanvasTasks(options: {
  online: boolean
  paused: boolean
}): boolean {
  return options.online && !options.paused
}

export function canvasTaskStatusLabel(task: CanvasTaskActivity): string {
  if (task.status === "running" && task.stage) {
    const progress = task.progress == null ? "" : ` ${Math.round(task.progress)}%`
    return `${task.stage}${progress}`
  }
  return {
    pending: "等待运行",
    running: "运行中",
    success: "已完成",
    cached: "已缓存",
    skipped: "已跳过",
    failed: "失败",
    cancelled: "已取消",
  }[task.status]
}

export function createCanvasClientRequestId(prefix = "canvas"): string {
  const id = globalThis.crypto?.randomUUID?.()
  return `${prefix}:${id || `${Date.now()}-${Math.random().toString(36).slice(2)}`}`
}
