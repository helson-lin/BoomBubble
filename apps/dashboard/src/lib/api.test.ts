import { afterEach, describe, expect, it, vi } from "vitest"

import {
  apiErrorMessageFromText,
  bindAgentSessionSkill,
  browserMediaUrl,
  buildAgentMessagePayload,
  createCreativeSkill,
  emptyCreativeSkillManifest,
  listCreativeSkills,
  streamAgentMessage,
  unbindAgentSessionSkill,
} from "@/lib/api"

afterEach(() => {
  vi.unstubAllGlobals()
})

describe("browserMediaUrl", () => {
  it("keeps public HTTPS and same-origin URLs intact", () => {
    expect(
      browserMediaUrl(
        "https://cdn.example.com/jobs/d9/v1/free/fn.jpg",
      ),
    ).toBe("https://cdn.example.com/jobs/d9/v1/free/fn.jpg")
    expect(
      browserMediaUrl(
        "https://cdn.example.com/jobs/d9/v1/free/fn-2.jpg",
      ),
    ).toBe(
      "https://cdn.example.com/jobs/d9/v1/free/fn-2.jpg",
    )
    expect(browserMediaUrl("/api/v1/media?uri=jobs%2Ffn.jpg")).toBe(
      "/api/v1/media?uri=jobs%2Ffn.jpg",
    )
  })

  it("proxies object-storage URIs the browser cannot load", () => {
    expect(
      browserMediaUrl(
        "s3://boombubble/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn_l9k2iik_a25d7912b52b.jpg",
      ),
    ).toBe(
      "/api/v1/media?uri=s3%3A%2F%2Fboombubble%2Fjobs%2Fd9a50574-b085-4a44-82e6-e5cf20cb5f2a%2Fv1%2Ffree%2Ffn_l9k2iik_a25d7912b52b.jpg",
    )
    expect(browserMediaUrl("file:///data/storage/fn.jpg")).toBe(
      "/api/v1/media?uri=file%3A%2F%2F%2Fdata%2Fstorage%2Ffn.jpg",
    )
    expect(
      browserMediaUrl(
        "https://oss.helson-lin.cn/jobs/d9/v4/free/fn.jpg?preview_retry=2",
      ),
    ).toBe(
      "/api/v1/media?uri=https%3A%2F%2Foss.helson-lin.cn%2Fjobs%2Fd9%2Fv4%2Ffree%2Ffn.jpg%3Fpreview_retry%3D2",
    )
  })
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

  it("prefers Skill binding issue messages over generic envelope text", () => {
    expect(
      apiErrorMessageFromText(
        JSON.stringify({
          detail: {
            code: "skill_binding_invalid",
            message: "Creative Skill 当前无法绑定",
            issues: [
              {
                level: "error",
                code: "cover_required",
                path: "cover_asset_id",
                message: "必须设置一张封面图后才能校验通过并发布",
              },
            ],
          },
        }),
        "请求失败",
      ),
    ).toBe("必须设置一张封面图后才能校验通过并发布")
  })

  it("preserves machine-readable conflict codes", () => {
    expect(
      apiErrorMessageFromText(
        JSON.stringify({
          detail: {
            code: "canvas_revision_conflict",
            expected: 3,
            current: 4,
          },
        }),
        "409 Conflict",
      ),
    ).toBe("canvas_revision_conflict")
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

describe("Creative Skill registry API", () => {
  it("lists and creates private skills with strict manifest payload", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).startsWith("/api/v1/skills?") || url === "/api/v1/skills") {
        if (init?.method === "POST") {
          return new Response(
            JSON.stringify({
              id: "skill-new",
              name: "测试",
              description: "",
              status: "draft",
              visibility: "private",
              current_version: 0,
              draft_revision: 1,
              reference_asset_count: 0,
              created_at: "2026-08-10T00:00:00Z",
              updated_at: "2026-08-10T00:00:00Z",
              draft_manifest: emptyCreativeSkillManifest("测试"),
              versions: [],
            }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          )
        }
        return new Response(JSON.stringify({ skills: [], total: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      }
      return new Response("{}", { status: 404 })
    })
    vi.stubGlobal("fetch", fetchMock)

    const listed = await listCreativeSkills({ q: "广告", status: "active" })
    expect(listed.total).toBe(0)
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/skills?q=%E5%B9%BF%E5%91%8A&status=active",
      expect.any(Object),
    )

    const created = await createCreativeSkill({
      manifest: emptyCreativeSkillManifest("测试"),
    })
    expect(created.id).toBe("skill-new")
    expect(created.draft_manifest.schema_version).toBe(1)
    expect(created.draft_manifest.allowed_node_kinds).toContain("gen_image")
  })
})
