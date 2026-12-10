import {
  createEditableSnapshot,
  restoreEditableSnapshot,
  type CanvasEditableSnapshot,
  type CanvasP0Node,
} from "@/lib/canvasP0";
import type { FreeEdge, FreeGraph } from "@/lib/freeCanvas";

const MAX_HISTORY_ENTRIES = 50;

export type CanvasEditHistoryAdapter = {
  getNodes: () => CanvasP0Node[];
  getEdges: () => FreeEdge[];
  onMutation: () => void;
  onRestore: (graph: FreeGraph) => void;
  onRestoreComplete?: () => void;
  onChange?: () => void;
};

export class CanvasEditHistoryController {
  private readonly undoStack: CanvasEditableSnapshot[] = [];
  private readonly redoStack: CanvasEditableSnapshot[] = [];
  private lastEdit: { key: string; at: number } | null = null;

  constructor(private readonly adapter: CanvasEditHistoryAdapter) {}

  get canUndo() {
    return this.undoStack.length > 0;
  }

  get canRedo() {
    return this.redoStack.length > 0;
  }

  remember(key: string, coalesceMs = 0) {
    const now = Date.now();
    this.adapter.onMutation();
    if (
      coalesceMs > 0 &&
      this.lastEdit?.key === key &&
      now - this.lastEdit.at < coalesceMs
    ) {
      this.lastEdit = { key, at: now };
      return;
    }

    if (this.undoStack.length >= MAX_HISTORY_ENTRIES) {
      this.undoStack.shift();
    }
    this.undoStack.push(
      createEditableSnapshot(
        this.adapter.getNodes(),
        this.adapter.getEdges(),
      ),
    );
    this.redoStack.length = 0;
    this.lastEdit = { key, at: now };
    this.adapter.onChange?.();
  }

  undo() {
    const snapshot = this.undoStack.pop();
    if (!snapshot) return false;
    this.redoStack.push(this.capture());
    this.restore(snapshot);
    return true;
  }

  redo() {
    const snapshot = this.redoStack.pop();
    if (!snapshot) return false;
    this.undoStack.push(this.capture());
    this.restore(snapshot);
    return true;
  }

  clear() {
    const changed = this.undoStack.length > 0 || this.redoStack.length > 0;
    this.undoStack.length = 0;
    this.redoStack.length = 0;
    this.lastEdit = null;
    if (changed) this.adapter.onChange?.();
  }

  private capture() {
    return createEditableSnapshot(
      this.adapter.getNodes(),
      this.adapter.getEdges(),
    );
  }

  private restore(snapshot: CanvasEditableSnapshot) {
    const restored = restoreEditableSnapshot(
      snapshot,
      this.adapter.getNodes(),
    );
    this.adapter.onMutation();
    this.adapter.onRestore({
      nodes: restored.nodes,
      edges: restored.edges,
      styleLock: restored.nodes.find((node) => node.styleLock)?.styleLock,
    });
    this.adapter.onRestoreComplete?.();
    this.lastEdit = null;
    this.adapter.onChange?.();
  }
}
