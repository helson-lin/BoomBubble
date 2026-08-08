import { afterEach, describe, expect, it, vi } from "vitest"

import {
  compareCanvasHistory,
  rerunCanvasHistory,
  restoreCanvasHistoryResult,
} from "@/lib/canvasHistory"
import type { FreeNodeRunRecord } from "@/lib/canvasP0"

function run(overrides: Partial<FreeNodeRunRecord>): FreeNodeRunRecord {
  return {
    id: "run",
    createdAt: "2026-08-08T00:00:00Z",
    status: "success",
    inputFingerprint: "fingerprint",
    provider: "minimax",
    model: "image-01",
    configVersion: 1,
    snapshot: { request: { prompt: "旧提示", aspect_ratio: "1:1" } },
    ...overrides,
  }
}

describe("compareCanvasHistory", () => {
  afterEach(() => vi.unstubAllGlobals())

  it("reports only execution-affecting fields that changed", () => {
    const differences = compareCanvasHistory(
      run({}),
      run({
        model: "image-02",
        configVersion: 2,
        snapshot: { request: { prompt: "新提示", aspect_ratio: "1:1" } },
      }),
    )

    expect(differences.map((item) => item.key)).toEqual([
      "model",
      "configVersion",
      "prompt",
    ])
  })

  it("restores without a generation payload and reruns with an idempotency key", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ ok: true, node_patch: { content: "历史正文" } }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ id: "new-task", status: "pending" }),
      })
    vi.stubGlobal("fetch", fetchMock)

    await restoreCanvasHistoryResult("job-1", "task-1")
    await rerunCanvasHistory("job-1", "task-1", "history-request-1")

    expect(fetchMock.mock.calls[0][0]).toContain("/task-1/restore")
    expect(fetchMock.mock.calls[1][0]).toContain("/task-1/rerun")
    expect(fetchMock.mock.calls[1][1].body).toContain("history-request-1")
  })
})
