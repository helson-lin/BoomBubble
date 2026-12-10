import { useCallback, useRef, useState, type RefObject } from "react";

import { CanvasEditHistoryController } from "@/lib/canvasEditHistory";
import type { CanvasP0Node } from "@/lib/canvasP0";
import type { FreeEdge, FreeGraph } from "@/lib/freeCanvas";

export function useCanvasEditHistory({
  nodesRef,
  edgesRef,
  onMutation,
  onRestore,
  onRestoreComplete,
}: {
  nodesRef: RefObject<CanvasP0Node[]>;
  edgesRef: RefObject<FreeEdge[]>;
  onMutation: () => void;
  onRestore: (graph: FreeGraph) => void;
  onRestoreComplete?: () => void;
}) {
  const [, setVersion] = useState(0);
  const callbacksRef = useRef({ onMutation, onRestore, onRestoreComplete });
  callbacksRef.current = { onMutation, onRestore, onRestoreComplete };

  const [controller] = useState(
    () =>
      new CanvasEditHistoryController({
        getNodes: () => nodesRef.current,
        getEdges: () => edgesRef.current,
        onMutation: () => callbacksRef.current.onMutation(),
        onRestore: (graph) => callbacksRef.current.onRestore(graph),
        onRestoreComplete: () =>
          callbacksRef.current.onRestoreComplete?.(),
        onChange: () => setVersion((value) => value + 1),
      }),
  );

  return {
    canUndo: controller.canUndo,
    canRedo: controller.canRedo,
    rememberEdit: useCallback(
      (key: string, coalesceMs = 0) => controller.remember(key, coalesceMs),
      [controller],
    ),
    undo: useCallback(() => controller.undo(), [controller]),
    redo: useCallback(() => controller.redo(), [controller]),
    clear: useCallback(() => controller.clear(), [controller]),
  };
}
