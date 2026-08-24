import type {
  NodeMediaPreview,
  NodeVisualStatus,
} from "@/components/canvas/PipelineNode";
import type { FreeNode } from "@/lib/freeCanvas";

type AgentCanvasSourceNode = {
  id: string;
  title: string;
  subtitle?: string;
};

type WorkflowPlan = {
  nodes?: Array<{
    task_name?: unknown;
    depends_on?: unknown;
  }>;
};

function canvasNodeStatus(status: NodeVisualStatus): FreeNode["status"] {
  if (status === "running" || status === "active") return "running";
  if (status === "success" || status === "ready") return "success";
  if (status === "failed") return "failed";
  return "idle";
}

export function buildAgentCanvasGraph({
  nodes,
  titles,
  statusById,
  workflowPlan,
  positionForNode,
  mediaForNode,
  thumbnailForNode,
  messageForNode,
}: {
  nodes: AgentCanvasSourceNode[];
  titles: Record<string, string>;
  statusById: Record<string, NodeVisualStatus>;
  workflowPlan?: WorkflowPlan | null;
  positionForNode: (id: string) => { x: number; y: number };
  mediaForNode: (id: string) => NodeMediaPreview | null;
  thumbnailForNode: (id: string) => string | null;
  messageForNode: (id: string) => string | null;
}): { nodes: FreeNode[]; edges: Array<{ from: string; to: string }> } {
  const canvasNodes = nodes.map((node): FreeNode => {
    const position = positionForNode(node.id);
    const media = mediaForNode(node.id);
    const thumbnail = thumbnailForNode(node.id);
    return {
      id: node.id,
      kind: "task",
      taskName: node.id,
      title: titles[node.id] || node.title,
      subtitle: node.subtitle,
      x: position.x,
      y: position.y,
      prompt: "",
      content: undefined,
      status: canvasNodeStatus(statusById[node.id] || "idle"),
      message: messageForNode(node.id) || undefined,
      previewUrl: thumbnail || media?.urls?.[0] || null,
      previewKind:
        media?.kind === "video"
          ? "video"
          : thumbnail || media?.urls?.length
            ? "image"
            : null,
    };
  });

  const visible = new Set(nodes.map((node) => node.id));
  const edges: Array<{ from: string; to: string }> = [];
  for (const node of workflowPlan?.nodes || []) {
    const to = String(node.task_name || "");
    if (!visible.has(to)) continue;
    const dependencies = Array.isArray(node.depends_on) ? node.depends_on : [];
    for (const dependency of dependencies) {
      const from = String(dependency);
      if (visible.has(from)) edges.push({ from, to });
    }
  }

  return { nodes: canvasNodes, edges };
}
