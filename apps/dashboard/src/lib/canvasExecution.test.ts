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

  it("runs remaining professional nodes locally", () => {
    for (const kind of [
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
