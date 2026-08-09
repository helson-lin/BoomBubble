import { afterEach, describe, expect, it, vi } from "vitest"

import {
  apiErrorMessageFromText,
  bindAgentSessionSkill,
  buildAgentMessagePayload,
  streamAgentMessage,
  unbindAgentSessionSkill,
} from "@/lib/api"

afterEach(() => {
  vi.unstubAllGlobals()
})

describe("apiErrorMessageFromText", () => {
  it("shows FastAPI detail as readable upload copy", () => {
    expect(
      apiErrorMessageFromText(
        '{"detail":"file too large: IMG_2501.png"}',
        "上传失败",
      ),
    ).toBe("文件过大：IMG_2501.png")
  })

  it("flattens validation details instead of showing JSON", () => {
    expect(
      apiErrorMessageFromText(
        '{"detail":[{"loc":["body","files"],"msg":"至少上传一个文件"}]}',
        "请求失败",
      ),
    ).toBe("至少上传一个文件")
  })

  it("keeps plain-text server messages", () => {
    expect(apiErrorMessageFromText("服务暂时不可用", "请求失败")).toBe(
      "服务暂时不可用",
    )
  })
})

describe("buildAgentMessagePayload", () => {
  it("sends explicit execution scope and a structured approval", () => {
    expect(
      buildAgentMessagePayload("批准执行", "session-1", undefined, {
        executionMode: "execute",
        clientRequestId: "request-1",
        approval: {
          approval_id: "approval-1",
          decision: "approve",
        },
      }),
    ).toMatchObject({
      message: "批准执行",
      session_id: "session-1",
      execution_mode: "execute",
      client_request_id: "request-1",
      approval: {
        approval_id: "approval-1",
        decision: "approve",
      },
    })
  })

  it("defaults legacy calls to analyze instead of guessing authorization", () => {
    expect(buildAgentMessagePayload("生成图片", null).execution_mode).toBe(
      "analyze",
    )
  })
})

describe("streamAgentMessage", () => {
  it("does not resolve on terminal event until the SSE body closes", async () => {
    vi.stubGlobal("window", globalThis)
    let streamController!: ReadableStreamDefaultController<Uint8Array>
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        streamController = controller
      },
    })
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(body, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        }),
      ),
    )
    const events: string[] = []
    let settled = false
    const streamPromise = streamAgentMessage(
      "job-1",
      "继续",
      "session-1",
      (event) => events.push(event.type),
      undefined,
      { firstEventTimeoutMs: 1000, idleTimeoutMs: 1000 },
    ).then(() => {
      settled = true
    })

    streamController.enqueue(
      new TextEncoder().encode(
        'data: {"type":"done","status":"complete","persisted":true}\n\n',
      ),
    )
    await new Promise((resolve) => setTimeout(resolve, 0))

    expect(events).toEqual(["done"])
    expect(settled).toBe(false)

    streamController.close()
    await streamPromise
    expect(settled).toBe(true)
  })
})

describe("Agent session Skill binding", () => {
  it("serializes a fixed-version binding selection and unbind request", async () => {
    const fetchMock = vi.fn(async () =>
      new Response('{"binding":null}', {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    )
    vi.stubGlobal("fetch", fetchMock)

    await bindAgentSessionSkill("job-1", "session-1", "skill-1")
    await unbindAgentSessionSkill("job-1", "session-1")

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/v1/video-jobs/job-1/agent-sessions/session-1/skill",
      expect.objectContaining({
        method: "PUT",
        body: JSON.stringify({ skill_id: "skill-1" }),
      }),
    )
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/v1/video-jobs/job-1/agent-sessions/session-1/skill",
      expect.objectContaining({ method: "DELETE" }),
    )
  })
})
