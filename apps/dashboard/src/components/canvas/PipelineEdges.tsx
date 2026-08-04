import {
  CANVAS_NODES,
  type CanvasNodeDef,
  type NodePos,
  nodePosition,
  nodeSize,
} from "@/lib/pipeline"
import type { NodeVisualStatus } from "./PipelineNode"

function edgeActive(
  fromId: string,
  toId: string,
  statusMap: Record<string, NodeVisualStatus>,
) {
  const from = statusMap[fromId]
  const to = statusMap[toId]
  const fromDone =
    from === "success" || from === "ready" || from === "skipped"
  const toHot =
    to === "running" ||
    to === "active" ||
    to === "success" ||
    to === "ready"
  return fromDone || toHot
}

function posOf(
  id: string,
  layout: Record<string, NodePos> | undefined,
  nodes: CanvasNodeDef[],
): NodePos {
  if (layout?.[id]) return layout[id]
  const n = nodes.find((x) => x.id === id) || CANVAS_NODES.find((x) => x.id === id)
  if (!n) return { x: 0, y: 0 }
  return nodePosition(n.col, n.row)
}

export function PipelineEdges({
  statusMap,
  layout,
  nodes = CANVAS_NODES,
}: {
  statusMap: Record<string, NodeVisualStatus>
  layout?: Record<string, NodePos>
  nodes?: CanvasNodeDef[]
}) {
  const paths: { key: string; d: string; active: boolean }[] = []

  for (const node of nodes) {
    const to = posOf(node.id, layout, nodes)
    const toSize = nodeSize(node.id)
    for (const pid of node.parents) {
      const from = posOf(pid, layout, nodes)
      const fromSize = nodeSize(pid)
      const x1 = from.x + fromSize.w
      const y1 = from.y + fromSize.h / 2
      const x2 = to.x
      const y2 = to.y + toSize.h / 2
      const mx = (x1 + x2) / 2
      const d = `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`
      paths.push({
        key: `${pid}->${node.id}`,
        d,
        active: edgeActive(pid, node.id, statusMap),
      })
    }
  }

  return (
    <svg className="pointer-events-none absolute inset-0 size-full overflow-visible">
      <defs>
        <marker
          id="arrow"
          viewBox="0 0 10 10"
          refX="8"
          refY="5"
          markerWidth="6"
          markerHeight="6"
          orient="auto-start-reverse"
        >
          <path d="M 0 0 L 10 5 L 0 10 z" fill="oklch(1 0 0 / 0.25)" />
        </marker>
        <marker
          id="arrow-active"
          viewBox="0 0 10 10"
          refX="8"
          refY="5"
          markerWidth="6"
          markerHeight="6"
          orient="auto-start-reverse"
        >
          <path d="M 0 0 L 10 5 L 0 10 z" fill="oklch(0.86 0.04 95 / 0.85)" />
        </marker>
      </defs>
      {paths.map((p) => (
        <path
          key={p.key}
          d={p.d}
          fill="none"
          strokeWidth={p.active ? 2.2 : 1.5}
          className={
            p.active
              ? "stroke-[oklch(0.86_0.04_95/0.55)]"
              : "stroke-[oklch(1_0_0/0.12)]"
          }
          markerEnd={p.active ? "url(#arrow-active)" : "url(#arrow)"}
        />
      ))}
    </svg>
  )
}
