import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

import type { CanvasP0Node } from "@/lib/canvasP0"

import { FreeNodeInspector, TextNodeAiAssistant } from "./FreeNodeInspector"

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

function renderInspector(
  node: Partial<CanvasP0Node>,
  extras: { upstreamText?: string } = {},
) {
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
      upstreamText={extras.upstreamText}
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

  it("lists MiniMax voices when MiniMax TTS is selected", () => {
    const html = renderInspector({
      kind: "tts",
      title: "配音",
      provider: "minimax",
      voice: "female-shaonv",
      prompt: "旁白文案",
    })

    expect(html).toContain("MiniMax")
    expect(html).toContain("少女")
    expect(html).toContain('aria-label="渠道商"')
    expect(html).toContain('aria-label="音色"')
  })

  it("shows wired text as the TTS copy when the node has no local prompt", () => {
    const html = renderInspector(
      {
        kind: "tts",
        title: "配音",
        prompt: "",
      },
      { upstreamText: "旁白文案" },
    )

    expect(html).toContain("旁白文案")
    expect(html).toContain('aria-label="发送生成请求"')
  })
})

describe("TextNodeAiAssistant", () => {
  const node: CanvasP0Node = {
    id: "text-1",
    kind: "text",
    title: "文案",
    x: 0,
    y: 0,
    prompt: "",
    content: "",
    status: "idle",
  }
  const llmChannels = [
    {
      id: "newapi",
      label: "NewAPI",
      protocol: "openai_compatible",
      capabilities: ["text"],
      configured: true,
      available: true,
      model: "gpt-4.1-mini",
      models: ["gpt-4.1-mini", "gpt-4.1"],
      is_default: true,
    },
    {
      id: "deepseek",
      label: "DeepSeek",
      protocol: "openai_compatible",
      capabilities: ["text"],
      configured: true,
      available: true,
      model: "deepseek-chat",
      models: ["deepseek-chat", "deepseek-reasoner"],
      is_default: false,
    },
  ]

  it("exposes attachment upload and LLM model selection", () => {
    const html = renderToStaticMarkup(
      <TextNodeAiAssistant
        node={node}
        jobId="job-1"
        llmChannels={llmChannels}
        llmSelection={{ provider: "newapi", model: "gpt-4.1-mini" }}
        x={0}
        y={0}
        onChange={vi.fn()}
      />,
    )

    expect(html).toContain('aria-label="AI 填写文本"')
    expect(html).toContain("data-free-inspector")
    expect(html).toContain("描述你想生成的文本内容...")
    expect(html).toContain('aria-label="添加文本附件"')
    expect(html).toContain("data-text-node-attachments")
    expect(html).toContain('aria-label="生成渠道与模型"')
    expect(html).toContain("NewAPI / gpt-4.1-mini")
    expect(html).toContain('aria-label="生成文本"')
  })
})
