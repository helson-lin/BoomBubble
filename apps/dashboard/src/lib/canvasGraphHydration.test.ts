import { describe, expect, it } from "vitest"

import {
  canvasGraphRevision,
  normalizeFreeGraph,
} from "@/lib/canvasGraphHydration"

describe("canvasGraphRevision", () => {
  it("uses the revision embedded in Agent tool graph output", () => {
    expect(canvasGraphRevision({ nodes: [], edges: [], revision: 7 })).toBe(7)
  })

  it("prefers an explicit API revision and rejects invalid values", () => {
    expect(canvasGraphRevision({ revision: 7 }, 9)).toBe(9)
    expect(canvasGraphRevision({ revision: 0 }, Number.NaN)).toBe(1)
  })
})

describe("normalizeFreeGraph", () => {
  it("rejects invalid graphs and filters invalid nodes and dangling edges", () => {
    expect(normalizeFreeGraph(null)).toEqual({ nodes: [], edges: [] })
    const graph = normalizeFreeGraph({
      nodes: [
        { id: "text", kind: "text", prompt: "正文", x: 0, y: 0 },
        { id: "bad", kind: "unknown" },
      ],
      edges: [
        { from: "text", to: "missing" },
        { from: "text", to: "text" },
      ],
    })
    expect(graph.nodes).toHaveLength(1)
    expect(graph.nodes[0]).toMatchObject({ id: "text", content: "正文" })
    expect(graph.edges).toEqual([{ id: "e_text_text", from: "text", to: "text" }])
  })

  it("separates stacked nodes and restores legacy style and video defaults", () => {
    const graph = normalizeFreeGraph({
      style_lock: "cinematic",
      nodes: [
        { id: "one", kind: "gen_video", x: 0, y: 0 },
        { id: "two", kind: "gen_video", x: 0, y: 0 },
      ],
      edges: [],
    })
    expect(graph.styleLock).toBe("cinematic")
    expect(graph.nodes.map(({ x, y }) => [x, y])).toEqual([
      [0, 0],
      [256, 0],
    ])
    expect(graph.nodes[0]).toMatchObject({
      videoMode: "first_frame",
      videoResolution: "720p",
      durationSec: 10,
      variantCount: 1,
    })
  })

  it("prefers durable artifact content over output and signed remote URLs", () => {
    const graph = normalizeFreeGraph(
      {
        nodes: [
          {
            id: "image",
            kind: "gen_image",
            artifactIds: ["artifact-1"],
            outputUri: "s3://bucket/image.jpg",
            remoteUrl: "https://signed.example/image.jpg",
          },
        ],
        edges: [],
      },
      "job-1",
    )
    expect(graph.nodes[0].previewUrl).toBe(
      "/api/v1/video-jobs/job-1/artifacts/artifact-1/content",
    )
  })
})
