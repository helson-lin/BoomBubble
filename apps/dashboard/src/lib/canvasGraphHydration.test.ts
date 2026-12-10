import { describe, expect, it } from "vitest"

import {
  canvasGraphRevision,
  hasMissingRecoveredMedia,
  inferPreviewKind,
  isCanvasHydrationComplete,
  mergeProfessionalDocumentResults,
  normalizeFreeGraph,
  selectFreeGraphRecovery,
  selectDisplayedFreeGraph,
  selectFreeGraphForRefresh,
  upsertFreeGraphNode,
} from "@/lib/canvasGraphHydration"

const imageGraph = (id = "recovered-image") =>
  normalizeFreeGraph({
    nodes: [{ id, kind: "image_asset", artifactId: "artifact-image" }],
    edges: [],
  })

const emptyGraph = normalizeFreeGraph({ nodes: [], edges: [] })

describe("isCanvasHydrationComplete", () => {
  it("blocks writes until the incoming project graph is bound", () => {
    expect(isCanvasHydrationComplete("project-b", null)).toBe(false)
    expect(isCanvasHydrationComplete("project-b", "project-a")).toBe(false)
  })

  it("allows writes only for the currently hydrated project", () => {
    expect(isCanvasHydrationComplete("project-b", "project-b")).toBe(true)
  })
})

describe("selectFreeGraphRecovery", () => {
  it("prefers a non-empty legacy graph over an empty snapshot", () => {
    const result = selectFreeGraphRecovery({
      snapshotGraph: emptyGraph,
      snapshotRevision: 6,
      snapshotDirty: true,
      legacyGraph: imageGraph(),
    })

    expect(result).toMatchObject({
      graph: imageGraph(),
      revision: 6,
      dirty: true,
      source: "legacy",
    })
  })

  it("prefers a non-empty snapshot over the legacy graph", () => {
    const snapshot = imageGraph("snapshot-image")
    const result = selectFreeGraphRecovery({
      snapshotGraph: snapshot,
      snapshotRevision: 3,
      legacyGraph: imageGraph("legacy-image"),
    })

    expect(result).toMatchObject({
      graph: snapshot,
      revision: 3,
      source: "snapshot",
    })
  })

  it("returns an empty snapshot when both storage generations are empty", () => {
    const result = selectFreeGraphRecovery({
      snapshotGraph: emptyGraph,
      snapshotRevision: 2,
      legacyGraph: emptyGraph,
    })

    expect(result).toMatchObject({
      graph: emptyGraph,
      revision: 2,
      source: "snapshot",
    })
  })
})

describe("selectFreeGraphForRefresh", () => {
  it("keeps a recovered image graph when a newer bootstrap head is empty", () => {
    const result = selectFreeGraphForRefresh({
      localGraph: imageGraph(),
      localRevision: 4,
      serverGraph: emptyGraph,
      serverRevision: 5,
      localRecovery: true,
      serverReason: "bootstrap",
    })

    expect(result).toMatchObject({
      graph: imageGraph(),
      revision: 4,
      preservedLocal: true,
    })
  })

  it("keeps recovery when an autosave head is empty after a startup race", () => {
    const result = selectFreeGraphForRefresh({
      localGraph: imageGraph(),
      localRevision: 4,
      serverGraph: emptyGraph,
      serverRevision: 5,
      localRecovery: true,
      serverReason: "autosave",
    })

    expect(result).toMatchObject({
      graph: imageGraph(),
      revision: 4,
      preservedLocal: true,
    })
  })

  it("accepts an intentional higher-revision clear after recovery is released", () => {
    const result = selectFreeGraphForRefresh({
      localGraph: imageGraph(),
      localRevision: 4,
      serverGraph: emptyGraph,
      serverRevision: 5,
      localRecovery: false,
      serverReason: "edit",
    })

    expect(result).toMatchObject({
      graph: emptyGraph,
      revision: 5,
      preservedLocal: false,
    })
  })

  it("keeps the local graph when a refresh response is older", () => {
    const result = selectFreeGraphForRefresh({
      localGraph: imageGraph(),
      localRevision: 4,
      serverGraph: imageGraph("older-server-image"),
      serverRevision: 3,
    })

    expect(result).toMatchObject({ graph: imageGraph(), preservedLocal: true })
  })

  it("keeps recovered media when an equal-revision server head is stale", () => {
    const result = selectFreeGraphForRefresh({
      localGraph: imageGraph("recovered-image"),
      localRevision: 1,
      serverGraph: imageGraph("old-server-image"),
      serverRevision: 1,
      localRecovery: true,
      serverReason: "bootstrap",
    })

    expect(result).toMatchObject({
      graph: imageGraph("recovered-image"),
      revision: 1,
      preservedLocal: true,
    })
  })

  it("keeps a recovered result when the server has the same node without media fields", () => {
    const local = imageGraph("recovered-image")
    const incompleteServer = normalizeFreeGraph({
      nodes: [{ id: "recovered-image", kind: "image_asset", status: "idle" }],
      edges: [],
    })
    expect(hasMissingRecoveredMedia(local, incompleteServer)).toBe(true)

    const result = selectFreeGraphForRefresh({
      localGraph: local,
      localRevision: 1,
      serverGraph: incompleteServer,
      serverRevision: 2,
      localRecovery: true,
      serverReason: "autosave",
    })

    expect(result).toMatchObject({
      graph: local,
      revision: 1,
      preservedLocal: true,
    })
  })

  it("accepts a complete same-node server result", () => {
    const local = imageGraph("recovered-image")
    const completeServer = imageGraph("recovered-image")
    expect(hasMissingRecoveredMedia(local, completeServer)).toBe(false)

    const result = selectFreeGraphForRefresh({
      localGraph: local,
      localRevision: 1,
      serverGraph: completeServer,
      serverRevision: 2,
      localRecovery: true,
      serverReason: "autosave",
    })

    expect(result).toMatchObject({
      graph: completeServer,
      revision: 2,
      preservedLocal: false,
    })
  })

  it.each(["bootstrap", "backfill", "edit", "autosave"]) (
    "keeps recovered media when a %s head is non-empty but missing the local image",
    (serverReason) => {
      const result = selectFreeGraphForRefresh({
        localGraph: imageGraph("recovered-image"),
        localRevision: 1,
        serverGraph: normalizeFreeGraph({
          nodes: [{ id: "old-server-node", kind: "text", content: "旧内容" }],
          edges: [],
        }),
        serverRevision: 2,
        localRecovery: true,
        serverReason,
      })

      expect(result).toMatchObject({
        graph: imageGraph("recovered-image"),
        revision: 1,
        preservedLocal: true,
      })
    },
  )

  it("accepts an equal-revision authoritative generation result", () => {
    const result = selectFreeGraphForRefresh({
      localGraph: imageGraph("local-image"),
      localRevision: 1,
      serverGraph: imageGraph("generated-image"),
      serverRevision: 1,
      localRecovery: true,
      serverReason: "generation_result",
    })

    expect(result).toMatchObject({
      graph: imageGraph("generated-image"),
      revision: 1,
      preservedLocal: false,
    })
  })

  it("accepts a strictly newer empty server graph as an intentional clear", () => {
    const result = selectFreeGraphForRefresh({
      localGraph: imageGraph(),
      localRevision: 4,
      serverGraph: emptyGraph,
      serverRevision: 5,
    })

    expect(result).toMatchObject({
      graph: emptyGraph,
      revision: 5,
      preservedLocal: false,
    })
  })

  it("keeps the currently rendered graph when an empty refresh is unconfirmed", () => {
    const result = selectFreeGraphForRefresh({
      localGraph: imageGraph("rendered-image"),
      localRevision: 4,
      serverGraph: emptyGraph,
      serverRevision: 5,
      preserveLocalOnEmpty: true,
      serverReason: "autosave",
    })

    expect(result).toMatchObject({
      graph: imageGraph("rendered-image"),
      revision: 4,
      preservedLocal: true,
    })
  })

  it("allows an explicit local clear to accept a newer empty server graph", () => {
    const result = selectFreeGraphForRefresh({
      localGraph: imageGraph("rendered-image"),
      localRevision: 4,
      serverGraph: emptyGraph,
      serverRevision: 5,
      preserveLocalOnEmpty: false,
      serverReason: "autosave",
    })

    expect(result).toMatchObject({
      graph: emptyGraph,
      revision: 5,
      preservedLocal: false,
    })
  })

  it("keeps a newer server generation result available for runtime merging", () => {
    const generated = imageGraph("generated-image")
    const result = selectFreeGraphForRefresh({
      localGraph: imageGraph("local-image"),
      localRevision: 4,
      serverGraph: generated,
      serverRevision: 5,
      localRecovery: true,
      serverReason: "generation_result",
    })

    expect(result).toMatchObject({
      graph: generated,
      revision: 5,
      preservedLocal: false,
    })
  })
})

describe("canvasGraphRevision", () => {
  it("uses the revision embedded in Agent tool graph output", () => {
    expect(canvasGraphRevision({ nodes: [], edges: [], revision: 7 })).toBe(7)
  })

  it("prefers an explicit API revision and rejects invalid values", () => {
    expect(canvasGraphRevision({ revision: 7 }, 9)).toBe(9)
    expect(canvasGraphRevision({ revision: 0 }, Number.NaN)).toBe(1)
  })
})

describe("upsertFreeGraphNode", () => {
  it("keeps existing edges when an Agent result is materialized locally", () => {
    const existing = normalizeFreeGraph({
      nodes: [
        { id: "source", kind: "image_asset", x: 0, y: 0 },
        { id: "result", kind: "gen_image", x: 240, y: 0 },
      ],
      edges: [{ id: "edge-source-result", from: "source", to: "result" }],
    })
    const replacement = existing.nodes.find((node) => node.id === "result")!
    const result = upsertFreeGraphNode(existing, {
      ...replacement,
      status: "success",
      artifactIds: ["artifact-result"],
      previewKind: "image",
    })

    expect(result.edges).toEqual(existing.edges)
    expect(result.nodes).toHaveLength(2)
    expect(result.nodes.find((node) => node.id === "result")).toMatchObject({
      status: "success",
      artifactIds: ["artifact-result"],
    })
  })

  it("appends a new Agent result to the current graph", () => {
    const result = upsertFreeGraphNode(imageGraph(), {
      id: "new-result",
      kind: "image_asset",
      title: "生成图片",
      x: 240,
      y: 0,
      prompt: "",
      status: "success",
    })

    expect(result.nodes.map((node) => node.id)).toEqual([
      "recovered-image",
      "new-result",
    ])
    expect(result.edges).toEqual([])
  })
})

describe("selectDisplayedFreeGraph", () => {
  it("keeps a visible image graph when an empty refresh is ambiguous", () => {
    const result = selectDisplayedFreeGraph({
      renderedGraph: imageGraph("visible-image"),
      selectedGraph: emptyGraph,
      preserveRenderedOnEmpty: true,
    })

    expect(result).toEqual({
      graph: imageGraph("visible-image"),
      preservedRendered: true,
    })
  })

  it("restores a protected image graph when the rendered ref was emptied first", () => {
    const result = selectDisplayedFreeGraph({
      renderedGraph: emptyGraph,
      protectedGraph: imageGraph("protected-image"),
      selectedGraph: emptyGraph,
      preserveRenderedOnEmpty: true,
    })

    expect(result).toEqual({
      graph: imageGraph("protected-image"),
      preservedRendered: true,
    })
  })

  it("uses the protected graph when the selected refresh drops media fields", () => {
    const result = selectDisplayedFreeGraph({
      renderedGraph: emptyGraph,
      protectedGraph: imageGraph("protected-image"),
      selectedGraph: normalizeFreeGraph({
        nodes: [{ id: "protected-image", kind: "image_asset" }],
        edges: [],
      }),
      preserveRenderedOnIncomplete: true,
    })

    expect(result).toEqual({
      graph: imageGraph("protected-image"),
      preservedRendered: true,
    })
  })

  it("allows an explicit clear after the rendered graph is empty", () => {
    const result = selectDisplayedFreeGraph({
      renderedGraph: emptyGraph,
      selectedGraph: emptyGraph,
      preserveRenderedOnEmpty: true,
    })

    expect(result).toEqual({ graph: emptyGraph, preservedRendered: false })
  })

  it("accepts a non-empty authoritative graph", () => {
    const result = selectDisplayedFreeGraph({
      renderedGraph: imageGraph("old-image"),
      selectedGraph: imageGraph("new-image"),
      preserveRenderedOnEmpty: true,
    })

    expect(result).toEqual({
      graph: imageGraph("new-image"),
      preservedRendered: false,
    })
  })

  it("keeps rendered media when the selected graph has an incomplete same-id node", () => {
    const result = selectDisplayedFreeGraph({
      renderedGraph: imageGraph("visible-image"),
      selectedGraph: normalizeFreeGraph({
        nodes: [{ id: "visible-image", kind: "image_asset", status: "idle" }],
        edges: [],
      }),
      preserveRenderedOnIncomplete: true,
    })

    expect(result).toEqual({
      graph: imageGraph("visible-image"),
      preservedRendered: true,
    })
  })

  it("allows an authoritative runtime graph to replace rendered media", () => {
    const selected = normalizeFreeGraph({
      nodes: [{ id: "visible-image", kind: "image_asset", status: "idle" }],
      edges: [],
    })
    const result = selectDisplayedFreeGraph({
      renderedGraph: imageGraph("visible-image"),
      selectedGraph: selected,
      preserveRenderedOnIncomplete: true,
      authoritative: true,
    })

    expect(result).toEqual({ graph: selected, preservedRendered: false })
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

  it("converts stored object URIs into browser preview URLs without an artifact id", () => {
    const graph = normalizeFreeGraph({
      nodes: [
        {
          id: "image",
          kind: "gen_image",
          outputUri:
            "s3://boombubble/jobs/d9a50574-b085-4a44-82e6-e5cf20cb5f2a/v1/free/fn_l9k2iik_a25d7912b52b.jpg",
        },
      ],
      edges: [],
    })
    expect(graph.nodes[0].previewUrl).toBe(
      "/api/v1/media?uri=s3%3A%2F%2Fboombubble%2Fjobs%2Fd9a50574-b085-4a44-82e6-e5cf20cb5f2a%2Fv1%2Ffree%2Ffn_l9k2iik_a25d7912b52b.jpg",
    )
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

  it("drops removed professional breakdown nodes from historical graphs", () => {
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

    expect(graph.nodes).toEqual([])
    expect(graph.edges).toEqual([])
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
