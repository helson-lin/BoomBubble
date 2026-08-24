import { useState, type RefObject } from "react";
import {
  Map as MapIcon,
  Minus,
  Plus,
  RotateCcw,
} from "lucide-react";

import {
  CanvasMinimap,
  type MinimapEdge,
  type MinimapNode,
} from "@/components/canvas/CanvasMinimap";
import type { CanvasPan } from "@/components/canvas/hooks/useCanvasViewport";
import { cn } from "@/lib/utils";

export function CanvasViewportControls({
  nodes,
  edges,
  pan,
  zoom,
  viewportRef,
  onNavigate,
  onZoomOut,
  onZoomIn,
  onReset,
}: {
  nodes: MinimapNode[];
  edges: MinimapEdge[];
  pan: CanvasPan;
  zoom: number;
  viewportRef: RefObject<HTMLDivElement | null>;
  onNavigate: (worldX: number, worldY: number) => void;
  onZoomOut: () => void;
  onZoomIn: () => void;
  onReset: () => void;
}) {
  const [minimapCollapsed, setMinimapCollapsed] = useState(true);

  return (
    <div className="absolute bottom-4 left-18 z-20 hidden flex-col items-start gap-2 sm:flex">
      <CanvasMinimap
        nodes={nodes}
        edges={edges}
        pan={pan}
        zoom={zoom}
        viewportRef={viewportRef}
        onNavigate={onNavigate}
        collapsed={minimapCollapsed}
      />
      <div className="flex w-[220px] items-center gap-2">
        <div className="glass-soft flex min-w-0 flex-1 flex-row items-center justify-between gap-0.5 rounded-xl border border-border p-1 shadow-[0_12px_36px_oklch(0_0_0/0.42)]">
          <button
            type="button"
            title="缩小"
            onClick={onZoomOut}
            className="flex size-9 items-center justify-center rounded-md text-foreground transition hover:bg-accent hover:text-accent-foreground"
          >
            <Minus className="size-4" />
          </button>
          <span className="min-w-[2.5rem] text-center text-[10px] font-medium tabular-nums text-muted-foreground">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            title="放大"
            onClick={onZoomIn}
            className="flex size-9 items-center justify-center rounded-md text-foreground transition hover:bg-accent hover:text-accent-foreground"
          >
            <Plus className="size-4" />
          </button>
          <span className="mx-0.5 h-4 w-px bg-border" />
          <button
            type="button"
            title="重置布局与缩放"
            onClick={onReset}
            className="flex size-9 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground"
          >
            <RotateCcw className="size-3.5" />
          </button>
        </div>
        <button
          type="button"
          title={minimapCollapsed ? "展开画布小地图" : "收起画布小地图"}
          aria-label={
            minimapCollapsed ? "展开画布小地图" : "收起画布小地图"
          }
          aria-expanded={!minimapCollapsed}
          onClick={() => setMinimapCollapsed((value) => !value)}
          className={cn(
            "flex size-10 items-center justify-center rounded-full border shadow-[0_12px_36px_oklch(0_0_0/0.42)] backdrop-blur-xl transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60",
            minimapCollapsed
              ? "border-border bg-muted text-muted-foreground hover:border-primary/45 hover:text-primary"
              : "border-primary/45 bg-primary/10 text-primary hover:bg-primary/15",
          )}
        >
          <MapIcon className="size-4" />
        </button>
      </div>
    </div>
  );
}
