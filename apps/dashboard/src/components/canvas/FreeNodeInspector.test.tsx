import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

import type { CanvasP0Node } from "@/lib/canvasP0"

import { FreeNodeInspector } from "./FreeNodeInspector"

const processingChannels = [
  {
    id: "local",
    label: "本地处理",
    capabilities: ["remove_background", "outpaint", "upscale", "inpaint"],
    configured: true,
    available: true,
  },
  {
    id: "runninghub",
    label: "RunningHub",
    capabilities: ["outpaint", "upscale", "inpaint"],
    configured: true,
    available: true,
  },
]

function renderInspector(node: Partial<CanvasP0Node>) {
  const completeNode: CanvasP0Node = {
    id: "processing-node",
    kind: "outpaint",
    title: "扩图",
    x: 0,
    y: 0,
    prompt: "",
    status: "idle",
    ...node,
  }
  return renderToStaticMarkup(
    <FreeNodeInspector
      node={completeNode}
      x={0}
      y={0}
      processingChannels={processingChannels}
      onChange={vi.fn()}
      onRun={vi.fn()}
      onClose={vi.fn()}
    />,
  )
}

describe("FreeNodeInspector processing providers", () => {
  it("removes the redundant inspector header and title editor", () => {
    const html = renderInspector({ title: "商品主图" })

    expect(html).toContain('aria-label="商品主图 配置"')
    expect(html).not.toContain("<header")
    expect(html).not.toContain("关闭配置")
    expect(html).not.toContain("节点名称")
    expect(html).not.toContain("自定义名称")
  })

  it("shows local-only outpaint fill parameters for local processing", () => {
    const html = renderInspector({
      provider: "local",
      operationConfig: { expand_pixels: 256, fill_mode: "blur" },
    })

    expect(html).toContain("本地处理")
    expect(html).toContain("四周 256px")
    expect(html).toContain("模糊扩边")
    expect(html).not.toContain("textarea")
    expect(html).not.toContain("描述希望 RunningHub")
  })

  it("keeps RunningHub processing configuration compact and parameter-only", () => {
    const html = renderInspector({
      kind: "inpaint",
      title: "局部重绘",
      provider: "runninghub",
      prompt: "把杯子改成蓝色",
      operationConfig: { repair_radius: 48 },
    })

    expect(html).toContain("RunningHub")
    expect(html).toContain("Alpha 遮罩")
    expect(html).not.toContain("把杯子改成蓝色")
    expect(html).not.toContain("textarea")
    expect(html).not.toContain("描述希望 RunningHub")
    expect(html).not.toContain("修复半径 48")
  })

  it("blocks a persisted RunningHub choice when that operation is unavailable", () => {
    const html = renderInspector({
      kind: "remove_background",
      title: "抠图",
      provider: "runninghub",
    })

    expect(html).toContain("RunningHub · 未配置")
    expect(html).toContain("RunningHub 尚未配置此处理工作流")
    expect(html).toContain("disabled=\"\"")
  })
})

describe("FreeNodeInspector professional video capabilities", () => {
  it("configures script breakdown without requiring an Agent", () => {
    const html = renderInspector({
      kind: "script_breakdown",
      title: "脚本拆解",
      prompt: "第一场",
      content: '{"scenes":[]}',
      operationConfig: { target_duration_sec: 30, max_scenes: 8 },
    })

    expect(html).toContain("第一场")
    expect(html).not.toContain("{&quot;scenes&quot;:[]}")
    expect(html).toContain("30 秒")
    expect(html).toContain("最多 8 场")
    expect(html).toContain('aria-label="运行专业节点"')
  })

  it("exposes measured QA requirements", () => {
    const html = renderInspector({
      kind: "media_qa",
      title: "媒体质检",
      operationConfig: {
        expected_aspect_ratio: "9:16",
        require_audio: true,
        min_duration_sec: 4,
        max_duration_sec: 60,
      },
    })

    expect(html).toContain("质检会读取真实时长、画幅、编码和音轨")
    expect(html).toContain("9:16")
    expect(html).toContain("必须有音轨")
    expect(html).toContain("≥ 4s")
    expect(html).toContain("≤ 60s")
  })

  it("states the safe project-download publish boundary", () => {
    const html = renderInspector({
      kind: "publish_video",
      title: "发布交付",
      operationConfig: { target: "project_download" },
    })

    expect(html).toContain("已通过的媒体质检")
    expect(html).toContain("项目内下载")
    expect(html).not.toContain("抖音")
  })
})
