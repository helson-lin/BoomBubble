import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CanvasP0Node } from "@/lib/canvasP0";
import type { FreeEdge, FreeGraph } from "@/lib/freeCanvas";
import { CanvasEditHistoryController } from "./canvasEditHistory";

function node(id: string, prompt: string): CanvasP0Node {
  return {
    id,
    kind: "gen_image",
    title: id,
    x: 0,
    y: 0,
    prompt,
    status: "idle",
  };
}

describe("CanvasEditHistoryController", () => {
  let nodes: CanvasP0Node[];
  let edges: FreeEdge[];
  let restored: FreeGraph[];
  let mutations: number;
  let controller: CanvasEditHistoryController;

  beforeEach(() => {
    nodes = [node("image", "first")];
    edges = [];
    restored = [];
    mutations = 0;
    controller = new CanvasEditHistoryController({
      getNodes: () => nodes,
      getEdges: () => edges,
      onMutation: () => {
        mutations += 1;
      },
      onRestore: (graph) => {
        restored.push(graph);
        nodes = graph.nodes as CanvasP0Node[];
        edges = graph.edges;
      },
    });
  });

  it("restores edits in both directions", () => {
    controller.remember("prompt");
    nodes = [node("image", "second")];

    expect(controller.undo()).toBe(true);
    expect(nodes[0].prompt).toBe("first");
    expect(controller.canRedo).toBe(true);

    expect(controller.redo()).toBe(true);
    expect(nodes[0].prompt).toBe("second");
    expect(restored).toHaveLength(2);
    expect(mutations).toBe(3);
  });

  it("coalesces rapid edits with the same key", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-08-24T00:00:00Z"));
    controller.remember("prompt", 700);
    nodes = [node("image", "second")];
    vi.advanceTimersByTime(200);
    controller.remember("prompt", 700);
    nodes = [node("image", "third")];

    controller.undo();
    expect(nodes[0].prompt).toBe("first");
    expect(controller.canUndo).toBe(false);
    vi.useRealTimers();
  });

  it("clears both history directions", () => {
    controller.remember("prompt");
    nodes = [node("image", "second")];
    controller.undo();
    controller.clear();

    expect(controller.canUndo).toBe(false);
    expect(controller.canRedo).toBe(false);
  });
});
