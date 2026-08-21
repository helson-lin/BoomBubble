import { FreeNodeCard } from "@/components/canvas/FreeNodeCard"
import {
  freeNodePortPosition,
  wiredUpstreamText,
  type FreeNode,
} from "@/lib/freeCanvas"

/**
 * Agent-planned nodes rendered with the SAME FreeNodeCard component as free
 * nodes — one canvas language. Edges are read-only (driven by the workflow
 * plan), cards support drag / select / delete / measure like free nodes.
 */
export function AgentCanvasNodes({
  nodes,
  edges,
  selectedNode,
  marqueeIds = [],
  nodeHeights,
  onSelectNode,
  onDragStart,
  onDeleteNode,
  onMeasureNode,
  onPreview,
  onRenameNode,
}: {
  nodes: FreeNode[]
  edges: { from: string; to: string }[]
  selectedNode: string | null
  /** Node ids captured by the marquee — rendered with an outer outline. */
  marqueeIds?: string[]
  nodeHeights: Record<string, number>
  onSelectNode: (id: string) => void
  onDragStart: (e: React.PointerEvent, id: string) => void
  onDeleteNode: (id: string, title: string) => void
  onMeasureNode: (id: string, height: number) => void
  onPreview: (node: FreeNode) => void
  /** Persist a custom title for an agent-planned node. */
  onRenameNode: (id: string, title: string) => void
}) {
  return (
    <>
      {/* Read-only dependency edges (plan-driven, no wire editing) */}
      <svg className="pointer-events-none absolute inset-0 size-full overflow-visible">
        {edges.map((e) => {
          const a = nodes.find((n) => n.id === e.from)
          const b = nodes.find((n) => n.id === e.to)
          if (!a || !b) return null
          const from = freeNodePortPosition(
            a,
            nodeHeights[a.id] ?? 120,
            "out",
          )
          const to = freeNodePortPosition(
            b,
            nodeHeights[b.id] ?? 120,
            "in",
          )
          const x1 = from.x
          const y1 = from.y
          const x2 = to.x
          const y2 = to.y
          const mx = (x1 + x2) / 2
          const relatedToSelectedNode = Boolean(
            selectedNode && (e.from === selectedNode || e.to === selectedNode),
          )
          const dimmedByNodeSelection = Boolean(
            selectedNode && !relatedToSelectedNode,
          )
          return (
            <path
              key={`${e.from}-${e.to}`}
              d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`}
              fill="none"
              stroke={
                relatedToSelectedNode
                  ? "oklch(0.86 0.04 95 / 0.9)"
                  : "oklch(0.86 0.04 95 / 0.35)"
              }
              strokeWidth={relatedToSelectedNode ? 2.5 : 1.5}
              strokeDasharray={relatedToSelectedNode ? "5 9" : undefined}
              className={
                (dimmedByNodeSelection
                  ? "opacity-25 transition-opacity duration-150"
                  : "opacity-100 transition-opacity duration-150") +
                (relatedToSelectedNode ? " edge-flow" : "")
              }
            />
          )
        })}
      </svg>

      {nodes.map((n) => (
        <FreeNodeCard
          key={n.id}
          node={n}
          selected={selectedNode === n.id}
          marqueeSelected={marqueeIds.includes(n.id)}
          onSelect={() => onSelectNode(n.id)}
          onDragStart={(e) => onDragStart(e, n.id)}
          onDelete={() => onDeleteNode(n.id, n.title)}
          onMeasure={(h) => onMeasureNode(n.id, h)}
          onPreview={() => onPreview(n)}
          onRename={(title) => onRenameNode(n.id, title)}
          upstreamText={wiredUpstreamText(nodes, edges, n.id)}
        />
      ))}
    </>
  )
}
