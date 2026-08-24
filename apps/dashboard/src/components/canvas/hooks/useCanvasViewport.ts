import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
  type WheelEvent as ReactWheelEvent,
} from "react";

import { ZOOM_MAX, ZOOM_MIN, ZOOM_STEP } from "@/lib/pipeline";

export type CanvasPan = { x: number; y: number };

const DEFAULT_PAN: CanvasPan = { x: 24, y: 16 };
const DEFAULT_HEADER_OFFSET = 52;
const ZOOM_STORAGE_KEY = "boombuble.canvas.zoom";

export function clampCanvasZoom(value: number) {
  return Math.min(
    ZOOM_MAX,
    Math.max(ZOOM_MIN, Math.round(value * 100) / 100),
  );
}

export function canvasPointFromClient({
  clientX,
  clientY,
  pan,
  zoom,
  headerOffset = DEFAULT_HEADER_OFFSET,
}: {
  clientX: number;
  clientY: number;
  pan: CanvasPan;
  zoom: number;
  headerOffset?: number;
}) {
  return {
    x: (clientX - pan.x) / zoom,
    y: (clientY - pan.y - headerOffset) / zoom,
  };
}

export function canvasPanForWorldPoint({
  worldX,
  worldY,
  viewportWidth,
  viewportHeight,
  zoom,
  headerOffset = DEFAULT_HEADER_OFFSET,
}: {
  worldX: number;
  worldY: number;
  viewportWidth: number;
  viewportHeight: number;
  zoom: number;
  headerOffset?: number;
}): CanvasPan {
  return {
    x: viewportWidth / 2 - worldX * zoom,
    y: viewportHeight / 2 - headerOffset - worldY * zoom,
  };
}

function loadStoredZoom() {
  try {
    const value = Number(localStorage.getItem(ZOOM_STORAGE_KEY));
    if (Number.isFinite(value) && value >= ZOOM_MIN && value <= ZOOM_MAX) {
      return value;
    }
  } catch {
    // Storage can be unavailable in private or restricted browser contexts.
  }
  return 1;
}

export function useCanvasViewport({
  initialPan = DEFAULT_PAN,
  headerOffset = DEFAULT_HEADER_OFFSET,
}: {
  initialPan?: CanvasPan;
  headerOffset?: number;
} = {}) {
  const viewportRef = useRef<HTMLDivElement>(null);
  const canvasLayerRef = useRef<HTMLDivElement>(null);
  const [pan, setPan] = useState<CanvasPan>(initialPan);
  const [zoom, setZoom] = useState(loadStoredZoom);
  const panDragRef = useRef<{
    clientX: number;
    clientY: number;
    origin: CanvasPan;
  } | null>(null);
  const livePanRef = useRef(pan);
  const zoomRef = useRef(zoom);
  const panFrameRef = useRef<number | null>(null);

  livePanRef.current = pan;
  zoomRef.current = zoom;

  useEffect(() => {
    try {
      localStorage.setItem(ZOOM_STORAGE_KEY, String(zoom));
    } catch {
      // Zoom persistence is a convenience, not a prerequisite for the canvas.
    }
  }, [zoom]);

  useEffect(
    () => () => {
      if (panFrameRef.current !== null) {
        window.cancelAnimationFrame(panFrameRef.current);
      }
    },
    [],
  );

  const applyLayerTransform = useCallback(
    (nextPan: CanvasPan) => {
      const layer = canvasLayerRef.current;
      if (!layer) return;
      layer.style.transform = `translate(${nextPan.x}px, ${nextPan.y + headerOffset}px) scale(${zoomRef.current})`;
    },
    [headerOffset],
  );

  const queueLayerTransform = useCallback(
    (nextPan: CanvasPan) => {
      livePanRef.current = nextPan;
      if (panFrameRef.current !== null) return;
      panFrameRef.current = window.requestAnimationFrame(() => {
        panFrameRef.current = null;
        applyLayerTransform(livePanRef.current);
      });
    },
    [applyLayerTransform],
  );

  const startPan = useCallback(
    (event: ReactPointerEvent) => {
      panDragRef.current = {
        clientX: event.clientX,
        clientY: event.clientY,
        origin: pan,
      };
    },
    [pan],
  );

  const movePan = useCallback(
    (clientX: number, clientY: number) => {
      const drag = panDragRef.current;
      if (!drag) return false;
      queueLayerTransform({
        x: drag.origin.x + clientX - drag.clientX,
        y: drag.origin.y + clientY - drag.clientY,
      });
      return true;
    },
    [queueLayerTransform],
  );

  const finishPan = useCallback(() => {
    if (!panDragRef.current) return false;
    if (panFrameRef.current !== null) {
      window.cancelAnimationFrame(panFrameRef.current);
      panFrameRef.current = null;
    }
    applyLayerTransform(livePanRef.current);
    setPan(livePanRef.current);
    panDragRef.current = null;
    return true;
  }, [applyLayerTransform]);

  const onWheel = useCallback(
    (event: ReactWheelEvent) => {
      event.preventDefault();
      const viewport = viewportRef.current;

      if (event.ctrlKey || event.metaKey) {
        const currentZoom = zoomRef.current || 1;
        const direction = event.deltaY > 0 ? -1 : 1;
        const nextZoom = clampCanvasZoom(
          currentZoom + direction * ZOOM_STEP,
        );
        if (nextZoom === currentZoom) return;

        const rect = viewport?.getBoundingClientRect();
        const cursorX = event.clientX - (rect?.left ?? 0);
        const cursorY = event.clientY - (rect?.top ?? 0);
        setPan((currentPan) => {
          const world = canvasPointFromClient({
            clientX: cursorX,
            clientY: cursorY,
            pan: currentPan,
            zoom: currentZoom,
            headerOffset,
          });
          return {
            x: cursorX - world.x * nextZoom,
            y: cursorY - headerOffset - world.y * nextZoom,
          };
        });
        setZoom(nextZoom);
        return;
      }

      const deltaScale =
        event.deltaMode === 1
          ? 16
          : event.deltaMode === 2
            ? viewport?.clientHeight || window.innerHeight
            : 1;
      const deltaX = event.deltaX * deltaScale;
      const deltaY = event.deltaY * deltaScale;
      setPan((currentPan) =>
        event.shiftKey && Math.abs(deltaX) < Math.abs(deltaY)
          ? { x: currentPan.x - deltaY, y: currentPan.y }
          : {
              x: currentPan.x - deltaX,
              y: currentPan.y - deltaY,
            },
      );
    },
    [headerOffset],
  );

  const toCanvasPoint = useCallback(
    (clientX: number, clientY: number) =>
      canvasPointFromClient({
        clientX,
        clientY,
        pan,
        zoom,
        headerOffset,
      }),
    [headerOffset, pan, zoom],
  );

  const navigateTo = useCallback(
    (worldX: number, worldY: number) => {
      const viewport = viewportRef.current;
      if (!viewport) return;
      setPan(
        canvasPanForWorldPoint({
          worldX,
          worldY,
          viewportWidth: viewport.clientWidth,
          viewportHeight: viewport.clientHeight,
          zoom: zoomRef.current || 1,
          headerOffset,
        }),
      );
    },
    [headerOffset],
  );

  const zoomBy = useCallback((delta: number) => {
    setZoom((current) => clampCanvasZoom(current + delta));
  }, []);

  const resetViewport = useCallback(() => {
    setZoom(1);
    setPan(DEFAULT_PAN);
  }, []);

  return {
    viewportRef: viewportRef as RefObject<HTMLDivElement>,
    canvasLayerRef: canvasLayerRef as RefObject<HTMLDivElement>,
    pan,
    setPan,
    zoom,
    setZoom,
    getZoom: () => zoomRef.current || 1,
    startPan,
    movePan,
    finishPan,
    onWheel,
    toCanvasPoint,
    navigateTo,
    zoomBy,
    resetViewport,
  };
}
