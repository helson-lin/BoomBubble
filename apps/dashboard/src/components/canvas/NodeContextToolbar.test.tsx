import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

import type { FreeNode, FreeNodeKind } from "@/lib/freeCanvas"

import { NodeContextToolbar } from "./NodeContextToolbar"

function renderToolbar(kind: FreeNodeKind, busy = false) {
  const node: FreeNode = {
    id: `node-${kind}`,
    kind,
    title: "素材节点",
    x: 100,
    y: 120,
    prompt: "",
  }
  return renderToStaticMarkup(
    <NodeContextToolbar
      node={node}
      busyAction={busy ? "extract_keyframes" : null}
      onAction={vi.fn()}
    />,
  )
}

describe("NodeContextToolbar", () => {
  it("shows image processing tools above image nodes", () => {
    const html = renderToolbar("image_asset")
    for (const label of ["抠图", "扩图", "超分", "局部重绘"]) {
      expect(html).toContain(`aria-label="${label}"`)
      expect(html).toContain(`>${label}</span>`)
    }
    expect(html).toContain("rounded-full")
    expect(html).toContain("glass-deep")
    expect(html).toContain("text-popover-foreground")
    expect(html).not.toContain("bg-foreground")
  })

  it("shows editing tools above video nodes", () => {
    const html = renderToolbar("video_asset")
    for (const label of ["提取关键帧", "剪辑成片"]) {
      expect(html).toContain(`aria-label="${label}"`)
    }
    expect(html).not.toContain('aria-label="字幕"')
    expect(html).not.toContain('aria-label="BGM"')
  })

  it("does not add manual tools to Agent task nodes", () => {
    expect(renderToolbar("task")).toBe("")
  })

  it("announces and disables the keyframe action while extracting", () => {
    const html = renderToolbar("video_asset", true)
    expect(html).toContain('aria-label="正在提取关键帧"')
    expect(html).toContain("disabled")
  })
})
