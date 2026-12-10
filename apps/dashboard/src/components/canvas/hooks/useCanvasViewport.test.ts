import { describe, expect, it } from "vitest";

import {
  canvasPanForWorldPoint,
  canvasPointFromClient,
  clampCanvasZoom,
} from "./useCanvasViewport";
import { ZOOM_MAX, ZOOM_MIN } from "@/lib/pipeline";

describe("canvas viewport geometry", () => {
  it("converts client coordinates into canvas coordinates", () => {
    expect(
      canvasPointFromClient({
        clientX: 224,
        clientY: 268,
        pan: { x: 24, y: 16 },
        zoom: 2,
      }),
    ).toEqual({ x: 100, y: 100 });
  });

  it("centers a world point in the viewport", () => {
    expect(
      canvasPanForWorldPoint({
        worldX: 300,
        worldY: 200,
        viewportWidth: 1200,
        viewportHeight: 800,
        zoom: 1.5,
      }),
    ).toEqual({ x: 150, y: 48 });
  });

  it("clamps and rounds zoom values", () => {
    expect(clampCanvasZoom(0)).toBe(ZOOM_MIN);
    expect(clampCanvasZoom(99)).toBe(ZOOM_MAX);
    expect(clampCanvasZoom(1.234)).toBe(1.23);
  });
});
