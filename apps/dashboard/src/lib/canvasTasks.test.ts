import { describe, expect, it } from "vitest"

import {
  canvasCancellationMessage,
  canvasRetryMessage,
  canvasTaskPollDelay,
  canvasTaskStatusLabel,
  canSubmitCanvasTasks,
  markCanvasTasksOffline,
  reconcileCanvasNodeTaskStates,
  reconcileCanvasTasks,
  type CanvasTaskActivity,
  type CanvasTaskActivityState,
} from "./canvasTasks"
import type { FreeNode } from "./freeCanvas"

function task(
  id: string,
  status: CanvasTaskActivity["status"],
  extra: Partial<CanvasTaskActivity> = {},
): CanvasTaskActivity {
  return {
    id,
    source: "manual",
    node_id: `node-${id}`,
    kind: "gen_image",
    batch_id: "batch-1",
    batch_sequence: Number(id),
    run_scope: "selected",
    status,
    progress: null,
    stage: null,
    created_at: `2026-08-07T00:00:0${id}Z`,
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

const initial: CanvasTaskActivityState = {
  tasks: [],
  connection: "online",
  loaded: false,
  lastSyncedAt: null,
}

function imageNode(status: FreeNode["status"] = "idle"): FreeNode {
  return {
    id: "node-1",
    kind: "gen_image",
    title: "产品图",
    x: 0,
    y: 0,
    prompt: "产品摄影",
    status,
  }
}

describe("canvas task activity", () => {
  it("restores unfinished server tasks in FIFO batch order", () => {
    const state = reconcileCanvasTasks(initial, [
      task("2", "running"),
      task("1", "pending"),
    ], 42)
    expect(state.tasks.map((item) => item.id)).toEqual(["1", "2"])
    expect(state.lastSyncedAt).toBe(42)
  })

  it("polls active tasks regardless of a READY parent job", () => {
    // JobStatus is intentionally not an input to this pure policy.
    expect(canvasTaskPollDelay([task("1", "running")], { online: true, visible: true })).toBe(1_000)
    expect(canvasTaskPollDelay([], { online: true, visible: true })).toBe(5_000)
  })

  it("keeps polling server work when submission pause is active", () => {
    // Queue pause is intentionally not an input: it cannot suspend dispatched work.
    expect(canvasTaskPollDelay([task("1", "pending")], { online: true, visible: true })).toBe(1_000)
    expect(canSubmitCanvasTasks({ online: true, paused: true })).toBe(false)
    expect(canSubmitCanvasTasks({ online: true, paused: false })).toBe(true)
  })

  it("stops network polling offline while preserving visible activity", () => {
    const loaded = reconcileCanvasTasks(initial, [task("1", "running")])
    const offline = markCanvasTasksOffline(loaded)
    expect(offline.tasks).toHaveLength(1)
    expect(offline.connection).toBe("offline")
    expect(canvasTaskPollDelay(offline.tasks, { online: false, visible: true })).toBeNull()
  })

  it("shows stage and progress restored by the server", () => {
    expect(canvasTaskStatusLabel(task("1", "running", { stage: "生成视频", progress: 36 }))).toBe("生成视频 36%")
  })

  it("does not claim logical cancellation stopped the provider", () => {
    const logical = task("1", "cancelled", { cancellation_mode: "logical" })
    const physical = task("2", "cancelled", { cancellation_mode: "physical" })
    expect(canvasCancellationMessage(logical)).toContain("结果不会写回画布")
    expect(canvasCancellationMessage(logical)).not.toContain("停止模型处理")
    expect(canvasCancellationMessage(physical)).toContain("已确认停止模型处理")
    expect(canvasRetryMessage()).toContain("原任务记录保持不变")
  })

  it("converts object-storage preview URIs before the canvas card loads them", () => {
    const [node] = reconcileCanvasNodeTaskStates(
      [imageNode("running")],
      [
        task("1", "success", {
          output: {
            node_patch: {
              id: "node-1",
              status: "success",
              artifactIds: ["artifact-1"],
              outputUri:
                "s3://boombubble/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn_l9k2iik_a25d7912b52b.jpg",
              previewUrl:
                "s3://boombubble/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn_l9k2iik_a25d7912b52b.jpg",
              previewKind: "image",
              variants: [
                {
                  id: "v1",
                  outputUri:
                    "s3://boombubble/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn_l9k2iik_a25d7912b52b.jpg",
                },
              ],
            },
          },
        }),
      ],
    )

    expect(node).toMatchObject({
      status: "success",
      artifactIds: ["artifact-1"],
      outputUri:
        "s3://boombubble/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn_l9k2iik_a25d7912b52b.jpg",
      previewUrl:
        "/api/v1/media?uri=s3%3A%2F%2Fboombubble%2Fjobs%2Fd9a50574-b085-4a44-82e6-e5cf20cb5f2a%2Fv1%2Ffree%2Ffn_l9k2iik_a25d7912b52b.jpg",
      previewKind: "image",
    })
    expect(node.variants?.[0].previewUrl).toBe(
      "/api/v1/media?uri=s3%3A%2F%2Fboombubble%2Fjobs%2Fd9a50574-b085-4a44-82e6-e5cf20cb5f2a%2Fv1%2Ffree%2Ffn_l9k2iik_a25d7912b52b.jpg",
    )
  })

  it("closes a stale image loading state from the completed task result", () => {
    const [node] = reconcileCanvasNodeTaskStates(
      [imageNode("running")],
      [
        task("1", "success", {
          output: {
            node_patch: {
              id: "node-1",
              status: "success",
              artifactIds: ["artifact-1"],
              previewUrl: "/api/v1/video-jobs/job-1/artifacts/artifact-1/content",
              previewKind: "image",
            },
          },
        }),
      ],
    )

    expect(node).toMatchObject({
      status: "success",
      artifactIds: ["artifact-1"],
      previewUrl: "/api/v1/video-jobs/job-1/artifacts/artifact-1/content",
      previewKind: "image",
    })
  })

  it("does not clear an existing image result with an empty success patch", () => {
    const existing = {
      ...imageNode("running"),
      artifactIds: ["artifact-existing"],
      previewUrl: "/artifact-existing.png",
      previewKind: "image" as const,
    }
    const [node] = reconcileCanvasNodeTaskStates(
      [existing],
      [
        task("1", "success", {
          output: {
            node_patch: {
              id: "node-1",
              status: "success",
              artifactIds: [],
              previewUrl: null,
              outputUri: null,
              remoteUrl: null,
              previewKind: null,
            },
          },
        }),
      ],
    )

    expect(node).toMatchObject({
      status: "success",
      artifactIds: ["artifact-existing"],
      previewUrl: "/artifact-existing.png",
      previewKind: "image",
    })
  })

  it.each(["pending", "running"] as const)(
    "keeps an unfinished %s image task unfinished",
    (status) => {
      const [node] = reconcileCanvasNodeTaskStates(
        [imageNode("running")],
        [task("1", status)],
      )

      expect(node.status).toBe("running")
      expect(node.status).not.toBe("success")
    },
  )

  it("covers an existing image result while a pending rerun waits to start", () => {
    const existing = {
      ...imageNode("success"),
      previewUrl: "/artifact-existing.png",
      previewKind: "image" as const,
    }
    const [node] = reconcileCanvasNodeTaskStates(
      [existing],
      [task("1", "pending")],
    )

    expect(node).toMatchObject({
      status: "running",
      previewUrl: "/artifact-existing.png",
      previewKind: "image",
      message: "等待服务器派发…",
    })
  })

  it("does not misclassify a skipped waiting task as completed", () => {
    const [node] = reconcileCanvasNodeTaskStates(
      [imageNode("running")],
      [task("1", "skipped")],
    )

    expect(node.status).toBe("idle")
    expect(node.message).toBe("任务已跳过")
  })
})
