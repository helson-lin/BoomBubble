import { describe, expect, it } from "vitest"

import { buildCanvasNodeRunRequest } from "@/lib/canvasExecution"
import { createImportedMediaNode } from "@/lib/freeCanvas"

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
})
