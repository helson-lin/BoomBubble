import { describe, expect, it } from "vitest";

import {
  resolveAgentCanvasView,
  shouldShowCanvasEmptyState,
} from "@/lib/agentCanvasView";

describe("agent canvas compatibility view", () => {
  it("ignores stale workflow metadata for current Agent/free projects", () => {
    expect(
      resolveAgentCanvasView({
        work_mode: "agent",
        workflow_plan: { nodes: [{ task_name: "concept" }] },
      }),
    ).toBe("react_canvas");
    expect(resolveAgentCanvasView({ work_mode: "free" })).toBe("react_canvas");
  });

  it("keeps legacy projects readable and does not cover them with empty state", () => {
    expect(resolveAgentCanvasView({ work_mode: "pipeline" })).toBe(
      "legacy_pipeline",
    );
    expect(resolveAgentCanvasView({})).toBe("legacy_pipeline");
    expect(shouldShowCanvasEmptyState(0, 2)).toBe(false);
    expect(shouldShowCanvasEmptyState(0, 0)).toBe(true);
  });
});
