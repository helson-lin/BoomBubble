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
    <NodeGenerationOverlay
      node={node}
      onOpenConfig={vi.fn()}
      onDelete={vi.fn()}
    />,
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

  it.each([
    "remove_background",
    "outpaint",
    "upscale",
    "inpaint",
  ] as const)("uses the image generation overlay while %s is running", (kind) => {
    const html = renderOverlay({ kind, status: "running" })
    expect(html).toContain('role="status"')
    expect(html).toContain("正在生成图片")
    expect(html).toContain("media-load-overlay")
  })

  it("lets the TTS card own the in-progress plate", () => {
    const html = renderOverlay({
      id: "node-tts",
      kind: "tts",
      title: "配音",
      status: "running",
    })
    expect(html).toBe("")
  })

  it("covers a TTS node with the shared failure overlay", () => {
    const html = renderOverlay({
      id: "node-tts",
      kind: "tts",
      title: "配音",
      status: "failed",
      message: "渠道凭证校验失败",
    })
    expect(html).toContain('role="alert"')
    expect(html).toContain("生成失败")
    expect(html).toContain("渠道凭证校验失败")
    expect(html).not.toContain("media-load-overlay")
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

  it.each([
    "remove_background",
    "outpaint",
    "upscale",
    "inpaint",
  ] as const)("uses the image failure overlay while %s fails", (kind) => {
    const html = renderOverlay({
      kind,
      status: "failed",
      message: "素材处理服务返回错误",
    })
    expect(html).toContain('role="alert"')
    expect(html).toContain("生成失败")
    expect(html).toContain("素材处理服务返回错误")
    expect(html).toContain('aria-label="删除节点"')
    expect(html).not.toContain("图片处理失败")
  })

  it("exposes the specific failure reason through a click-controlled detail panel", () => {
    const detail = "ResourceUnavailable.NotExist: 当前服务未开通，请检查渠道配置"
    const html = renderOverlay({
      status: "failed",
      message: detail,
    })

    expect(html).toContain("渠道服务尚未开通")
    expect(html).toContain(detail)
    expect(html).toContain('aria-label="打开错误详情"')
    expect(html).toContain('aria-expanded="false"')
    expect(html).toContain('aria-controls="node-generation-error-details"')
    expect(html).not.toContain('role="tooltip"')
    expect(html).not.toContain("group-hover/error:opacity-100")
    expect(html).toContain("点击感叹号查看错误详情")
    expect(html).toContain('aria-label="删除节点"')
  })

  it("normalizes multiline errors in the hover detail", () => {
    const html = renderOverlay({
      status: "failed",
      message: "请求失败\nmodel=demo\n原因：参数不兼容",
    })

    expect(html).toContain("请求失败 model=demo 原因：参数不兼容")
  })
})
