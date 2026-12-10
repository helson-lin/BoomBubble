export type AgentCanvasView = "react_canvas" | "legacy_pipeline";

export function resolveAgentCanvasView(
  metadata: Record<string, unknown> | null | undefined,
): AgentCanvasView {
  if (!metadata) return "react_canvas";
  return String(metadata.work_mode || "pipeline") === "pipeline"
    ? "legacy_pipeline"
    : "react_canvas";
}

export function shouldShowCanvasEmptyState(
  freeNodeCount: number,
  visibleLegacyNodeCount: number,
): boolean {
  return freeNodeCount === 0 && visibleLegacyNodeCount === 0;
}
