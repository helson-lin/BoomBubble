import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  canvasHiddenStorageKey,
  canvasLayoutStorageKey,
  canvasTitlesStorageKey,
  loadCanvasLayout,
  loadCanvasNodeTitles,
  loadHiddenCanvasNodes,
  saveCanvasLayout,
  saveCanvasViewState,
} from "./canvasWorkspaceStorage";

describe("canvas workspace storage", () => {
  const values = new Map<string, string>();

  beforeEach(() => {
    values.clear();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
    });
  });

  it("merges a saved layout over the default pipeline layout", () => {
    saveCanvasLayout("project-1", { custom: { x: 12, y: 34 } });

    expect(loadCanvasLayout("project-1").custom).toEqual({ x: 12, y: 34 });
    expect(values.has(canvasLayoutStorageKey("project-1"))).toBe(true);
  });

  it("normalizes hidden node identifiers", () => {
    values.set(canvasHiddenStorageKey("project-1"), JSON.stringify([1, "two"]));

    expect(loadHiddenCanvasNodes("project-1")).toEqual(["1", "two"]);
  });

  it("falls back safely when stored titles are malformed", () => {
    values.set(canvasTitlesStorageKey("project-1"), "not-json");

    expect(loadCanvasNodeTitles("project-1")).toEqual({});
  });

  it("persists the canvas view state as one workspace operation", () => {
    saveCanvasViewState("project-1", {
      layout: { custom: { x: 1, y: 2 } },
      hiddenNodes: ["hidden"],
      nodeTitles: { custom: "角色图" },
    });

    expect(loadCanvasLayout("project-1").custom).toEqual({ x: 1, y: 2 });
    expect(loadHiddenCanvasNodes("project-1")).toEqual(["hidden"]);
    expect(loadCanvasNodeTitles("project-1")).toEqual({ custom: "角色图" });
  });
});
