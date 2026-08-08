import { describe, expect, it } from "vitest"

import {
  FREE_NODE_H,
  FREE_NODE_W,
  createContextNode,
  createFreeNode,
  createImportedMediaNode,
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
