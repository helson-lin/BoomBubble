import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

import type { FreeNode } from "@/lib/freeCanvas"

import { NodeGenerationOverlay } from "./NodeGenerationOverlay"

function renderOverlay(extra: Partial<FreeNode> = {}) {
  const node: FreeNode = {
    id: "node-image",
    kind: "gen_image",
    title: "产品图",
    x: 12,
    y: 24,
    prompt: "产品摄影",
    status: "idle",
    ...extra,
  }
  return renderToStaticMarkup(
    <NodeGenerationOverlay node={node} onOpenConfig={vi.fn()} />,
  )
}

describe("NodeGenerationOverlay", () => {
  it("does not cover an idle or completed preview", () => {
    expect(
      renderOverlay({
        status: "idle",
        previewUrl: "/api/v1/media/result.png",
      }),
    ).toBe("")
    expect(
      renderOverlay({
        status: "success",
        previewUrl: "/api/v1/media/result.png",
      }),
    ).toBe("")
  })

  it("shows the studio generation overlay while the first image is running", () => {
    const html = renderOverlay({ status: "running" })
    expect(html).toContain('role="status"')
    expect(html).toContain("正在生成图片")
    expect(html).toContain("media-load-overlay")
  })

  it("covers an existing preview while an image node is regenerating", () => {
    const html = renderOverlay({
      status: "running",
      previewUrl: "/api/v1/media/result.png",
      previewKind: "image",
    })
    expect(html).toContain('role="status"')
    expect(html).toContain("正在生成图片")
    expect(html).toContain("media-load-overlay")
  })

  it("keeps the failure overlay instead of the generation overlay", () => {
    const html = renderOverlay({
      status: "failed",
      previewUrl: "/api/v1/media/result.png",
      message: "生成服务未返回结果",
    })
    expect(html).toContain('role="alert"')
    expect(html).toContain("生成失败")
    expect(html).not.toContain("正在生成图片")
    expect(html).not.toContain("media-load-overlay")
  })
})
