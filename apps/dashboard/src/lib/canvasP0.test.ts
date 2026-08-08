import { describe, expect, it } from "vitest"

import { CANVAS_P0_CONTROLS_CLASSNAME, executionOrder } from "@/lib/canvasP0"
import type { FreeGraph, FreeNodeKind } from "@/lib/freeCanvas"

function graph(): FreeGraph {
  const kinds: FreeNodeKind[] = ["text", "gen_image", "gen_video", "tts"]
  return {
    nodes: kinds.map((kind, index) => ({
      id: `node-${index + 1}`,
      kind,
      title: kind,
      prompt: kind === "text" ? "正文" : "提示词",
      content: kind === "text" ? "正文" : undefined,
      x: index * 200,
      y: 0,
      status: "idle",
    })),
    edges: [
      { id: "e1", from: "node-1", to: "node-2" },
      { id: "e2", from: "node-2", to: "node-3" },
    ],
  }
}

describe("manual canvas execution scopes", () => {
  it("orders all four manually-created node kinds without Agent state", () => {
    const order = executionOrder(graph(), "all").nodeIds
    expect(new Set(order)).toEqual(new Set(["node-1", "node-2", "node-3", "node-4"]))
    expect(order.indexOf("node-1")).toBeLessThan(order.indexOf("node-2"))
    expect(order.indexOf("node-2")).toBeLessThan(order.indexOf("node-3"))
  })

  it("supports selected and downstream scopes independently", () => {
    expect(executionOrder(graph(), "selected", ["node-4"]).nodeIds).toEqual(["node-4"])
    expect(executionOrder(graph(), "downstream", ["node-1"]).nodeIds).toEqual([
      "node-1",
      "node-2",
      "node-3",
    ])
  })
})

describe("canvas control accessibility", () => {
  it("keeps task and history controls above and clear of the Agent dock", () => {
    expect(CANVAS_P0_CONTROLS_CLASSNAME).toContain("top-14 z-40")
    expect(CANVAS_P0_CONTROLS_CLASSNAME).toContain("lg:right-[24rem]")
  })
})
