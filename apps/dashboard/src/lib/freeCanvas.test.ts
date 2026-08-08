import { describe, expect, it } from "vitest"

import {
  FREE_NODE_H,
  FREE_NODE_W,
  createContextNode,
  createFreeNode,
  createImportedMediaNode,
  createKeyframeMediaNodes,
} from "@/lib/freeCanvas"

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
  it("creates a deployable HyperFrames edit configuration", () => {
    const node = createFreeNode("timeline", { x: 0, y: 0 })

    expect(node.operationConfig).toMatchObject({
      render_engine: "hyperframes",
      fps: 30,
      quality: "standard",
      transition_seconds: 0.35,
      bgm_volume: 0.2,
      burn_subtitles: true,
    })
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
