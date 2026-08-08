import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

import type { FreeNode, FreeNodeKind } from "@/lib/freeCanvas"

import { FreeNodeCard } from "./FreeNodeCard"

function renderNode(kind: FreeNodeKind, extra: Partial<FreeNode> = {}) {
  const node: FreeNode = {
    id: `node-${kind}`,
    kind,
    title: kind,
    x: 0,
    y: 0,
    prompt: "",
    status: "idle",
    ...extra,
  }
  const noop = vi.fn()
  return renderToStaticMarkup(
    <FreeNodeCard
      node={node}
      selected={false}
      onSelect={noop}
      onDragStart={noop}
      onDelete={noop}
      onRename={noop}
    />,
  )
}

describe("FreeNodeCard empty states", () => {
  it("exposes a keyboard-selectable node entry point", () => {
    const html = renderNode("gen_image", { title: "商品主图" })
    expect(html).toContain('role="group"')
    expect(html).toContain('tabindex="0"')
    expect(html).toContain('aria-label="商品主图节点，按 Enter 打开配置"')
  })

  it.each([
    ["subtitle", "等待生成字幕"],
    ["bgm", "等待添加 BGM"],
    ["timeline", "等待合成视频"],
  ] as const)("renders a semantic %s placeholder", (kind, expected) => {
    const html = renderNode(kind)
    expect(html).toContain(expected)
    expect(html).not.toContain("待生成图片")
  })

  it.each([
    "remove_background",
    "outpaint",
    "upscale",
    "inpaint",
  ] as const)("labels the %s node as image processing", (kind) => {
    const html = renderNode(kind)
    expect(html).toContain("等待处理图片")
    expect(html).not.toContain("待生成图片")
  })

  it("renders generated subtitle content instead of an image placeholder", () => {
    const html = renderNode("subtitle", { content: "00:00:01 你好，世界" })
    expect(html).toContain("00:00:01 你好，世界")
    expect(html).not.toContain("待生成图片")
  })
})
