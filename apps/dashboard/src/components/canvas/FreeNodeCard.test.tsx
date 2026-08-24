import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

import type { FreeNode, FreeNodeKind } from "@/lib/freeCanvas"

import {
  FreeNodeCard,
  imagePreviewRetryUrl,
  nextImagePreviewRetryAttempt,
  NODE_IMAGE_PREVIEW_MAX_RETRIES,
} from "./FreeNodeCard"

describe("NodeImagePreview retry policy", () => {
  it("allows a small number of recovery attempts before showing fallback", () => {
    expect(nextImagePreviewRetryAttempt(0)).toBe(1)
    expect(nextImagePreviewRetryAttempt(NODE_IMAGE_PREVIEW_MAX_RETRIES - 1)).toBe(
      NODE_IMAGE_PREVIEW_MAX_RETRIES,
    )
    expect(nextImagePreviewRetryAttempt(NODE_IMAGE_PREVIEW_MAX_RETRIES)).toBe(
      null,
    )
  })

  it("adds a cache-busting query without changing the stored URL", () => {
    expect(imagePreviewRetryUrl("/api/media/image.png", 0)).toBe(
      "/api/media/image.png",
    )
    expect(imagePreviewRetryUrl("/api/media/image.png", 1)).toBe(
      "/api/media/image.png?preview_retry=1",
    )
    expect(imagePreviewRetryUrl("/api/media/image.png?node=one#preview", 2)).toBe(
      "/api/media/image.png?node=one&preview_retry=2#preview",
    )
  })
})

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
      onWireStart={noop}
      onRename={noop}
      onUploadAudio={noop}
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

  it("renders imported media as an output-only source without config copy", () => {
    const html = renderNode("image_asset", {
      title: "商品原图",
      previewUrl: "/api/v1/media/source.png",
      previewKind: "image",
      outputUri: "file:///uploads/source.png",
      status: "success",
    })

    expect(html).toContain('aria-label="商品原图素材节点，可连接到下游"')
    expect(html).toContain('data-port="out"')
    expect(html).not.toContain('data-port="in"')
    expect(html).not.toContain("打开配置")
    expect(html).toContain('data-canvas-node-image="true"')
    expect(html).not.toContain("media-load-overlay")
    expect(html).not.toContain("chrome-fade-bottom")
  })

  it("never assigns an s3 URI directly to a media element", () => {
    const html = renderNode("gen_image", {
      previewUrl:
        "s3://boombubble/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn_l9k2iik_a25d7912b52b.jpg",
      previewKind: "image",
      status: "success",
    })

    expect(html).toContain(
      "src=\"/api/v1/media?uri=s3%3A%2F%2Fboombubble%2Fjobs%2Fd9a50574-b085-4a44-82e6-e5cf20cb5f2a%2Fv1%2Ffree%2Ffn_l9k2iik_a25d7912b52b.jpg\"",
    )
    expect(html).not.toContain("src=\"s3://")
  })

  it("does not show configured video duration before real metadata loads", () => {
    const html = renderNode("gen_video", {
      previewUrl: "/api/v1/media/result.mp4",
      previewKind: "video",
      durationSec: 10,
      status: "success",
    })

    expect(html).not.toContain("10s")
    expect(html).not.toContain("实际时长")
  })

  it.each([
    ["subtitle", "等待生成字幕"],
    ["bgm", "等待添加 BGM"],
  ] as const)("renders a semantic %s placeholder", (kind, expected) => {
    const html = renderNode(kind)
    expect(html).toContain(expected)
    expect(html).not.toContain("等待画面")
  })

  it("renders a compact entry point for the standalone timeline editor", () => {
    const html = renderNode("timeline", { title: "时间线成片" })
    expect(html).toContain('aria-label="时间线成片节点，点击选择并配置"')
    expect(html).toContain("打开剪辑")
    expect(html).toContain("连接视频片段后开始剪辑")
    expect(html).not.toContain("画布视频剪辑台")
    expect(html).not.toContain("等待合成视频")
    expect(html).not.toContain("等待画面")
  })

  it.each([
    "remove_background",
    "outpaint",
    "upscale",
    "inpaint",
  ] as const)("labels the %s node as image processing", (kind) => {
    const html = renderNode(kind)
    expect(html).toContain("等待处理图片")
    expect(html).not.toContain("等待画面")
  })

  it.each([
    "remove_background",
    "outpaint",
    "upscale",
    "inpaint",
  ] as const)("leaves %s generation states to the shared image overlay", (kind) => {
    const running = renderNode(kind, { status: "running" })
    const failed = renderNode(kind, {
      status: "failed",
      message: "素材处理服务返回错误",
    })
    expect(running).toContain('class="node-empty-surface size-full"')
    expect(failed).toContain('class="node-empty-surface size-full"')
    expect(running).not.toContain("图片处理中")
    expect(failed).not.toContain("图片处理失败")
  })

  it.each([
    ["media_qa", "等待质检视频"],
    ["variant_experiment", "等待绑定变体"],
  ] as const)("renders %s as a document capability", (kind, expected) => {
    const html = renderNode(kind)
    expect(html).toContain(expected)
    expect(html).not.toContain("等待画面")
  })

  it("renders a structured professional result without treating JSON as an image", () => {
    const html = renderNode("media_qa", {
      content: '{"passed":true,"score":100}',
      status: "success",
      outputUri: "file:///qa.json",
    })
    expect(html).toContain("结构化产物已就绪")
    expect(html).toContain("passed")
    expect(html).not.toContain("<img")
  })

  it("fills a generated TTS node with a waveform player", () => {
    const html = renderNode("tts", {
      title: "配音",
      previewUrl: "/api/v1/media/voice.mp3",
      previewKind: "audio",
      status: "success",
    })
    expect(html).toContain('aria-label="播放配音"')
    expect(html).toContain("00:00 / 00:00")
    expect(html).not.toContain("h-9 w-full")
    expect(html).not.toContain("media-void-soft")
    expect(html).toContain('role="slider"')
    expect(html).toContain('aria-label="调整配音播放位置"')
    expect(html).toContain('aria-valuemin="0"')
    expect(html).toContain('class="relative flex h-[76%] w-full cursor-pointer items-center gap-[1.5px]"')
    expect(html).toContain("min-w-0 flex-1 rounded-full")
    expect(html).not.toContain("max-w-[3px]")
    expect(html).toContain("bg-card")
    expect(html).toContain("bg-primary")
    expect(html).toContain("text-muted-foreground")
    expect(html).toContain("text-primary")
    expect(html).not.toContain("media-title-chrome")
    expect(html).not.toContain("text-white/70")
    expect(html).not.toContain("bg-[oklch(0.2_0.008_280)]")
    expect(html).not.toContain("bg-white")
  })

  it("shows a percentage plate while TTS is generating", () => {
    const html = renderNode("tts", {
      title: "配音",
      status: "running",
      message: "合成语音 29%",
    })
    expect(html).toContain("29%")
    expect(html).toContain("tts-progress-wave")
    expect(html).toContain('aria-label="配音生成中 29%"')
    expect(html).toContain("text-primary/15")
    expect(html).not.toContain("bg-[oklch(0.2_0.008_280)]")
  })

  it("does not fall back to the upload plate when TTS fails", () => {
    const html = renderNode("tts", {
      title: "配音",
      status: "failed",
      message: "渠道凭证校验失败",
    })
    expect(html).toContain('aria-label="配音生成失败"')
    expect(html).toContain("渠道凭证校验失败")
    expect(html).not.toContain("尝试上传或生成音频")
  })

  it("shows wired parent copy on a TTS node without local prompt", () => {
    const node: FreeNode = {
      id: "tts-1",
      kind: "tts",
      title: "配音",
      x: 0,
      y: 0,
      prompt: "",
      status: "idle",
    }
    const html = renderToStaticMarkup(
      <FreeNodeCard
        node={node}
        selected={false}
        onSelect={vi.fn()}
        onDragStart={vi.fn()}
        onDelete={vi.fn()}
        onWireStart={vi.fn()}
        onRename={vi.fn()}
      />,
    )
    expect(html).not.toContain("旁白文案")
    expect(html).not.toContain("点击配置配音文案")
  })

  it("renders the landscape TTS empty plate with an audio upload action", () => {
    const html = renderNode("tts", { title: "音频2" })
    expect(html).toContain("尝试上传或生成音频")
    expect(html).toContain('aria-label="上传音频"')
    expect(html).toContain('accept="audio/mpeg,audio/wav,audio/mp4,.mp3,.wav,.m4a"')
    expect(html).toContain("h-8")
    expect(html).toContain("rounded-md bg-primary")
    expect(html).toContain("text-[11px] font-medium")
    expect(html).toContain("width:315px")
    expect(html).toContain("height:140px")
  })

  it("labels the publish node as a video delivery", () => {
    const html = renderNode("publish_video")
    expect(html).toContain("等待发布交付")
    expect(html).not.toContain("等待画面")
  })

  it("renders generated subtitle content instead of an image placeholder", () => {
    const html = renderNode("subtitle", { content: "00:00:01 你好，世界" })
    expect(html).toContain("00:00:01 你好，世界")
    expect(html).not.toContain("等待画面")
  })

  it("uses a quiet studio empty plate for idle image nodes", () => {
    const html = renderNode("gen_image")
    expect(html).toContain("等待画面")
    expect(html).toContain("node-empty-surface")
    expect(html).not.toContain("border-dashed")
  })

  it("marks successful media nodes with success run state", () => {
    const html = renderNode("gen_image", {
      previewUrl: "/api/v1/media/result.png",
      previewKind: "image",
      status: "success",
    })
    expect(html).toContain('data-run="success"')
    expect(html).toContain("已完成")
    expect(html).not.toContain("chrome-fade-bottom")
  })

  it("shows the complete image below dedicated node chrome", () => {
    const html = renderNode("gen_image", {
      title: "角色设定图 · 馆长",
      previewUrl: "/api/v1/media/portrait.png",
      previewKind: "image",
      status: "success",
    })

    expect(html).toContain("block size-full object-contain")
    expect(html).not.toContain("object-cover")
    expect(html).not.toContain("group-hover:scale-[1.03]")
    expect(html).not.toContain("media-title-chrome")
    expect(html).toContain("px-2.5 pb-1.5 pt-2")
  })

  it("opens image preview only from the centered control", () => {
    const node: FreeNode = {
      id: "image-1",
      kind: "gen_image",
      title: "主图",
      x: 0,
      y: 0,
      prompt: "",
      previewUrl: "/api/v1/media/result.png",
      previewKind: "image",
      status: "success",
    }
    const html = renderToStaticMarkup(
      <FreeNodeCard
        node={node}
        selected={false}
        onSelect={vi.fn()}
        onDragStart={vi.fn()}
        onDelete={vi.fn()}
        onWireStart={vi.fn()}
        onRename={vi.fn()}
        onPreview={vi.fn()}
      />,
    )
    expect(html).toContain('aria-label="查看大图"')
    expect(html).toContain("data-node-preview")
    expect(html).toContain("size-8")
    expect(html).not.toContain(
      'title="查看大图" class="group media-void relative block size-full',
    )
  })

  it("shows generated video without blur or fade overlay", () => {
    const html = renderNode("gen_video", {
      previewUrl: "/api/v1/media/result.mp4",
      previewKind: "video",
      status: "success",
    })

    expect(html).toContain("<video")
    expect(html).not.toContain("chrome-fade-bottom")
    expect(html).not.toContain("media-load-overlay")
    expect(html).not.toContain("media-load-media")
  })

  it("exposes a resize handle for text nodes when onResize is provided", () => {
    const node: FreeNode = {
      id: "text-1",
      kind: "text",
      title: "剧本",
      x: 0,
      y: 0,
      prompt: "",
      content: "第一场",
      width: 260,
      height: 240,
    }
    const html = renderToStaticMarkup(
      <FreeNodeCard
        node={node}
        selected
        onSelect={vi.fn()}
        onDragStart={vi.fn()}
        onDelete={vi.fn()}
        onWireStart={vi.fn()}
        onRename={vi.fn()}
        onResize={vi.fn()}
      />,
    )
    expect(html).toContain('aria-label="拖动调整文本节点大小"')
    expect(html).toContain("cursor-nwse-resize")
    expect(html).not.toContain("bg-[var(--scrim)]")
    expect(html).toContain("width:260px")
    expect(html).toContain("height:240px")
  })
})
