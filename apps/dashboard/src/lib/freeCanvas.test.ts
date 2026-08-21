import { describe, expect, it } from "vitest"

import {
  FREE_NODE_H,
  FREE_NODE_W,
  canConnect,
  clampTextNodeHeight,
  clampTextNodeWidth,
  connectBlockedReason,
  createContextNode,
  createFreeNode,
  createImportedMediaNode,
  createKeyframeMediaNodes,
  freeNodeHeight,
  freeNodeWidth,
  wiredUpstreamText,
  type FreeGraph,
} from "@/lib/freeCanvas"

describe("text node sizing", () => {
  it("clamps and applies custom text node dimensions", () => {
    expect(clampTextNodeWidth(80)).toBe(160)
    expect(clampTextNodeHeight(2000)).toBe(720)
    const text = {
      ...createFreeNode("text", { x: 0, y: 0 }),
      width: 300,
      height: 360,
    }
    expect(freeNodeWidth(text)).toBe(300)
    expect(freeNodeHeight(text)).toBe(360)
    expect(freeNodeWidth("gen_image")).toBe(FREE_NODE_W)
  })
})

describe("wiredUpstreamText", () => {
  it("surfaces authored parent copy for a TTS node", () => {
    const copy = createFreeNode("text", { x: 0, y: 0 })
    copy.content = "旁白文案"
    const tts = createFreeNode("tts", { x: 200, y: 0 })
    const graph: FreeGraph = {
      nodes: [copy, tts],
      edges: [{ id: "copy-tts", from: copy.id, to: tts.id }],
    }

    expect(wiredUpstreamText(graph.nodes, graph.edges, tts.id)).toBe("旁白文案")
    expect(wiredUpstreamText(graph.nodes, graph.edges, copy.id)).toBe("")
  })
})

describe("connectBlockedReason", () => {
  it("explains incompatible port types", () => {
    const tts = createFreeNode("tts", { x: 0, y: 0 })
    const image = createFreeNode("gen_image", { x: 200, y: 0 })
    const graph: FreeGraph = { nodes: [tts, image], edges: [] }

    expect(canConnect(graph, tts.id, image.id)).toBe(false)
    expect(connectBlockedReason(graph, tts.id, image.id)).toMatch(/无法连接/)
  })

  it("blocks self, duplicate, and cycle links", () => {
    const a = createFreeNode("gen_image", { x: 0, y: 0 })
    const b = createFreeNode("gen_video", { x: 200, y: 0 })
    const edge = { id: "e1", from: a.id, to: b.id }
    const graph: FreeGraph = { nodes: [a, b], edges: [edge] }

    expect(connectBlockedReason(graph, a.id, a.id)).toMatch(/自身/)
    expect(connectBlockedReason(graph, a.id, b.id)).toMatch(/已经连过/)
    expect(connectBlockedReason(graph, b.id, a.id)).toMatch(/循环/)
  })

  it("allows a compatible image → video link", () => {
    const a = createFreeNode("gen_image", { x: 0, y: 0 })
    const b = createFreeNode("gen_video", { x: 200, y: 0 })
    const graph: FreeGraph = { nodes: [a, b], edges: [] }

    expect(connectBlockedReason(graph, a.id, b.id)).toBeNull()
    expect(canConnect(graph, a.id, b.id)).toBe(true)
  })
})

describe("createContextNode", () => {
  it("creates and wires a compatible image-processing node", () => {
    const source = createImportedMediaNode(
      {
        uri: "file:///uploads/source.png",
        url: "/api/v1/media/source.png",
        kind: "image",
        name: "source.png",
      },
      { x: 40, y: 80 },
    )
    const created = createContextNode(source, "upscale", [source], [])

    expect(created.node.kind).toBe("upscale")
    expect(created.node.x).toBe(40 + FREE_NODE_W + 72)
    expect(created.node.y).toBe(80)
    expect(created.edge).toMatchObject({
      from: source.id,
      to: created.node.id,
      fromPort: "image",
      toPort: "image",
    })
  })

  it("opens complex editing nodes without inventing an invalid edge", () => {
    const source = createFreeNode("gen_video", { x: 40, y: 80 })
    const created = createContextNode(source, "subtitle", [source], [])

    expect(created.node.kind).toBe("subtitle")
    expect(created.edge).toBeNull()
  })

  it("places repeated contextual steps without covering an existing card", () => {
    const source = createFreeNode("gen_image", { x: 40, y: 80 })
    const occupied = createFreeNode("upscale", {
      x: 40 + FREE_NODE_W + 72,
      y: 80,
    })
    const created = createContextNode(
      source,
      "outpaint",
      [source, occupied],
      [],
    )

    expect(created.node.y).toBe(80 + FREE_NODE_H + 40)
  })
})

describe("timeline defaults", () => {
  it("creates a deployable FFmpeg timeline configuration", () => {
    const node = createFreeNode("timeline", { x: 0, y: 0 })

    expect(node.operationConfig).toMatchObject({
      bgm_volume: 0.2,
      burn_subtitles: true,
    })
    expect(node.operationConfig).not.toHaveProperty("render_engine")
  })
})

describe("professional video node defaults", () => {
  it("creates remaining auditable capabilities without provider configuration", () => {
    const nodes = [
      createFreeNode("media_qa", { x: 0, y: 0 }),
      createFreeNode("variant_experiment", { x: 0, y: 0 }),
      createFreeNode("publish_video", { x: 0, y: 0 }),
    ]

    expect(nodes.map((node) => node.title)).toEqual([
      "媒体质检",
      "变体实验",
      "发布交付",
    ])
    expect(nodes[0].operationConfig).toMatchObject({
      expected_aspect_ratio: "9:16",
      require_audio: false,
    })
    expect(nodes[2].operationConfig).toEqual({ target: "project_download" })
    for (const node of nodes) {
      expect(node.provider).toBeUndefined()
      expect(node.model).toBeUndefined()
      expect(node.aspectRatio).toBeUndefined()
    }
  })
})

describe("createImportedMediaNode", () => {
  it.each([
    ["image", "image_asset", "image"],
    ["video", "video_asset", "video"],
  ] as const)("creates a ready %s source node", (mediaKind, nodeKind, previewKind) => {
    const node = createImportedMediaNode(
      {
        uri: `file:///uploads/source.${mediaKind === "image" ? "png" : "mp4"}`,
        url: `/api/v1/media/source.${mediaKind === "image" ? "png" : "mp4"}`,
        kind: mediaKind,
        name: `拍摄素材.${mediaKind === "image" ? "png" : "mp4"}`,
      },
      { x: 120, y: 180 },
    )

    expect(node).toMatchObject({
      kind: nodeKind,
      title: "拍摄素材",
      status: "success",
      previewKind,
      message: "已导入素材",
      x: 120,
      y: 180,
    })
    expect(node.outputUri).toContain("source")
  })
})

describe("createKeyframeMediaNodes", () => {
  it("lays extracted frames out as ordered image assets with provenance", () => {
    const source = createImportedMediaNode(
      {
        uri: "file:///uploads/source.mp4",
        url: "/api/v1/media/source.mp4",
        kind: "video",
        name: "source.mp4",
      },
      { x: 80, y: 100 },
    )
    const frames = createKeyframeMediaNodes(
      source,
      [0.1, 2.5, 4.9].map((timestamp, index) => ({
        uri: `file:///keyframes/frame_${index + 1}.jpg`,
        url: `/api/v1/media/frame_${index + 1}.jpg`,
        kind: "image" as const,
        name: `关键帧 0${index + 1} · ${timestamp}s.jpg`,
        timestamp_sec: timestamp,
      })),
      [source],
    )

    expect(frames).toHaveLength(3)
    expect(frames.map((node) => node.kind)).toEqual([
      "image_asset",
      "image_asset",
      "image_asset",
    ])
    expect(frames.map((node) => node.sourceTimestampSec)).toEqual([0.1, 2.5, 4.9])
    expect(frames.every((node) => node.sourceNodeId === source.id)).toBe(true)
    expect(new Set(frames.map((node) => `${node.x}:${node.y}`)).size).toBe(3)
  })
})
