import { describe, expect, it } from "vitest";

import { buildAgentCanvasGraph } from "./agentCanvasGraph";

describe("buildAgentCanvasGraph", () => {
  it("maps visible Agent steps into the shared free-node language", () => {
    const graph = buildAgentCanvasGraph({
      nodes: [
        { id: "research", title: "研究" },
        { id: "create", title: "创作", subtitle: "Agent 计划步骤" },
      ],
      titles: { create: "生成角色图" },
      statusById: { research: "success", create: "running" },
      workflowPlan: {
        nodes: [
          { task_name: "research", depends_on: [] },
          { task_name: "create", depends_on: ["research", "hidden"] },
          { task_name: "hidden", depends_on: ["research"] },
        ],
      },
      positionForNode: (id) =>
        id === "research" ? { x: 10, y: 20 } : { x: 40, y: 50 },
      mediaForNode: (id) =>
        id === "create" ? { kind: "image", urls: ["/role.png"] } : null,
      thumbnailForNode: () => null,
      messageForNode: (id) => (id === "create" ? "正在生成" : null),
    });

    expect(graph.nodes).toMatchObject([
      { id: "research", status: "success", x: 10, y: 20 },
      {
        id: "create",
        title: "生成角色图",
        status: "running",
        previewUrl: "/role.png",
        previewKind: "image",
        message: "正在生成",
      },
    ]);
    expect(graph.edges).toEqual([{ from: "research", to: "create" }]);
  });

  it("prefers an explicit thumbnail and maps video previews", () => {
    const [thumbnailNode, videoNode] = buildAgentCanvasGraph({
      nodes: [
        { id: "thumbnail", title: "缩略图" },
        { id: "video", title: "视频" },
      ],
      titles: {},
      statusById: {},
      positionForNode: () => ({ x: 0, y: 0 }),
      mediaForNode: (id) =>
        id === "thumbnail"
          ? { kind: "image", urls: ["/fallback.png"] }
          : { kind: "video", urls: ["/result.mp4"] },
      thumbnailForNode: (id) =>
        id === "thumbnail" ? "/thumb.png" : null,
      messageForNode: () => null,
    }).nodes;

    expect(thumbnailNode.previewUrl).toBe("/thumb.png");
    expect(thumbnailNode.previewKind).toBe("image");
    expect(videoNode.previewKind).toBe("video");
  });
});
