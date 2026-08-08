import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

import { CanvasP0Controls } from "./CanvasP0Controls"
import type { CanvasTaskActivity } from "@/lib/canvasTasks"

function activity(
  status: CanvasTaskActivity["status"],
  extra: Partial<CanvasTaskActivity> = {},
): CanvasTaskActivity {
  return {
    id: "task-1",
    source: "manual",
    node_id: "node-1",
    kind: "gen_video",
    batch_id: "batch-1",
    batch_sequence: 0,
    run_scope: "selected",
    status,
    progress: 36,
    stage: "生成视频",
    created_at: "2026-08-07T00:00:00Z",
    started_at: null,
    finished_at: null,
    cancel_requested_at: null,
    cancellation_mode: null,
    cancellable: status === "pending" || status === "running",
    retryable: status === "failed" || status === "cancelled",
    retry_of_task_id: null,
    error: null,
    attempts: [],
    ...extra,
  }
}

function render(tasks: CanvasTaskActivity[], offline = false) {
  const noop = vi.fn()
  return renderToStaticMarkup(
    <CanvasP0Controls
      canUndo={false}
      canRedo={false}
      selectedCount={0}
      tasks={tasks}
      taskTitles={{ "node-1": "主视频" }}
      activityConnection={offline ? "offline" : "online"}
      activityLoaded
      paused
      versions={[]}
      saveStatus="saved"
      onUndo={noop}
      onRedo={noop}
      onRunAll={noop}
      onRunDownstream={noop}
      onRunSelected={noop}
      onTogglePause={noop}
      onCancelTask={noop}
      onRetryTask={noop}
      onToggleLock={noop}
      onRestoreRun={noop}
      onRerunFromHistory={noop}
      onRestoreVersion={noop}
      onRefreshVersions={noop}
      onRetrySave={noop}
      onKeepLocal={noop}
      onLoadServer={noop}
    />,
  )
}

describe("CanvasP0Controls server activity", () => {
  it("renders the restored active server-task count", () => {
    const html = render([activity("running")])
    expect(html).toContain("运行队列（已暂停提交）")
    expect(html).toContain(">1<")
  })

  it("exposes offline activity state even while the panel is collapsed", () => {
    const html = render([
      activity("failed", {
        progress: 100,
        stage: "生成失败",
        retryable: true,
        error: "渠道暂时不可用",
      }),
    ], true)
    expect(html).toContain("运行队列（离线）")
  })
})
