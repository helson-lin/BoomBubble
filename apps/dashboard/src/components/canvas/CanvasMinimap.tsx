import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
} from "react"
import { LocateFixed, Map as MapIcon } from "lucide-react"

import { useTheme } from "@/components/theme/ThemeProvider"
import { cn } from "@/lib/utils"
import type { FreeNodeKind } from "@/lib/freeCanvas"

export type MinimapNode = {
  id: string
  x: number
  y: number
  width: number
  height: number
  kind: FreeNodeKind
  selected?: boolean
  status?: "idle" | "running" | "success" | "failed"
}

export type MinimapEdge = {
  from: string
  to: string
}

type Bounds = {
  x: number
  y: number
  width: number
  height: number
}

const MAP_WIDTH = 280
const MAP_HEIGHT = 156
const MAP_PADDING = 12
const MIN_SCENE_WIDTH = 520
const MIN_SCENE_HEIGHT = 340

function sceneBounds(nodes: MinimapNode[], viewport: Bounds | null): Bounds {
  let minX: number
  let minY: number
  let maxX: number
  let maxY: number

  if (nodes.length) {
    minX = Math.min(...nodes.map((node) => node.x))
    minY = Math.min(...nodes.map((node) => node.y))
    maxX = Math.max(...nodes.map((node) => node.x + node.width))
    maxY = Math.max(...nodes.map((node) => node.y + node.height))
  } else {
    minX = -160
    minY = -80
    maxX = minX + MIN_SCENE_WIDTH
    maxY = minY + MIN_SCENE_HEIGHT
  }

  // Include the current viewport so its frame never overflows the map.
  if (viewport) {
    minX = Math.min(minX, viewport.x)
    minY = Math.min(minY, viewport.y)
    maxX = Math.max(maxX, viewport.x + viewport.width)
    maxY = Math.max(maxY, viewport.y + viewport.height)
  }

  const contentWidth = Math.max(1, maxX - minX)
  const contentHeight = Math.max(1, maxY - minY)
  const paddingX = Math.max(96, contentWidth * 0.16)
  const paddingY = Math.max(72, contentHeight * 0.2)

  return {
    x: Math.min(minX - paddingX, -80),
    y: Math.min(minY - paddingY, -48),
    width: Math.max(MIN_SCENE_WIDTH, contentWidth + paddingX * 2),
    height: Math.max(MIN_SCENE_HEIGHT, contentHeight + paddingY * 2),
  }
}

function cssVar(name: string, fallback: string) {
  if (typeof window === "undefined") return fallback
  const value = getComputedStyle(document.documentElement)
    .getPropertyValue(name)
    .trim()
  return value || fallback
}

function nodeFill(node: MinimapNode) {
  if (node.selected) return cssVar("--primary", "oklch(0.86 0.04 95 / 0.95)")
  if (node.status === "running") return cssVar("--warning", "oklch(0.78 0.12 85 / 0.9)")
  if (node.status === "success") return cssVar("--success", "oklch(0.72 0.12 155 / 0.82)")
  if (node.status === "failed") return cssVar("--destructive", "oklch(0.62 0.18 25 / 0.86)")
  if (
    node.kind === "gen_video" ||
    node.kind === "video_asset" ||
    node.kind === "publish_video"
  ) {
    return cssVar("--warning", "oklch(0.78 0.12 85 / 0.7)")
  }
  if (node.kind === "task") return cssVar("--primary", "oklch(0.86 0.04 95 / 0.62)")
  return cssVar("--minimap-node", "oklch(0.88 0.01 280 / 0.52)")
}

function nodeLabel(node: MinimapNode) {
  if (node.kind === "task") return "任务节点"
  if (node.kind === "image_asset") return "图片素材节点"
  if (node.kind === "video_asset") return "视频素材节点"
  if (node.kind === "gen_image") return "生图节点"
  if (node.kind === "gen_video") return "生视频节点"
  if (node.kind === "tts") return "TTS 节点"
  if (node.kind === "timeline") return "时间线节点"
  if (node.kind === "media_qa") return "媒体质检节点"
  if (node.kind === "variant_experiment") return "变体实验节点"
  if (node.kind === "publish_video") return "发布交付节点"
  if (["subtitle", "bgm"].includes(node.kind)) return "音频剪辑节点"
  if (["remove_background", "outpaint", "upscale", "inpaint"].includes(node.kind)) {
    return "素材处理节点"
  }
  return "文本节点"
}

export function CanvasMinimap({
  nodes,
  edges,
  pan,
  zoom,
  viewportRef,
  onNavigate,
  collapsed = false,
}: {
  nodes: MinimapNode[]
  edges?: MinimapEdge[]
  pan: { x: number; y: number }
  zoom: number
  viewportRef: RefObject<HTMLDivElement | null>
  onNavigate: (worldX: number, worldY: number) => void
  collapsed?: boolean
}) {
  // Re-read CSS vars for SVG paints when appearance flips.
  useTheme()
  const [draggingViewport, setDraggingViewport] = useState(false)
  const viewportDragRef = useRef<{
    pointerId: number
    startMapX: number
    startMapY: number
    startCenterX: number
    startCenterY: number
  } | null>(null)
  const [viewportSize, setViewportSize] = useState({ width: 0, height: 0 })

  useEffect(() => {
    const element = viewportRef.current
    if (!element) return
    const update = () =>
      setViewportSize({ width: element.clientWidth, height: element.clientHeight })
    update()
    const observer = new ResizeObserver(update)
    observer.observe(element)
    return () => observer.disconnect()
  }, [viewportRef])

  const viewportWorld = useMemo(() => {
    if (!viewportSize.width || !viewportSize.height) return null
    return {
      x: -pan.x / zoom,
      y: -(pan.y + 52) / zoom,
      width: viewportSize.width / zoom,
      height: viewportSize.height / zoom,
    }
  }, [pan, viewportSize, zoom])

  const liveBounds = useMemo(
    () => sceneBounds(nodes, nodes.length ? viewportWorld : null),
    [nodes, viewportWorld],
  )
  // Freeze the projection while dragging the viewport frame so nodes and
  // edges keep a stable scale; recompute once on release.
  const [dragBounds, setDragBounds] = useState<Bounds | null>(null)
  const bounds =
    draggingViewport && dragBounds ? dragBounds : liveBounds
  const mapScale = Math.min(
    (MAP_WIDTH - MAP_PADDING * 2) / bounds.width,
    (MAP_HEIGHT - MAP_PADDING * 2) / bounds.height,
  )
  const mapOffsetX = (MAP_WIDTH - bounds.width * mapScale) / 2
  const mapOffsetY = (MAP_HEIGHT - bounds.height * mapScale) / 2
  const projectX = (worldX: number) =>
    mapOffsetX + (worldX - bounds.x) * mapScale
  const projectY = (worldY: number) =>
    mapOffsetY + (worldY - bounds.y) * mapScale

  const viewportRect = nodes.length && viewportWorld
    ? {
        x: projectX(viewportWorld.x),
        y: projectY(viewportWorld.y),
        width: viewportWorld.width * mapScale,
        height: viewportWorld.height * mapScale,
      }
    : null

  const visibleViewportRect = viewportRect
    ? {
        x: Math.max(0, Math.min(MAP_WIDTH, viewportRect.x)),
        y: Math.max(0, Math.min(MAP_HEIGHT, viewportRect.y)),
        width: Math.min(
          MAP_WIDTH,
          Math.max(8, viewportRect.width),
        ),
        height: Math.min(
          MAP_HEIGHT,
          Math.max(8, viewportRect.height),
        ),
      }
    : null

  function mapPoint(event: ReactPointerEvent<HTMLDivElement>) {
    const rect = event.currentTarget.getBoundingClientRect()
    return {
      x: Math.max(0, Math.min(MAP_WIDTH, event.clientX - rect.left)),
      y: Math.max(0, Math.min(MAP_HEIGHT, event.clientY - rect.top)),
    }
  }

  function isInsideViewportFrame(x: number, y: number) {
    if (!visibleViewportRect) return false
    return (
      x >= visibleViewportRect.x &&
      x <= visibleViewportRect.x + visibleViewportRect.width &&
      y >= visibleViewportRect.y &&
      y <= visibleViewportRect.y + visibleViewportRect.height
    )
  }

  function navigateFromPointer(event: React.PointerEvent<HTMLDivElement>) {
    const { x: mapX, y: mapY } = mapPoint(event)
    onNavigate(
      bounds.x + (mapX - mapOffsetX) / mapScale,
      bounds.y + (mapY - mapOffsetY) / mapScale,
    )
  }

  function startMapPointer(event: ReactPointerEvent<HTMLDivElement>) {
    if (!nodes.length) return
    const point = mapPoint(event)
    if (!isInsideViewportFrame(point.x, point.y) || !viewportWorld) {
      navigateFromPointer(event)
      return
    }

    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    viewportDragRef.current = {
      pointerId: event.pointerId,
      startMapX: point.x,
      startMapY: point.y,
      startCenterX: viewportWorld.x + viewportWorld.width / 2,
      startCenterY: viewportWorld.y + viewportWorld.height / 2,
    }
    setDragBounds(liveBounds)
    setDraggingViewport(true)
  }

  function moveMapPointer(event: ReactPointerEvent<HTMLDivElement>) {
    const drag = viewportDragRef.current
    if (!drag || drag.pointerId !== event.pointerId) return
    event.preventDefault()
    const point = mapPoint(event)
    onNavigate(
      drag.startCenterX + (point.x - drag.startMapX) / mapScale,
      drag.startCenterY + (point.y - drag.startMapY) / mapScale,
    )
  }

  function endMapPointer(event: ReactPointerEvent<HTMLDivElement>) {
    const drag = viewportDragRef.current
    if (!drag || drag.pointerId !== event.pointerId) return
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId)
    }
    viewportDragRef.current = null
    setDraggingViewport(false)
    setDragBounds(null)
  }

  if (collapsed) return null

  return (
    <div
      className="minimap-panel w-[280px] overflow-hidden rounded-2xl border backdrop-blur-xl"
      onPointerDown={(event) => event.stopPropagation()}
    >
      <div className="flex h-8 items-center justify-between border-b border-border/70 px-2.5">
        <span className="flex items-center gap-1.5 text-[10px] font-medium text-foreground/85">
          <MapIcon className="size-3.5 text-primary" />
          画布小地图
        </span>
        <span className="font-mono text-[9px] tabular-nums text-muted-foreground/70">
          {nodes.length} 节点
        </span>
      </div>

      <div
        className={cn(
          "relative h-[156px] w-[280px] touch-none outline-none focus-visible:ring-2 focus-visible:ring-primary/60 focus-visible:ring-inset",
          nodes.length && draggingViewport
            ? "cursor-grabbing"
            : nodes.length
              ? "cursor-crosshair"
              : "cursor-default",
        )}
        role={nodes.length ? "button" : undefined}
        tabIndex={nodes.length ? 0 : undefined}
        aria-label={nodes.length ? "点击小地图定位画布" : "暂无画布节点"}
        onPointerDown={nodes.length ? startMapPointer : undefined}
        onPointerMove={draggingViewport ? moveMapPointer : undefined}
        onPointerUp={draggingViewport ? endMapPointer : undefined}
        onPointerCancel={draggingViewport ? endMapPointer : undefined}
        onKeyDown={
          nodes.length
            ? (event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault()
                  onNavigate(
                    bounds.x + (MAP_WIDTH / 2 - mapOffsetX) / mapScale,
                    bounds.y + (MAP_HEIGHT / 2 - mapOffsetY) / mapScale,
                  )
                }
              }
            : undefined
        }
      >
        <svg
          viewBox={`0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`}
          className="absolute inset-0 size-full"
          aria-hidden="true"
        >
          <rect
            x="0"
            y="0"
            width={MAP_WIDTH}
            height={MAP_HEIGHT}
            fill={cssVar("--minimap-scene", "oklch(0.1 0.01 280 / 0.62)")}
          />
          <path
            d={`M 0 ${MAP_HEIGHT / 2} H ${MAP_WIDTH} M ${MAP_WIDTH / 2} 0 V ${MAP_HEIGHT}`}
            stroke={cssVar("--minimap-grid", "oklch(1 0 0 / 0.05)")}
            strokeWidth="1"
          />
          {edges?.map((edge, index) => {
            const from = nodes.find((node) => node.id === edge.from)
            const to = nodes.find((node) => node.id === edge.to)
            if (!from || !to) return null
            return (
              <path
                key={`${edge.from}-${edge.to}-${index}`}
                d={`M ${projectX(from.x + from.width)} ${projectY(from.y + from.height / 2)} L ${projectX(to.x)} ${projectY(to.y + to.height / 2)}`}
                stroke={cssVar("--minimap-edge", "oklch(0.86 0.04 95 / 0.3)")}
                strokeWidth="1.2"
                fill="none"
                vectorEffect="non-scaling-stroke"
              />
            )
          })}
          {nodes.map((node) => {
            const width = Math.max(4, node.width * mapScale)
            const height = Math.max(3, node.height * mapScale)
            return (
              <rect
                key={node.id}
                x={projectX(node.x)}
                y={projectY(node.y)}
                width={width}
                height={height}
                rx="2"
                fill={nodeFill(node)}
                stroke={
                  node.selected
                    ? cssVar("--foreground", "oklch(0.96 0.005 95 / 0.95)")
                    : cssVar("--minimap-node-stroke", "oklch(1 0 0 / 0.18)")
                }
                strokeWidth={node.selected ? 1.5 : 0.7}
                vectorEffect="non-scaling-stroke"
              >
                <title>{nodeLabel(node)}</title>
              </rect>
            )
          })}
          {viewportRect && (
            <rect
              x={visibleViewportRect?.x ?? viewportRect.x}
              y={visibleViewportRect?.y ?? viewportRect.y}
              width={visibleViewportRect?.width ?? Math.max(8, viewportRect.width)}
              height={visibleViewportRect?.height ?? Math.max(8, viewportRect.height)}
              rx="2"
              fill={cssVar("--minimap-viewport-fill", "oklch(0.86 0.04 95 / 0.06)")}
              stroke={cssVar(
                "--minimap-viewport-stroke",
                "oklch(0.86 0.04 95 / 0.9)",
              )}
              strokeWidth={draggingViewport ? 2 : 1.4}
              vectorEffect="non-scaling-stroke"
            />
          )}
        </svg>
        {!nodes.length && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-1.5 text-muted-foreground/60">
            <LocateFixed className="size-4" />
            <span className="text-[10px]">暂无节点</span>
          </div>
        )}
      </div>
    </div>
  )
}
