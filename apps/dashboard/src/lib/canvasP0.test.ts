import { describe, expect, it } from "vitest"

import {
  CANVAS_P0_CONTROLS_CLASSNAME,
  executionOrder,
  mergeServerRuntimeGraph,
} from "@/lib/canvasP0"
import type { FreeGraph, FreeNodeKind } from "@/lib/freeCanvas"

function graph(): FreeGraph {
  const kinds: FreeNodeKind[] = ["text", "gen_image", "gen_video", "tts"]
  return {
    nodes: kinds.map((kind, index) => ({
      id: `node-${index + 1}`,
      kind,
      title: kind,
      prompt: kind === "text" ? "正文" : "提示词",
      content: kind === "text" ? "正文" : undefined,
      x: index * 200,
      y: 0,
      status: "idle",
    })),
    edges: [
      { id: "e1", from: "node-1", to: "node-2" },
      { id: "e2", from: "node-2", to: "node-3" },
    ],
  }
}

describe("manual canvas execution scopes", () => {
  it("orders all four manually-created node kinds without Agent state", () => {
    const order = executionOrder(graph(), "all").nodeIds
    expect(new Set(order)).toEqual(new Set(["node-1", "node-2", "node-3", "node-4"]))
    expect(order.indexOf("node-1")).toBeLessThan(order.indexOf("node-2"))
    expect(order.indexOf("node-2")).toBeLessThan(order.indexOf("node-3"))
  })

  it("supports selected and downstream scopes independently", () => {
    expect(executionOrder(graph(), "selected", ["node-4"]).nodeIds).toEqual(["node-4"])
    expect(executionOrder(graph(), "downstream", ["node-1"]).nodeIds).toEqual([
      "node-1",
      "node-2",
      "node-3",
    ])
  })

  it("lets TTS run from authored text without first running the text node", () => {
    const ttsGraph: FreeGraph = {
      nodes: [
        {
          id: "copy",
          kind: "text",
          title: "文本",
          prompt: "",
          content: "旁白文案",
          x: 0,
          y: 0,
          status: "idle",
        },
        {
          id: "voice",
          kind: "tts",
          title: "配音",
          prompt: "",
          x: 240,
          y: 0,
          status: "idle",
        },
      ],
      edges: [{ id: "copy-voice", from: "copy", to: "voice" }],
    }

    expect(executionOrder(ttsGraph, "selected", ["voice"]).nodeIds).toEqual([
      "voice",
    ])
    expect(executionOrder(ttsGraph, "selected", ["voice"]).blocked).toBeUndefined()
  })

  it("uses uploaded media as dependencies without scheduling them", () => {
    const mediaGraph: FreeGraph = {
      nodes: [
        {
          id: "source",
          kind: "image_asset",
          title: "上传图片",
          prompt: "",
          x: 0,
          y: 0,
          status: "success",
          outputUri: "file:///uploads/source.png",
        },
        {
          id: "process",
          kind: "upscale",
          title: "超分",
          prompt: "",
          x: 240,
          y: 0,
          status: "idle",
        },
      ],
      edges: [{ id: "source-process", from: "source", to: "process" }],
    }

    expect(executionOrder(mediaGraph, "all").nodeIds).toEqual(["process"])
    expect(
      executionOrder(mediaGraph, "downstream", ["source"]).nodeIds,
    ).toEqual(["process"])
    expect(executionOrder(mediaGraph, "selected", ["source"]).nodeIds).toEqual(
      [],
    )
  })
})

describe("canvas control accessibility", () => {
  it("keeps task and history controls above the canvas and inside the viewport", () => {
    expect(CANVAS_P0_CONTROLS_CLASSNAME).toContain("top-14 z-40")
    expect(CANVAS_P0_CONTROLS_CLASSNAME).toContain("lg:right-[2rem]")
  })
})

describe("server runtime result reconciliation", () => {
  it("keeps local editable fields while importing server output and history", () => {
    const local = graph()
    local.nodes[1] = { ...local.nodes[1], prompt: "本地尚未保存的新提示词" }
    const server = graph()
    server.nodes[1] = {
      ...server.nodes[1],
      prompt: "服务器执行时的旧提示词",
      status: "success",
      outputUri: "s3://bucket/result.png",
      artifactIds: ["artifact-1"],
      runHistory: [
        {
          id: "run-1",
          createdAt: "2026-08-08T00:00:00Z",
          status: "success",
          inputFingerprint: "fingerprint",
          taskId: "task-1",
        },
      ],
    } as unknown as FreeGraph["nodes"][number]

    const merged = mergeServerRuntimeGraph(local, server)
    const node = merged.nodes.find((item) => item.id === "node-2")

    expect(node).toMatchObject({
      prompt: "本地尚未保存的新提示词",
      status: "success",
      outputUri: "s3://bucket/result.png",
      artifactIds: ["artifact-1"],
    })
    expect((node as { runHistory?: unknown[] }).runHistory).toHaveLength(1)
  })
})
