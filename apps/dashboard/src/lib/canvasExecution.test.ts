import { describe, expect, it } from "vitest"

import { buildCanvasNodeRunRequest } from "@/lib/canvasExecution"
import { createFreeNode, createImportedMediaNode } from "@/lib/freeCanvas"

describe("buildCanvasNodeRunRequest", () => {
  it("refuses to execute uploaded source media", () => {
    const node = createImportedMediaNode(
      {
        uri: "file:///uploads/source.png",
        url: "/api/v1/media/source.png",
        kind: "image",
        name: "source.png",
      },
      { x: 0, y: 0 },
    )

    expect(() =>
      buildCanvasNodeRunRequest({ node, graph: {} }),
    ).toThrow("素材节点仅作为输入或输出，不能直接运行")
  })

  it("passes the selected material-processing provider to the API", () => {
    const node = createFreeNode("upscale", { x: 0, y: 0 })
    node.provider = "runninghub"

    const request = buildCanvasNodeRunRequest({ node, graph: {} })

    expect(request.provider).toBe("runninghub")
    expect(request.operation_config).toEqual({ scale_factor: 2 })
  })

  it("runs professional nodes locally and preserves script content", () => {
    const script = createFreeNode("script_breakdown", { x: 0, y: 0 })
    script.prompt = "第一场：展示痛点"
    script.content = '{"schema_version":"script-breakdown/v1"}'
    const request = buildCanvasNodeRunRequest({ node: script, graph: {} })

    expect(request).toMatchObject({
      kind: "script_breakdown",
      prompt: "第一场：展示痛点",
      operation_config: { target_duration_sec: 30, max_scenes: 8 },
    })
    expect(request.content).toBeUndefined()
    expect(request.provider).toBeUndefined()
    expect(request.model_provider).toBeUndefined()
    expect(request.aspect_ratio).toBeUndefined()

    for (const kind of [
      "storyboard",
      "media_qa",
      "variant_experiment",
      "publish_video",
    ] as const) {
      const professional = buildCanvasNodeRunRequest({
        node: createFreeNode(kind, { x: 0, y: 0 }),
        graph: {},
      })
      expect(professional.provider).toBeUndefined()
      expect(professional.model_provider).toBeUndefined()
      expect(professional.aspect_ratio).toBeUndefined()
    }
  })
})
