import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { createPortal } from "react-dom"
import {
  Film,
  Image as ImageIcon,
  Maximize2,
  Pause,
  Play,
  Plus,
  Trash2,
  X,
} from "lucide-react"

import { InlineTitle } from "@/components/ui/inline-title"
import { DotMatrixLoader } from "@/components/ui/dot-matrix-loader"
import { AutoTextarea } from "@/components/ui/auto-textarea"
import { Button } from "@/components/ui/button"
import { Select } from "@/components/ui/select"
import {
  artifactContentUrl,
  runFreeNode,
  saveFreeGraph,
  type ArtifactOut,
  type MediaModelItem,
} from "@/lib/api"
import {
  ASPECT_OPTIONS,
  FREE_NODE_H,
  FREE_NODE_W,
  canConnect,
  createFreeNode,
  freeCanvasSize,
  parentIds,
  type FreeGraph,
  type FreeNode,
  type FreeNodeKind,
} from "@/lib/freeCanvas"
import { resolveCanvasPorts } from "@/lib/canvasPorts"
import { cn } from "@/lib/utils"
import { buildCanvasNodeRunRequest } from "@/lib/canvasExecution"
import {
  aspectRatioLabel,
  preferredVideoParameters,
  videoAspectRatios,
  videoDurationOptions,
} from "@/lib/videoModelCapabilities"

type WireState = { from: string; x: number; y: number }
type SpawnMenu = {
  x: number
  y: number
  sx: number
  sy: number
  from: string
}

function FreeEdges({ graph, wire }: { graph: FreeGraph; wire: WireState | null }) {
  const paths: { key: string; d: string; draft?: boolean }[] = []
  for (const e of graph.edges) {
    const a = graph.nodes.find((n) => n.id === e.from)
    const b = graph.nodes.find((n) => n.id === e.to)
    if (!a || !b) continue
    const x1 = a.x + FREE_NODE_W
    const y1 = a.y + FREE_NODE_H / 2
    const x2 = b.x
    const y2 = b.y + FREE_NODE_H / 2
    const mx = (x1 + x2) / 2
    paths.push({
      key: e.id,
      d: `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`,
    })
  }
  if (wire) {
    const a = graph.nodes.find((n) => n.id === wire.from)
    if (a) {
      const x1 = a.x + FREE_NODE_W
      const y1 = a.y + FREE_NODE_H / 2
      const mx = (x1 + wire.x) / 2
      paths.push({
        key: "draft",
        draft: true,
        d: `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${wire.y}, ${wire.x} ${wire.y}`,
      })
    }
  }
  return (
    <svg className="pointer-events-none absolute inset-0 size-full overflow-visible">
      {paths.map((p) => (
        <path
          key={p.key}
          d={p.d}
          fill="none"
          stroke={
            p.draft ? "oklch(0.86 0.04 95 / 0.85)" : "oklch(1 0 0 / 0.28)"
          }
          strokeWidth={2}
          strokeDasharray={p.draft ? "5 4" : undefined}
        />
      ))}
    </svg>
  )
}

function PreviewLightbox({
  url,
  kind,
  title,
  onClose,
}: {
  url: string
  kind: "image" | "video"
  title: string
  onClose: () => void
}) {
  const videoRef = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    const prev = document.body.style.overflow
    document.body.style.overflow = "hidden"
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault()
        e.stopPropagation()
        onClose()
      }
    }
    // capture phase so canvas handlers can't swallow Escape
    window.addEventListener("keydown", onKey, true)
    return () => {
      document.body.style.overflow = prev
      window.removeEventListener("keydown", onKey, true)
    }
  }, [onClose])

  // Portal to body — avoids being trapped by ancestor overflow/stacking
  return createPortal(
    <div
      className="fixed inset-0 z-[200] flex flex-col bg-black/90"
      role="dialog"
      aria-modal="true"
      aria-label={title || "预览"}
    >
      {/* Full-screen dimmer — click anywhere outside media to close */}
      <button
        type="button"
        className="absolute inset-0 cursor-default"
        aria-label="关闭预览"
        onClick={onClose}
      />
      <div className="relative z-10 flex shrink-0 items-center justify-between gap-3 px-4 py-3">
        <p className="min-w-0 truncate text-sm text-white/90">{title}</p>
        <div className="flex shrink-0 items-center gap-2">
          <span className="hidden text-[11px] text-white/40 sm:inline">
            Esc 或点击空白关闭
          </span>
          <button
            type="button"
            className="flex size-9 items-center justify-center rounded-full bg-white/10 text-white transition hover:bg-white/20"
            onClick={(e) => {
              e.stopPropagation()
              onClose()
            }}
            aria-label="关闭"
          >
            <X className="size-4" />
          </button>
        </div>
      </div>
      <div className="relative z-10 flex min-h-0 flex-1 items-center justify-center p-4 pointer-events-none">
        {kind === "video" ? (
          <video
            ref={videoRef}
            src={url}
            controls
            autoPlay
            playsInline
            className="pointer-events-auto max-h-full max-w-full rounded-lg shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          />
        ) : (
          <img
            src={url}
            alt=""
            className="pointer-events-auto max-h-full max-w-full rounded-lg object-contain shadow-2xl"
            onClick={(e) => e.stopPropagation()}
            draggable={false}
          />
        )}
      </div>
    </div>,
    document.body,
  )
}

function NodeTypeMenu({
  menu,
  onPick,
  onClose,
}: {
  menu: SpawnMenu
  onPick: (kind: FreeNodeKind) => void
  onClose: () => void
}) {
  return (
    <div
      className="fixed z-50 w-52 overflow-hidden rounded-md border border-white/12 bg-[oklch(0.16_0.012_280/0.96)] shadow-2xl backdrop-blur-xl"
      style={{ left: menu.sx, top: menu.sy }}
      onPointerDown={(e) => e.stopPropagation()}
      onClick={(e) => e.stopPropagation()}
    >
      <div className="flex items-center justify-between border-b border-white/8 px-2.5 py-1.5">
        <span className="text-[10px] text-muted-foreground">添加节点</span>
        <button type="button" className="rounded p-0.5 hover:bg-white/10" onClick={onClose}>
          <X className="size-3.5" />
        </button>
      </div>
      <div className="p-1">
        {(
          [
            { kind: "gen_image" as const, label: "生图", Icon: ImageIcon },
            { kind: "gen_video" as const, label: "生成视频", Icon: Film },
          ] as const
        ).map((o) => (
          <button
            key={o.kind}
            type="button"
            className="flex w-full items-center gap-2 rounded-md px-2 py-2 text-left hover:bg-white/8"
            onClick={() => onPick(o.kind)}
          >
            <span className="flex size-7 items-center justify-center rounded-md bg-muted">
              <o.Icon className="size-3.5" />
            </span>
            <span className="text-[12px] font-medium">{o.label}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

function FreeNodeCard({
  node,
  selected,
  wireActive,
  imageModels,
  videoModels,
  onSelect,
  onDragStart,
  onWireStart,
  onRun,
  onDelete,
  onChange,
  onPreview,
}: {
  node: FreeNode
  selected: boolean
  wireActive: boolean
  imageModels: MediaModelItem[]
  videoModels: MediaModelItem[]
  onSelect: () => void
  onDragStart: (e: React.PointerEvent, id: string) => void
  onWireStart: (e: React.PointerEvent, id: string) => void
  onRun: (id: string) => void
  onDelete: (id: string) => void
  onChange: (id: string, patch: Partial<FreeNode>) => void
  onPreview: (node: FreeNode) => void
}) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [playing, setPlaying] = useState(false)
  const running = node.status === "running"
  const ok = node.status === "success"
  const bad = node.status === "failed"
  const Icon = node.kind === "gen_image" ? ImageIcon : Film
  const models = node.kind === "gen_image" ? imageModels : videoModels
  const selectedVideoModel =
    node.kind === "gen_video"
      ? videoModels.find((model) => model.id === node.model) || videoModels[0]
      : undefined
  const videoRatios = videoAspectRatios(selectedVideoModel)
  const videoDurations = videoDurationOptions(
    selectedVideoModel,
    node.videoResolution,
  )

  function toggleVideo(e: React.MouseEvent) {
    e.stopPropagation()
    const v = videoRef.current
    if (!v) {
      onPreview(node)
      return
    }
    if (v.paused) {
      void v.play().then(() => setPlaying(true)).catch(() => onPreview(node))
    } else {
      v.pause()
      setPlaying(false)
    }
  }

  return (
    <div
      data-free-node={node.id}
      style={{ left: node.x, top: node.y, width: FREE_NODE_W, height: FREE_NODE_H }}
      className={cn(
        "glass-soft absolute flex cursor-grab flex-col overflow-hidden rounded-md",
        "touch-none select-none border transition",
        selected && "z-20 border-primary ring-2 ring-primary/35",
        wireActive && "ring-2 ring-primary/50",
        running && "border-[color:var(--warning)]/70",
        ok && "border-[color:var(--success)]/50",
        bad && "border-destructive/70",
      )}
      onPointerDown={(e) => {
        if (e.button !== 0) return
        if ((e.target as HTMLElement).closest("[data-port],[data-no-drag]"))
          return
        e.stopPropagation()
        onDragStart(e, node.id)
      }}
      onClick={(e) => {
        e.stopPropagation()
        onSelect()
      }}
    >
      {/* Header */}
      <div className="flex shrink-0 items-center gap-1.5 border-b border-white/6 px-2 py-1">
        <div className="flex size-5 items-center justify-center rounded-md bg-muted text-muted-foreground">
          <Icon className="size-3" />
        </div>
        <InlineTitle
          value={node.title}
          onRename={(title) => onChange(node.id, { title })}
          className="min-w-0 flex-1 text-[11px] font-semibold"
        />
        {node.previewUrl && (
          <button
            type="button"
            data-no-drag
            title="放大预览"
            className="rounded p-0.5 text-muted-foreground hover:bg-white/10"
            onClick={(e) => {
              e.stopPropagation()
              onPreview(node)
            }}
          >
            <Maximize2 className="size-3" />
          </button>
        )}
        <button
          type="button"
          data-no-drag
          title="删除"
          className="rounded p-0.5 text-muted-foreground hover:bg-white/10"
          onClick={(e) => {
            e.stopPropagation()
            onDelete(node.id)
          }}
        >
          <Trash2 className="size-3" />
        </button>
      </div>

      {/* Preview */}
      <div
        className="group/prev relative min-h-0 flex-1 cursor-pointer bg-black/55"
        data-no-drag
        onClick={(e) => {
          e.stopPropagation()
          if (node.previewKind === "video" && node.previewUrl) toggleVideo(e)
          else if (node.previewUrl) onPreview(node)
        }}
      >
        {node.previewUrl ? (
          node.previewKind === "video" ? (
            <>
              <video
                ref={videoRef}
                src={node.previewUrl}
                className="pointer-events-none absolute inset-0 size-full object-contain"
                muted
                loop
                playsInline
                preload="metadata"
                onPlay={() => setPlaying(true)}
                onPause={() => setPlaying(false)}
              />
              <div
                className={cn(
                  "pointer-events-none absolute inset-0 flex items-center justify-center transition",
                  playing
                    ? "opacity-0 group-hover/prev:bg-black/25 group-hover/prev:opacity-100"
                    : "bg-black/30 opacity-100",
                )}
              >
                <span className="flex size-8 items-center justify-center rounded-full border border-white/20 bg-black/55 text-white">
                  {playing ? (
                    <Pause className="size-3.5 fill-current" />
                  ) : (
                    <Play className="size-3.5 translate-x-px fill-current" />
                  )}
                </span>
              </div>
            </>
          ) : node.previewKind === "audio" ? (
            <audio
              src={node.previewUrl}
              controls
              preload="metadata"
              className="absolute inset-x-2 top-1/2 w-[calc(100%-1rem)] -translate-y-1/2"
              onClick={(e) => e.stopPropagation()}
            />
          ) : (
            <img
              src={node.previewUrl}
              alt=""
              className="pointer-events-none absolute inset-0 size-full object-contain"
              draggable={false}
            />
          )
        ) : (
          <div className="flex size-full flex-col items-center justify-center gap-1 text-muted-foreground">
            <Icon className="size-6 opacity-35" />
            <span className="text-[10px]">
              {node.kind === "gen_video" ? "需上游生图" : "待生成"}
            </span>
          </div>
        )}
        <div
          data-port="in"
          className="pointer-events-none absolute left-0 top-1/2 z-10 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-primary/70 bg-background"
        />
        <button
          type="button"
          data-port="out"
          title="拖出连线"
          className="absolute right-0 top-1/2 z-10 size-3.5 translate-x-1/2 -translate-y-1/2 cursor-crosshair rounded-full border-2 border-primary bg-primary shadow shadow-primary/40 hover:scale-125"
          onPointerDown={(e) => {
            e.stopPropagation()
            e.preventDefault()
            onWireStart(e, node.id)
          }}
        />
      </div>

      {/* Params + prompt + run */}
      <div className="shrink-0 space-y-1 border-t border-white/6 p-1.5" data-no-drag>
        <div className="grid grid-cols-2 gap-1">
          <Select
            value={node.model || models[0]?.id || ""}
            onChange={(v) => {
              const selectedModel = models.find((model) => model.id === v)
              onChange(node.id, {
                model: v,
                ...(node.kind === "gen_video"
                  ? preferredVideoParameters(selectedModel, node)
                  : {}),
              })
            }}
            options={(models.length
              ? models
              : [{ id: node.model || "", label: node.model || "默认" }]
            ).map((m) => ({ value: m.id, label: m.label }))}
            title="模型"
            ariaLabel="模型"
          />
          {(node.kind !== "gen_video" || videoRatios.length > 0) && (
            <Select
              value={node.aspectRatio || videoRatios[0] || "9:16"}
              onChange={(v) => onChange(node.id, { aspectRatio: v })}
              options={
                node.kind === "gen_video"
                  ? videoRatios.map((ratio) => ({
                      value: ratio,
                      label: aspectRatioLabel(ratio),
                    }))
                  : ASPECT_OPTIONS.map((a) => ({
                      value: a.id,
                      label: a.label,
                    }))
              }
              title="比例"
              ariaLabel="画面比例"
            />
          )}
        </div>
        {node.kind === "gen_video" && (
          <Select
            value={String(node.durationSec || 10)}
            onChange={(v) => onChange(node.id, { durationSec: Number(v) })}
            options={videoDurations.map((d) => ({
              value: String(d),
              label: `${d}s`,
            }))}
            title="时长"
            ariaLabel="时长"
          />
        )}
        <AutoTextarea
          value={node.kind === "text" ? node.content ?? node.prompt : node.prompt}
          onChange={(e) =>
            onChange(
              node.id,
              node.kind === "text"
                ? { content: e.target.value }
                : { prompt: e.target.value },
            )
          }
          minRows={1}
          maxRows={3}
          placeholder={
            node.kind === "text"
              ? "输入文本内容…"
              : node.kind === "tts"
                ? "输入配音文本…"
                : node.kind === "gen_video"
                  ? "视频 prompt…"
                  : "生图 prompt…"
          }
          className="w-full rounded-md border border-input bg-black/30 px-1.5 py-1 text-[10px] leading-snug"
          onClick={(e) => e.stopPropagation()}
        />
        <Button
          type="button"
          size="sm"
          className="h-6 w-full gap-1 text-[10px]"
          disabled={
            running ||
            (node.kind !== "tts" &&
              !(node.kind === "text"
                ? node.content?.trim() || node.prompt.trim()
                : node.prompt.trim()))
          }
          onClick={(e) => {
            e.stopPropagation()
            onRun(node.id)
          }}
        >
          {running ? (
            <DotMatrixLoader size={3} />
          ) : (
            <Play className="size-3" />
          )}
          {running ? "运行中" : "运行"}
        </Button>
        {node.message && (
          <p className="line-clamp-1 text-[10px] text-muted-foreground">
            {node.message}
          </p>
        )}
      </div>
    </div>
  )
}

export function FreeCanvas({
  jobId,
  artifacts,
  graph,
  onGraphChange,
  imageModel,
  videoModel,
  imageModels = [],
  videoModels = [],
  imageChannels = [],
  videoChannels = [],
}: {
  jobId: string
  artifacts: ArtifactOut[]
  graph: FreeGraph
  onGraphChange: (g: FreeGraph) => void
  imageModel?: string
  videoModel?: string
  imageModels?: MediaModelItem[]
  videoModels?: MediaModelItem[]
  imageChannels?: { id: string; label: string }[]
  videoChannels?: { id: string; label: string }[]
}) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [wire, setWire] = useState<WireState | null>(null)
  const [spawnMenu, setSpawnMenu] = useState<SpawnMenu | null>(null)
  const [lightbox, setLightbox] = useState<{
    url: string
    kind: "image" | "video"
    title: string
  } | null>(null)
  const graphRef = useRef(graph)
  // Keep ref in sync when parent hydrates graph (job open) — but persist()
  // also writes here first so concurrent node updates never lose each other.
  useEffect(() => {
    graphRef.current = graph
  }, [graph])

  const drag = useRef<{
    id: string
    ox: number
    oy: number
    nx: number
    ny: number
  } | null>(null)

  const size = useMemo(() => freeCanvasSize(graph), [graph])

  const imgModels = imageModels.length
    ? imageModels
    : imageModel
      ? [{ id: imageModel, label: imageModel }]
      : []
  const vidModels = videoModels.length
    ? videoModels
    : videoModel
      ? [{ id: videoModel, label: videoModel }]
      : []
  const defaultVideoParameters = preferredVideoParameters(
    vidModels.find((model) => model.id === videoModel) || vidModels[0],
  )

  const toCanvas = useCallback((clientX: number, clientY: number) => {
    const el = scrollRef.current
    if (!el) return { x: clientX, y: clientY }
    const rect = el.getBoundingClientRect()
    return {
      x: clientX - rect.left + el.scrollLeft,
      y: clientY - rect.top + el.scrollTop,
    }
  }, [])

  const persist = useCallback(
    (g: FreeGraph) => {
      // Critical: update ref before React re-render so the next updateNode
      // (e.g. node B finishing) still sees node A's preview / artifactIds.
      graphRef.current = g
      onGraphChange(g)
      if (jobId) void saveFreeGraph(jobId, g).catch(() => {})
    },
    [jobId, onGraphChange],
  )

  function addNode(kind: FreeNodeKind, pos?: { x: number; y: number }) {
    const g = graphRef.current
    const n = createFreeNode(
      kind,
      pos || {
        x: 48 + g.nodes.length * 36,
        y: 48 + (g.nodes.length % 3) * 40,
      },
      {
        imageModel,
        videoModel,
        imageProvider: imageChannels[0]?.id,
        videoProvider: videoChannels[0]?.id,
        ...defaultVideoParameters,
      },
    )
    persist({ ...g, nodes: [...g.nodes, n] })
    setSelected(n.id)
  }

  function updateNode(id: string, patch: Partial<FreeNode>) {
    const g = graphRef.current
    persist({
      ...g,
      nodes: g.nodes.map((n) => (n.id === id ? { ...n, ...patch } : n)),
    })
  }

  function deleteNode(id: string) {
    const g = graphRef.current
    persist({
      nodes: g.nodes.filter((n) => n.id !== id),
      edges: g.edges.filter((e) => e.from !== id && e.to !== id),
    })
    if (selected === id) setSelected(null)
  }

  function connect(from: string, to: string) {
    const g = graphRef.current
    if (!canConnect(g, from, to)) return
    const source = g.nodes.find((node) => node.id === from)
    const target = g.nodes.find((node) => node.id === to)
    if (!source || !target) return
    const ports = resolveCanvasPorts(source.kind, target.kind, g.edges, to)
    if (!ports) return
    persist({
      ...g,
      edges: [
        ...g.edges,
        {
          id: `e_${from}_${to}`,
          from,
          to,
          fromPort: ports.fromPort.name,
          toPort: ports.toPort.name,
        },
      ],
    })
  }

  function onDragStart(e: React.PointerEvent, id: string) {
    const n = graph.nodes.find((x) => x.id === id)
    if (!n) return
    drag.current = { id, ox: e.clientX, oy: e.clientY, nx: n.x, ny: n.y }
    const move = (ev: PointerEvent) => {
      if (!drag.current) return
      updateNode(drag.current.id, {
        x: Math.max(0, drag.current.nx + (ev.clientX - drag.current.ox)),
        y: Math.max(0, drag.current.ny + (ev.clientY - drag.current.oy)),
      })
    }
    const up = () => {
      drag.current = null
      window.removeEventListener("pointermove", move)
      window.removeEventListener("pointerup", up)
    }
    window.addEventListener("pointermove", move)
    window.addEventListener("pointerup", up)
  }

  function onWireStart(e: React.PointerEvent, fromId: string) {
    setSpawnMenu(null)
    const start = toCanvas(e.clientX, e.clientY)
    setWire({ from: fromId, x: start.x, y: start.y })
    const move = (ev: PointerEvent) => {
      const p = toCanvas(ev.clientX, ev.clientY)
      setWire((w) => (w ? { ...w, x: p.x, y: p.y } : null))
    }
    const up = (ev: PointerEvent) => {
      window.removeEventListener("pointermove", move)
      window.removeEventListener("pointerup", up)
      const p = toCanvas(ev.clientX, ev.clientY)
      setWire(null)
      const el = document.elementFromPoint(ev.clientX, ev.clientY)
      const nodeEl = el?.closest?.("[data-free-node]") as HTMLElement | null
      const toId = nodeEl?.getAttribute("data-free-node")
      if (toId && toId !== fromId) {
        connect(fromId, toId)
        return
      }
      setSpawnMenu({
        x: Math.max(16, p.x - FREE_NODE_W / 2),
        y: Math.max(16, p.y - 24),
        sx: Math.min(ev.clientX, window.innerWidth - 220),
        sy: Math.min(ev.clientY, window.innerHeight - 160),
        from: fromId,
      })
    }
    window.addEventListener("pointermove", move)
    window.addEventListener("pointerup", up)
  }

  function spawnFromMenu(kind: FreeNodeKind) {
    if (!spawnMenu) return
    const from = spawnMenu.from
    const n = createFreeNode(
      kind,
      { x: spawnMenu.x, y: spawnMenu.y },
      {
        imageModel,
        videoModel,
        imageProvider: imageChannels[0]?.id,
        videoProvider: videoChannels[0]?.id,
        ...defaultVideoParameters,
      },
    )
    const g = graphRef.current
    const next: FreeGraph = {
      nodes: [...g.nodes, n],
      edges: [...g.edges],
    }
    if (canConnect(next, from, n.id)) {
      const source = next.nodes.find((node) => node.id === from)
      const ports = source
        ? resolveCanvasPorts(source.kind, n.kind, next.edges, n.id)
        : null
      if (ports) {
        next.edges.push({
          id: `e_${from}_${n.id}`,
          from,
          to: n.id,
          fromPort: ports.fromPort.name,
          toPort: ports.toPort.name,
        })
      }
    }
    persist(next)
    setSelected(n.id)
    setSpawnMenu(null)
  }

  async function runNode(id: string) {
    const g0 = graphRef.current
    const node = g0.nodes.find((n) => n.id === id)
    if (!node || !jobId) return
    if (node.kind === "task") {
      updateNode(id, {
        status: "failed",
        message: "任务节点由 Agent 编排执行",
      })
      return
    }
    updateNode(id, { status: "running", message: "运行中…" })
    // Parents from latest graph after status patch
    const g = graphRef.current
    const parents = parentIds(g, id)
      .map((pid) => g.nodes.find((n) => n.id === pid))
      .filter(Boolean) as FreeNode[]

    const parent_uris: string[] = []
    const parent_artifact_ids: string[] = []
    const parent_texts: string[] = []
    for (const p of parents) {
      if (p.kind === "text") {
        const value = (p.content ?? p.prompt).trim()
        if (value) parent_texts.push(value)
      }
      if (p.remoteUrl) parent_uris.push(p.remoteUrl)
      else if (p.outputUri) parent_uris.push(p.outputUri)
      for (const aid of p.artifactIds || []) parent_artifact_ids.push(aid)
    }

    try {
      const res = await runFreeNode(
        jobId,
        buildCanvasNodeRunRequest({
          node,
          graph: g,
          force: true,
          parentUris: parent_uris,
          parentArtifactIds: parent_artifact_ids,
          upstreamText: parent_texts[0],
          defaultImageModel: imageModel,
          defaultVideoModel: videoModel,
        }),
      )
      const out = res.output || {}
      let previewUrl: string | null = null
      let previewKind: "image" | "video" | "audio" | null = null
      let outputUri: string | null = null
      let remoteUrl: string | null = null
      let content = node.content

      // Bind preview strictly to this run's artifact id (+ cache buster)
      const artId = res.artifact_ids[0]
      if (node.kind === "gen_image") {
        const img = (out.image || (out.images as unknown[])?.[0]) as
          | Record<string, unknown>
          | undefined
        outputUri = img ? String(img.local_uri || "") : null
        remoteUrl = img?.remote_url ? String(img.remote_url) : null
        if (artId) {
          previewUrl = `${artifactContentUrl(jobId, artId)}?n=${encodeURIComponent(id)}&t=${Date.now()}`
          previewKind = "image"
        }
      } else if (node.kind === "gen_video") {
        const clip = (out.clips as Array<Record<string, unknown>>)?.[0]
        outputUri = clip
          ? String(clip.local_uri || out.primary_video_uri || "")
          : null
        remoteUrl = clip?.remote_url ? String(clip.remote_url) : null
        if (artId) {
          previewUrl = `${artifactContentUrl(jobId, artId)}?n=${encodeURIComponent(id)}&t=${Date.now()}`
          previewKind = "video"
        }
      } else if (node.kind === "tts") {
        const audio = out.audio as Record<string, unknown> | undefined
        outputUri = audio ? String(audio.local_uri || "") : null
        remoteUrl = audio?.remote_url ? String(audio.remote_url) : null
        if (artId) {
          previewUrl = `${artifactContentUrl(jobId, artId)}?n=${encodeURIComponent(id)}&t=${Date.now()}`
          previewKind = "audio"
        }
      } else {
        content = String(out.text || node.content || node.prompt)
      }

      // Only patch this node — never rewrite other nodes' previews
      updateNode(id, {
        status: "success",
        message: res.message,
        artifactIds: artId ? [artId] : [],
        previewUrl,
        previewKind,
        outputUri,
        remoteUrl,
        content,
      })
    } catch (e) {
      updateNode(id, {
        status: "failed",
        message: e instanceof Error ? e.message : String(e),
      })
    }
  }

  // Fill missing previews by exact artifact id only (no cross-node remapping)
  useEffect(() => {
    if (!jobId || !artifacts.length) return
    const g = graphRef.current
    let changed = false
    const nodes = g.nodes.map((n) => {
      const aid = n.artifactIds?.[0]
      if (!aid) return n
      // Already have a preview bound to this artifact id
      if (n.previewUrl && n.previewUrl.includes(aid)) return n
      const a = artifacts.find((x) => x.id === aid)
      if (!a) return n
      changed = true
      return {
        ...n,
        previewUrl: `${artifactContentUrl(jobId, a.id)}?n=${encodeURIComponent(n.id)}`,
        previewKind: (/\.(mp4|webm|mov)/i.test(a.uri)
          ? "video"
          : /\.(wav|mp3|m4a|aac|ogg)/i.test(a.uri)
            ? "audio"
            : "image") as
          | "image"
          | "video"
          | "audio",
      }
    })
    if (changed) {
      const next = { ...g, nodes }
      graphRef.current = next
      onGraphChange(next)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [artifacts, jobId])

  return (
    <div className="relative size-full">
      <div className="absolute left-3 top-3 z-30 flex flex-wrap items-center gap-1.5">
        <div className="glass-soft flex items-center gap-1 rounded-lg p-1">
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="h-8 gap-1 rounded-md px-2.5 text-xs"
            onClick={() => addNode("gen_image")}
          >
            <Plus className="size-3.5" />
            <ImageIcon className="size-3.5" />
            生图
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="h-8 gap-1 rounded-md px-2.5 text-xs"
            onClick={() => addNode("gen_video")}
          >
            <Plus className="size-3.5" />
            <Film className="size-3.5" />
            视频
          </Button>
        </div>
        <p className="hidden text-[10px] text-muted-foreground sm:block">
          拖线松手选类型 · 节点内切换模型/比例 · 点预览放大
        </p>
      </div>

      {spawnMenu && (
        <NodeTypeMenu
          menu={spawnMenu}
          onPick={spawnFromMenu}
          onClose={() => setSpawnMenu(null)}
        />
      )}

      {lightbox && (
        <PreviewLightbox
          url={lightbox.url}
          kind={lightbox.kind}
          title={lightbox.title}
          onClose={() => setLightbox(null)}
        />
      )}

      <div
        ref={scrollRef}
        className="absolute inset-0 overflow-auto"
        onClick={() => {
          setSelected(null)
          setSpawnMenu(null)
        }}
      >
        <div
          className="relative"
          style={{ width: size.width, height: size.height, minHeight: "100%" }}
        >
          <FreeEdges graph={graph} wire={wire} />
          {graph.nodes.map((n) => (
            <FreeNodeCard
              key={n.id}
              node={n}
              selected={selected === n.id}
              wireActive={wire?.from === n.id}
              imageModels={imgModels}
              videoModels={vidModels}
              onSelect={() => setSelected(n.id)}
              onDragStart={onDragStart}
              onWireStart={onWireStart}
              onRun={(id) => void runNode(id)}
              onDelete={deleteNode}
              onChange={updateNode}
              onPreview={(node) => {
                if (!node.previewUrl) return
                // Audio plays inline on the card — lightbox is image/video only.
                if (node.previewKind === "audio") return
                setLightbox({
                  url: node.previewUrl,
                  kind: node.previewKind === "video" ? "video" : "image",
                  title: node.title,
                })
              }}
            />
          ))}
          {graph.nodes.length === 0 && (
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
              <div className="text-center text-muted-foreground">
                <p className="text-sm font-medium text-foreground/80">自由画布</p>
                <p className="mt-1 max-w-xs text-[12px] leading-relaxed">
                  添加生图并运行，从右侧圆点拖出连线，松手选择「生成视频」。
                </p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
