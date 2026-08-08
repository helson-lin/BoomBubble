import type { CanvasTaskActivity } from "@/lib/canvasTasks"
import type { FreeNodeRunRecord } from "@/lib/canvasP0"

export type CanvasHistoryDifference = {
  key: string
  label: string
  before: unknown
  after: unknown
}

const COMPARED_FIELDS = [
  ["provider", "渠道"],
  ["model", "模型"],
  ["configVersion", "配置版本"],
  ["prompt", "提示词"],
  ["content", "正文"],
  ["aspect_ratio", "画幅"],
  ["image_size", "图片尺寸"],
  ["duration_sec", "时长"],
  ["video_resolution", "视频分辨率"],
  ["video_mode", "视频模式"],
  ["voice", "音色"],
] as const

function comparisonValue(record: FreeNodeRunRecord, key: string): unknown {
  if (key === "provider") return record.provider ?? record.snapshot?.provider?.name
  if (key === "model") return record.model ?? record.snapshot?.provider?.model
  if (key === "configVersion") {
    return record.configVersion ?? record.snapshot?.provider?.config_version ?? 0
  }
  if (key === "content") return record.snapshot?.request?.content ?? record.content
  return record.snapshot?.request?.[key]
}

export function compareCanvasHistory(
  before: FreeNodeRunRecord,
  after: FreeNodeRunRecord,
): CanvasHistoryDifference[] {
  return COMPARED_FIELDS.flatMap(([key, label]) => {
    const left = comparisonValue(before, key)
    const right = comparisonValue(after, key)
    return JSON.stringify(left ?? null) === JSON.stringify(right ?? null)
      ? []
      : [{ key, label, before: left ?? null, after: right ?? null }]
  })
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    const detail = payload?.detail
    throw new Error(typeof detail === "string" ? detail : "历史操作失败")
  }
  return response.json() as Promise<T>
}

export function restoreCanvasHistoryResult(jobId: string, taskId: string) {
  return request<{
    ok: true
    job_id: string
    task_id: string
    node_patch: Record<string, unknown>
  }>(`/api/v1/video-jobs/${jobId}/canvas-tasks/${taskId}/restore`, {
    method: "POST",
    body: JSON.stringify({}),
  })
}

export function rerunCanvasHistory(
  jobId: string,
  taskId: string,
  clientRequestId: string,
) {
  return request<CanvasTaskActivity>(
    `/api/v1/video-jobs/${jobId}/canvas-tasks/${taskId}/rerun`,
    {
      method: "POST",
      body: JSON.stringify({ client_request_id: clientRequestId }),
    },
  )
}
