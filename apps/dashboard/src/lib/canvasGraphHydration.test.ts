import { describe, expect, it } from "vitest"

import {
  canvasGraphRevision,
  inferPreviewKind,
  mergeProfessionalDocumentResults,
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
  it.each([
    ["gen_video", "video"],
    ["video_asset", "video"],
    ["timeline", "video"],
    ["publish_video", "video"],
    ["tts", "audio"],
    ["bgm", "audio"],
    ["gen_image", "image"],
    ["image_asset", "image"],
    ["remove_background", "image"],
    ["outpaint", "image"],
    ["upscale", "image"],
    ["inpaint", "image"],
    ["text", null],
    ["subtitle", null],
    ["script_breakdown", null],
    ["storyboard", null],
    ["media_qa", null],
    ["variant_experiment", null],
  ] as const)("infers %s preview as %s", (kind, previewKind) => {
    expect(inferPreviewKind(kind)).toBe(previewKind)
  })

  it("keeps an explicit preview kind and hydrates legacy snake_case media fields", () => {
    const graph = normalizeFreeGraph(
      {
        nodes: [
          {
            id: "video",
            kind: "gen_video",
            preview_kind: "video",
            artifact_ids: ["artifact-video"],
            variants: [
              {
                id: "v1",
                preview_kind: "video",
                artifact_id: "artifact-video",
                output_uri: "jobs/video.mp4",
              },
            ],
            selected_variant_id: "v1",
          },
        ],
        edges: [],
      },
      "job-video",
    )

    expect(graph.nodes[0]).toMatchObject({
      previewKind: "video",
      previewUrl:
        "/api/v1/video-jobs/job-video/artifacts/artifact-video/content",
      selectedVariantId: "v1",
      artifactIds: ["artifact-video"],
    })
    expect(graph.nodes[0].variants?.[0]).toMatchObject({
      previewKind: "video",
      previewUrl:
        "/api/v1/video-jobs/job-video/artifacts/artifact-video/content",
    })
  })

  it("inherits the node media type for variants from old graphs", () => {
    const graph = normalizeFreeGraph({
      nodes: [
        {
          id: "video",
          kind: "video_asset",
          variants: [{ id: "v1", outputUri: "jobs/video.mp4" }],
        },
      ],
      edges: [],
    })

    expect(graph.nodes[0].previewKind).toBe("video")
    expect(graph.nodes[0].previewUrl).toBe(
      "/api/v1/media?uri=jobs%2Fvideo.mp4",
    )
    expect(graph.nodes[0].selectedVariantId).toBe("v1")
    expect(graph.nodes[0].variants?.[0].previewKind).toBe("video")
  })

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

  it("hydrates professional documents without treating JSON as media and keeps typed ports", () => {
    const graph = normalizeFreeGraph(
      {
        nodes: [
          {
            id: "breakdown",
            kind: "script_breakdown",
            prompt: "脚本正文",
            outputUri: "jobs/breakdown.json",
            artifactIds: ["breakdown-artifact"],
          },
          { id: "storyboard", kind: "storyboard" },
        ],
        edges: [
          {
            id: "professional-edge",
            from: "breakdown",
            to: "storyboard",
            from_port: "breakdown",
            to_port: "breakdown",
          },
        ],
      },
      "job-1",
    )

    expect(graph.nodes[0]).toMatchObject({
      prompt: "脚本正文",
      content: undefined,
      previewKind: null,
      previewUrl: null,
      outputUri: "jobs/breakdown.json",
    })
    expect(graph.edges[0]).toEqual({
      id: "professional-edge",
      from: "breakdown",
      to: "storyboard",
      fromPort: "breakdown",
      toPort: "breakdown",
    })
  })

  it("keeps local editable fields while applying a completed server document", () => {
    const local = normalizeFreeGraph({
      nodes: [
        {
          id: "qa",
          kind: "media_qa",
          title: "我的质检",
          content: "",
          operationConfig: { max_duration_sec: 30 },
        },
      ],
      edges: [],
    })
    const server = normalizeFreeGraph({
      nodes: [
        {
          id: "qa",
          kind: "media_qa",
          title: "旧标题",
          status: "success",
          content: '{"passed":true}',
        },
      ],
      edges: [],
    })

    const result = mergeProfessionalDocumentResults(local, server)

    expect(result.nodes[0]).toMatchObject({
      title: "我的质检",
      content: '{"passed":true}',
      operationConfig: { max_duration_sec: 30 },
    })
  })
})
