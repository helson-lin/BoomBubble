import {
  isMediaAssetNode,
  type FreeEdge,
  type FreeGraph,
  type FreeNode,
} from "@/lib/freeCanvas";
import type { RunStatus } from "@/lib/runStatus";

export const CANVAS_P0_CONTROLS_CLASSNAME =
  "absolute right-2 top-14 z-40 flex items-start gap-2 sm:right-4 sm:top-4 lg:right-[29rem]";

export type FreeNodeRunRecord = {
  id: string;
  createdAt: string;
  status: "success" | "failed";
  inputFingerprint: string;
  provider?: string | null;
  model?: string | null;
  configVersion?: number;
  message?: string;
  variants?: Array<{
    id: string;
    status?: "idle" | "running" | "success" | "failed";
    previewUrl?: string | null;
    previewKind?: "image" | "video" | "audio" | null;
    outputUri?: string | null;
    remoteUrl?: string | null;
    artifactId?: string | null;
    prompt?: string;
  }>;
  selectedVariantId?: string | null;
  artifactIds?: string[];
  outputUri?: string | null;
  remoteUrl?: string | null;
  previewKind?: "image" | "video" | "audio" | null;
  content?: string | null;
  taskId?: string | null;
  durationMs?: number | null;
  costCny?: number | null;
  snapshot?: {
    request?: Record<string, unknown>;
    provider?: Record<string, unknown>;
    upstream?: Record<string, unknown>;
  };
};

export type CanvasP0Node = FreeNode & {
  locked?: boolean;
  inputFingerprint?: string;
  cacheHit?: boolean;
  cacheSourceRunId?: string | null;
  runHistory?: FreeNodeRunRecord[];
};

const RUNTIME_FIELDS = new Set([
  "status",
  "message",
  "artifactIds",
  "previewUrl",
  "previewKind",
  "outputUri",
  "remoteUrl",
  "variants",
  "selectedVariantId",
  "inputFingerprint",
  "cacheHit",
  "cacheSourceRunId",
  "runHistory",
]);

export type CanvasEditableSnapshot = {
  nodes: CanvasP0Node[];
  edges: FreeEdge[];
};

export type CanvasLocalSnapshot = {
  schemaVersion: 1;
  projectKey: string;
  revision: number;
  savedAt: number;
  dirty?: boolean;
  graph: FreeGraph;
};

export type CanvasQueueItem = {
  nodeId: string;
  title: string;
  status: RunStatus;
  message?: string;
};

export type CanvasEstimate = {
  node_count: number;
  cost_cny: number | null;
  known_cost_cny: number;
  seconds: number | null;
  known_seconds: number;
  unknown_cost_nodes: number;
  unknown_time_nodes: number;
  approximate: true;
};

function editableNode(node: CanvasP0Node): CanvasP0Node {
  return Object.fromEntries(
    Object.entries(node).filter(([key]) => !RUNTIME_FIELDS.has(key)),
  ) as CanvasP0Node;
}

export function createEditableSnapshot(
  nodes: CanvasP0Node[],
  edges: FreeEdge[],
): CanvasEditableSnapshot {
  return {
    nodes: nodes.map((node) => structuredClone(editableNode(node))),
    edges: structuredClone(edges),
  };
}

export function restoreEditableSnapshot(
  snapshot: CanvasEditableSnapshot,
  currentNodes: CanvasP0Node[],
): CanvasEditableSnapshot {
  const runtimeById = new Map(
    currentNodes.map((node) => [
      node.id,
      Object.fromEntries(
        Object.entries(node).filter(([key]) => RUNTIME_FIELDS.has(key)),
      ),
    ]),
  );
  return {
    nodes: snapshot.nodes.map((node) => ({
      ...structuredClone(node),
      ...(runtimeById.get(node.id) || {}),
    })),
    edges: structuredClone(snapshot.edges),
  };
}

/** Preserve local configuration while accepting server-owned runtime output. */
export function mergeServerRuntimeGraph(
  local: FreeGraph,
  server: FreeGraph,
): FreeGraph {
  const editable = createEditableSnapshot(
    local.nodes as CanvasP0Node[],
    local.edges,
  );
  const restored = restoreEditableSnapshot(
    editable,
    server.nodes as CanvasP0Node[],
  );
  const localIds = new Set(restored.nodes.map((node) => node.id));
  return {
    ...server,
    nodes: [
      ...restored.nodes,
      ...(server.nodes as CanvasP0Node[]).filter(
        (node) => !localIds.has(node.id),
      ),
    ],
    edges: restored.edges,
    styleLock: local.styleLock || server.styleLock,
  };
}

export function snapshotKey(projectKey: string) {
  return `boombuble:canvas-p0:${projectKey}`;
}

export function readLocalSnapshot(
  projectKey: string,
): CanvasLocalSnapshot | null {
  try {
    const parsed = JSON.parse(
      localStorage.getItem(snapshotKey(projectKey)) || "null",
    ) as CanvasLocalSnapshot | null;
    if (
      !parsed ||
      parsed.schemaVersion !== 1 ||
      parsed.projectKey !== projectKey ||
      !Number.isFinite(parsed.savedAt) ||
      !parsed.graph ||
      !Array.isArray(parsed.graph.nodes) ||
      !Array.isArray(parsed.graph.edges)
    ) {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function writeLocalSnapshot(snapshot: CanvasLocalSnapshot) {
  localStorage.setItem(
    snapshotKey(snapshot.projectKey),
    JSON.stringify(snapshot),
  );
}

function descendants(rootIds: Set<string>, edges: FreeEdge[]) {
  const included = new Set(rootIds);
  let changed = true;
  while (changed) {
    changed = false;
    for (const edge of edges) {
      if (included.has(edge.from) && !included.has(edge.to)) {
        included.add(edge.to);
        changed = true;
      }
    }
  }
  return included;
}

function hasUsableOutput(node: CanvasP0Node) {
  if (
    (node.kind === "text" || node.kind === "subtitle") &&
    String(node.content || node.prompt || "").trim()
  ) {
    return true;
  }
  return Boolean(
    node.status === "success" &&
    (node.outputUri ||
      node.remoteUrl ||
      node.artifactIds?.length ||
      node.variants?.length),
  );
}

export function executionOrder(
  graph: FreeGraph,
  scope: "all" | "downstream" | "selected",
  rootIds: string[] = [],
): { nodeIds: string[]; blocked?: string } {
  const nodes = graph.nodes.filter(
    (node) => node.kind !== "task",
  ) as CanvasP0Node[];
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const unknownEdge = graph.edges.find(
    (edge) => !byId.has(edge.from) || !byId.has(edge.to),
  );
  if (unknownEdge)
    return { nodeIds: [], blocked: "画布包含失效连线，请先修复" };

  let included: Set<string>;
  if (scope === "all") included = new Set(nodes.map((node) => node.id));
  else if (scope === "downstream")
    included = descendants(new Set(rootIds), graph.edges);
  else included = new Set(rootIds);
  if (included.size === 0)
    return { nodeIds: [], blocked: "请先选择要运行的节点" };

  for (const edge of graph.edges) {
    if (!included.has(edge.to) || included.has(edge.from)) continue;
    const parent = byId.get(edge.from);
    if (!parent || !hasUsableOutput(parent)) {
      return {
        nodeIds: [],
        blocked: `外部依赖「${parent?.title || edge.from}」尚无可用结果`,
      };
    }
  }
  for (const nodeId of included) {
    const node = byId.get(nodeId);
    if (node?.locked && !hasUsableOutput(node)) {
      return { nodeIds: [], blocked: `锁定节点「${node.title}」尚无可用结果` };
    }
  }

  const runnable = new Set(
    [...included].filter((id) => {
      const node = byId.get(id);
      return node && !node.locked && !isMediaAssetNode(node.kind);
    }),
  );
  const indegree = new Map([...runnable].map((id) => [id, 0]));
  for (const edge of graph.edges) {
    if (runnable.has(edge.from) && runnable.has(edge.to)) {
      indegree.set(edge.to, (indegree.get(edge.to) || 0) + 1);
    }
  }
  const order: string[] = [];
  const ready = [...runnable]
    .filter((id) => indegree.get(id) === 0)
    .sort(
      (a, b) =>
        nodes.findIndex((node) => node.id === a) -
        nodes.findIndex((node) => node.id === b),
    );
  while (ready.length) {
    const id = ready.shift()!;
    order.push(id);
    for (const edge of graph.edges) {
      if (edge.from !== id || !runnable.has(edge.to)) continue;
      const next = (indegree.get(edge.to) || 0) - 1;
      indegree.set(edge.to, next);
      if (next === 0) ready.push(edge.to);
    }
  }
  if (order.length !== runnable.size) {
    return { nodeIds: [], blocked: "画布存在循环依赖，无法批量运行" };
  }
  return { nodeIds: order };
}

export function unknownEstimate(nodeCount: number): CanvasEstimate {
  return {
    node_count: nodeCount,
    cost_cny: null,
    known_cost_cny: 0,
    seconds: null,
    known_seconds: 0,
    unknown_cost_nodes: nodeCount,
    unknown_time_nodes: nodeCount,
    approximate: true,
  };
}
