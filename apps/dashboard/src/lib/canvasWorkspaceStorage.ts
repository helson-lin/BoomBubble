import {
  normalizeFreeGraph,
  selectFreeGraphRecovery,
} from "@/lib/canvasGraphHydration";
import { readLocalSnapshot } from "@/lib/canvasP0";
import type { FreeEdge, FreeGraph, FreeNode } from "@/lib/freeCanvas";
import { defaultNodeLayout, type NodePos } from "@/lib/pipeline";

export const canvasLayoutStorageKey = (id: string) =>
  `boombuble.canvas.layout.${id || "draft"}`;
export const canvasHiddenStorageKey = (id: string) =>
  `boombuble.canvas.hidden.${id || "draft"}`;
export const canvasGraphStorageKey = (id: string) =>
  `boombuble.canvas.free.${id || "draft"}`;
export const canvasTitlesStorageKey = (id: string) =>
  `boombuble.canvas.titles.${id || "draft"}`;

export function loadCanvasLayout(projectKey: string): Record<string, NodePos> {
  const base = defaultNodeLayout();
  try {
    const raw = localStorage.getItem(canvasLayoutStorageKey(projectKey));
    if (!raw) return base;
    return {
      ...base,
      ...(JSON.parse(raw) as Record<string, NodePos>),
    };
  } catch {
    return base;
  }
}

export function saveCanvasLayout(
  projectKey: string,
  layout: Record<string, NodePos>,
) {
  try {
    localStorage.setItem(
      canvasLayoutStorageKey(projectKey),
      JSON.stringify(layout),
    );
  } catch {
    // Local recovery must never block editing when storage is unavailable.
  }
}

export function saveLegacyCanvasGraph(
  projectKey: string,
  graph: FreeGraph,
) {
  try {
    localStorage.setItem(
      canvasGraphStorageKey(projectKey),
      JSON.stringify(graph),
    );
  } catch {
    // The server-backed persistence controller remains authoritative.
  }
}

export function saveCanvasViewState(
  projectKey: string,
  {
    layout,
    hiddenNodes,
    nodeTitles,
  }: {
    layout: Record<string, NodePos>;
    hiddenNodes: string[];
    nodeTitles: Record<string, string>;
  },
) {
  try {
    localStorage.setItem(
      canvasLayoutStorageKey(projectKey),
      JSON.stringify(layout),
    );
    localStorage.setItem(
      canvasHiddenStorageKey(projectKey),
      JSON.stringify(hiddenNodes),
    );
    localStorage.setItem(
      canvasTitlesStorageKey(projectKey),
      JSON.stringify(nodeTitles),
    );
  } catch {
    // Canvas editing remains available without local recovery storage.
  }
}

function loadLegacyCanvasGraph(projectKey: string): {
  nodes: FreeNode[];
  edges: FreeEdge[];
} {
  try {
    const raw = localStorage.getItem(canvasGraphStorageKey(projectKey));
    if (raw) return normalizeFreeGraph(JSON.parse(raw), projectKey);
  } catch {
    // Fall through to an empty graph when legacy recovery is malformed.
  }
  return { nodes: [], edges: [] };
}

export function loadRecoveredCanvasGraph(projectKey: string): {
  graph: FreeGraph;
  revision: number;
  dirty: boolean;
  source: "snapshot" | "legacy" | "none";
} {
  const recovery = readLocalSnapshot(projectKey);
  const snapshotGraph = recovery
    ? normalizeFreeGraph(recovery.graph, projectKey)
    : null;
  return selectFreeGraphRecovery({
    snapshotGraph,
    snapshotRevision: recovery?.revision,
    snapshotDirty: recovery?.dirty,
    legacyGraph: loadLegacyCanvasGraph(projectKey),
  });
}

export function loadHiddenCanvasNodes(projectKey: string): string[] {
  try {
    const raw = localStorage.getItem(canvasHiddenStorageKey(projectKey));
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) ? parsed.map(String) : [];
  } catch {
    return [];
  }
}

export function loadCanvasNodeTitles(
  projectKey: string,
): Record<string, string> {
  try {
    const raw = localStorage.getItem(canvasTitlesStorageKey(projectKey));
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === "object"
      ? (parsed as Record<string, string>)
      : {};
  } catch {
    return {};
  }
}
