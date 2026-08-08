import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

import type { FreeNode, FreeNodeKind } from "@/lib/freeCanvas"

import { NodeContextToolbar } from "./NodeContextToolbar"

function renderToolbar(kind: FreeNodeKind) {
  const node: FreeNode = {
    id: `node-${kind}`,
    kind,
    title: "素材节点",
    x: 100,
    y: 120,
    prompt: "",
  }
  return renderToStaticMarkup(
    <NodeContextToolbar node={node} onAction={vi.fn()} />,
  )
}

describe("NodeContextToolbar", () => {
  it("shows image processing tools above image nodes", () => {
    const html = renderToolbar("gen_image")
    for (const label of ["抠图", "扩图", "超分", "局部重绘"]) {
      expect(html).toContain(`aria-label="${label}"`)
    }
  })

  it("shows editing tools above video nodes", () => {
    const html = renderToolbar("gen_video")
    for (const label of ["字幕", "BGM", "剪辑成片"]) {
      expect(html).toContain(`aria-label="${label}"`)
    }
  })

  it("does not add manual tools to Agent task nodes", () => {
    expect(renderToolbar("task")).toBe("")
  })
})
