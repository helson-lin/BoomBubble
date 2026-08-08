import { useEffect, useMemo, useRef, useState } from "react"
import {
  ChevronLeft,
  ChevronRight,
  Clapperboard,
  Copy,
  Pause,
  Play,
  Save,
  Scissors,
  Sparkles,
  Trash2,
  X,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import { Select } from "@/components/ui/select"
import { mediaUriUrl } from "@/lib/api"
import type {
  FreeNode,
  FreeNodeOperationConfig,
  TimelineSegment,
} from "@/lib/freeCanvas"
import {
  createTimelineSegments,
  deleteTimelineSegment,
  duplicateTimelineSegment,
  layoutTimelineSegments,
  moveTimelineSegment,
  splitTimelineSegment,
  timelineSourceOrder,
} from "@/lib/timelineEditing"

type TimelineClip = Pick<
  FreeNode,
  | "id"
  | "title"
  | "durationSec"
  | "previewUrl"
  | "remoteUrl"
  | "outputUri"
  | "variants"
  | "selectedVariantId"
>

const PIXELS_PER_SECOND = 56

function clipUrl(clip?: TimelineClip): string {
  if (!clip) return ""
  const selected = clip.variants?.find((item) => item.id === clip.selectedVariantId)
  return (
    selected?.previewUrl ||
    selected?.remoteUrl ||
    (selected?.outputUri ? mediaUriUrl(selected.outputUri) : "") ||
    clip.previewUrl ||
    clip.remoteUrl ||
    (clip.outputUri ? mediaUriUrl(clip.outputUri) : "") ||
    ""
  )
}

function formatTime(seconds: number): string {
  const safe = Math.max(0, Number(seconds) || 0)
  const minutes = Math.floor(safe / 60)
  const remainder = safe - minutes * 60
  return `${String(minutes).padStart(2, "0")}:${remainder.toFixed(1).padStart(4, "0")}`
}

function segmentId(sourceId: string): string {
  return `segment:${sourceId}:${crypto.randomUUID()}`
}

export function HyperFramesTimelineEditor({
  open,
  node,
  clips,
  rendererEnabled,
  onSave,
  onClose,
}: {
  open: boolean
  node: FreeNode
  clips: TimelineClip[]
  rendererEnabled: boolean
  onSave: (config: FreeNodeOperationConfig) => void
  onClose: () => void
}) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [draft, setDraft] = useState<FreeNodeOperationConfig>({})
  const [selectedId, setSelectedId] = useState("")
  const [playheadSec, setPlayheadSec] = useState(0)
  const [isPlaying, setIsPlaying] = useState(false)
  const [mediaDurations, setMediaDurations] = useState<Record<string, number>>({})
  const [announcement, setAnnouncement] = useState("")

  const clipById = useMemo(
    () => new Map(clips.map((clip) => [clip.id, clip])),
    [clips],
  )
  const segments = useMemo(
    () => draft.timeline_segments || [],
    [draft.timeline_segments],
  )
  const layout = useMemo(() => layoutTimelineSegments(segments), [segments])
  const totalDuration = layout.at(-1)?.timeline_end_sec || 0
  const selectedLayout =
    layout.find((segment) => segment.id === selectedId) || layout[0]
  const selectedLayoutRef = useRef(selectedLayout)
  const playheadRef = useRef(playheadSec)
  selectedLayoutRef.current = selectedLayout
  playheadRef.current = playheadSec
  const selectedSegment = selectedLayout as TimelineSegment | undefined
  const selectedClip = selectedSegment
    ? clipById.get(selectedSegment.source_node_id)
    : undefined
  const previewUrl = clipUrl(selectedClip)
  const trackWidth = Math.max(720, totalDuration * PIXELS_PER_SECOND)
  const rulerStep = totalDuration > 120 ? 30 : totalDuration > 45 ? 10 : 5
  const rulerMarks = Array.from(
    { length: Math.max(1, Math.ceil(totalDuration / rulerStep) + 1) },
    (_, index) => index * rulerStep,
  )

  useEffect(() => {
    if (!open) return
    const timelineSegments = createTimelineSegments(clips, node.operationConfig)
    setDraft({
      render_engine: "hyperframes",
      fps: 30,
      quality: "standard",
      transition_seconds: 0.35,
      bgm_volume: 0.2,
      burn_subtitles: true,
      ...node.operationConfig,
      timeline_segments: timelineSegments,
      clip_order: timelineSourceOrder(timelineSegments),
    })
    setSelectedId(timelineSegments[0]?.id || "")
    setPlayheadSec(0)
    setIsPlaying(false)
    setMediaDurations({})
    setAnnouncement("")
  }, [clips, node.id, node.operationConfig, open])

  useEffect(() => {
    if (!open) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose()
    }
    window.addEventListener("keydown", closeOnEscape)
    return () => window.removeEventListener("keydown", closeOnEscape)
  }, [onClose, open])

  useEffect(() => {
    const video = videoRef.current
    const active = selectedLayoutRef.current
    if (!video || !active) return
    const localOffset = Math.max(
      0,
      Math.min(
        active.duration_sec,
        playheadRef.current - active.timeline_start_sec,
      ),
    )
    video.currentTime = active.trim_start_sec + localOffset
    if (isPlaying) void video.play().catch(() => setIsPlaying(false))
  }, [isPlaying, previewUrl, selectedId])

  if (!open) return null

  function setSegments(next: TimelineSegment[], announce?: string) {
    setDraft((current) => ({
      ...current,
      timeline_segments: next,
      clip_order: timelineSourceOrder(next),
    }))
    if (announce) setAnnouncement(announce)
  }

  function updateSelected(patch: Partial<TimelineSegment>) {
    if (!selectedSegment) return
    const duration =
      mediaDurations[selectedSegment.source_node_id] ||
      Number(selectedClip?.durationSec) ||
      selectedSegment.trim_end_sec
    const next = segments.map((segment) => {
      if (segment.id !== selectedSegment.id) return segment
      const start = Math.max(
        0,
        Math.min(
          duration - 0.1,
          Number(patch.trim_start_sec ?? segment.trim_start_sec),
        ),
      )
      const end = Math.max(
        start + 0.1,
        Math.min(duration, Number(patch.trim_end_sec ?? segment.trim_end_sec)),
      )
      return {
        ...segment,
        ...patch,
        trim_start_sec: start,
        trim_end_sec: end,
        volume: Math.max(0, Math.min(1, Number(patch.volume ?? segment.volume))),
      }
    })
    setSegments(next)
  }

  function seekTimeline(nextTime: number) {
    if (!layout.length) return
    const time = Math.max(0, Math.min(totalDuration, nextTime))
    const active =
      layout.find((segment) => time < segment.timeline_end_sec) || layout.at(-1)
    if (!active) return
    setSelectedId(active.id)
    setPlayheadSec(time)
    requestAnimationFrame(() => {
      const video = videoRef.current
      if (!video) return
      video.currentTime =
        active.trim_start_sec +
        Math.max(0, Math.min(active.duration_sec, time - active.timeline_start_sec))
    })
  }

  function togglePlayback() {
    const video = videoRef.current
    if (!video || !selectedLayout) return
    if (isPlaying) {
      video.pause()
      setIsPlaying(false)
      return
    }
    if (playheadSec >= totalDuration - 0.02) seekTimeline(0)
    setIsPlaying(true)
    void video.play().catch(() => setIsPlaying(false))
  }

  function advancePlayback() {
    if (!selectedLayout) return
    const index = layout.findIndex((segment) => segment.id === selectedLayout.id)
    const next = layout[index + 1]
    if (!next) {
      setPlayheadSec(totalDuration)
      setIsPlaying(false)
      return
    }
    setSelectedId(next.id)
    setPlayheadSec(next.timeline_start_sec)
  }

  function splitSelected() {
    if (!selectedSegment || !selectedLayout) return
    const sourceTime =
      videoRef.current?.currentTime ||
      selectedSegment.trim_start_sec +
        Math.max(0, playheadSec - selectedLayout.timeline_start_sec)
    const result = splitTimelineSegment(
      segments,
      selectedSegment.id,
      sourceTime,
      segmentId(selectedSegment.source_node_id),
    )
    if (!result.didSplit) {
      setAnnouncement("播放头距离片段边缘太近，无法拆分")
      return
    }
    setSegments(result.segments, "已在播放头位置拆分为两个独立片段")
    setSelectedId(result.selectedId)
    setPlayheadSec(selectedLayout.timeline_start_sec + sourceTime - selectedSegment.trim_start_sec)
    setIsPlaying(false)
  }

  function duplicateSelected() {
    if (!selectedSegment) return
    const nextId = segmentId(selectedSegment.source_node_id)
    setSegments(
      duplicateTimelineSegment(segments, selectedSegment.id, nextId),
      "已复制片段",
    )
    setSelectedId(nextId)
    setIsPlaying(false)
  }

  function deleteSelected() {
    if (!selectedSegment) return
    const result = deleteTimelineSegment(segments, selectedSegment.id)
    setSegments(result.segments, "已从成片中删除片段，源视频节点保持不变")
    setSelectedId(result.selectedId)
    setPlayheadSec(0)
    setIsPlaying(false)
  }

  function moveSelected(delta: number) {
    if (!selectedSegment) return
    setSegments(moveTimelineSegment(segments, selectedSegment.id, delta))
    setAnnouncement(delta < 0 ? "片段已前移" : "片段已后移")
  }

  return (
    <div
      className="fixed inset-0 z-[320] flex bg-black/78 p-2 backdrop-blur-md sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-label="HyperFrames 专业剪辑"
    >
      <div className="glass-deep mx-auto flex min-h-0 w-full max-w-[1500px] flex-col overflow-hidden rounded-xl border border-white/12 shadow-2xl shadow-black/60">
        <header className="flex h-13 shrink-0 items-center justify-between border-b border-white/8 px-4">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="flex size-8 items-center justify-center rounded-lg bg-primary/12 text-primary">
              <Clapperboard className="size-4" />
            </span>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold">HyperFrames 时间线剪辑</p>
              <p className="text-[10px] text-muted-foreground">
                {segments.length} 个片段 · {formatTime(totalDuration)} · 拆分不会修改源素材
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition hover:bg-white/10 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
            aria-label="关闭专业剪辑"
          >
            <X className="size-4" />
          </button>
        </header>

        <div className="flex h-11 shrink-0 items-center gap-1 border-b border-white/8 bg-black/18 px-3">
          <button
            type="button"
            onClick={togglePlayback}
            disabled={!selectedSegment || !previewUrl}
            className="flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[11px] font-medium text-foreground transition hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-35"
          >
            {isPlaying ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
            {isPlaying ? "暂停" : "播放"}
          </button>
          <span className="mx-1 h-5 w-px bg-white/10" />
          <button
            type="button"
            onClick={splitSelected}
            disabled={!selectedSegment}
            className="flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[11px] text-foreground transition hover:bg-white/10 disabled:opacity-35"
          >
            <Scissors className="size-3.5" />
            播放头拆分
          </button>
          <button
            type="button"
            onClick={duplicateSelected}
            disabled={!selectedSegment}
            className="flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[11px] text-foreground transition hover:bg-white/10 disabled:opacity-35"
          >
            <Copy className="size-3.5" />
            复制
          </button>
          <button
            type="button"
            onClick={deleteSelected}
            disabled={!selectedSegment}
            className="flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[11px] text-muted-foreground transition hover:bg-destructive/12 hover:text-destructive disabled:opacity-35"
          >
            <Trash2 className="size-3.5" />
            删除
          </button>
          <span className="ml-auto text-[11px] tabular-nums text-muted-foreground">
            {formatTime(playheadSec)} / {formatTime(totalDuration)}
          </span>
        </div>

        <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[minmax(0,1fr)_320px]">
          <section className="flex min-h-0 items-center justify-center bg-[oklch(0.09_0.008_280)] p-4 lg:border-r lg:border-white/8">
            {selectedClip && previewUrl ? (
              <div className="relative flex size-full items-center justify-center overflow-hidden rounded-lg bg-black/40">
                <video
                  ref={videoRef}
                  key={selectedSegment?.id}
                  src={previewUrl}
                  playsInline
                  className="max-h-full max-w-full rounded-lg bg-black object-contain shadow-2xl"
                  onLoadedMetadata={(event) => {
                    const duration = event.currentTarget.duration
                    if (Number.isFinite(duration) && duration > 0 && selectedSegment) {
                      setMediaDurations((current) => ({
                        ...current,
                        [selectedSegment.source_node_id]: duration,
                      }))
                      if (selectedSegment.trim_end_sec > duration) {
                        updateSelected({ trim_end_sec: duration })
                      }
                    }
                    if (selectedLayout) {
                      event.currentTarget.currentTime =
                        selectedLayout.trim_start_sec +
                        Math.max(0, playheadSec - selectedLayout.timeline_start_sec)
                    }
                    if (isPlaying) void event.currentTarget.play()
                  }}
                  onPlay={() => setIsPlaying(true)}
                  onPause={() => setIsPlaying(false)}
                  onTimeUpdate={(event) => {
                    if (!selectedLayout) return
                    const sourceTime = event.currentTarget.currentTime
                    const nextTimelineTime =
                      selectedLayout.timeline_start_sec +
                      Math.max(0, sourceTime - selectedLayout.trim_start_sec)
                    setPlayheadSec(
                      Math.min(selectedLayout.timeline_end_sec, nextTimelineTime),
                    )
                    if (
                      isPlaying &&
                      sourceTime >= selectedLayout.trim_end_sec - 0.035
                    ) {
                      advancePlayback()
                    }
                  }}
                  onClick={togglePlayback}
                />
                <span className="pointer-events-none absolute bottom-2 left-2 rounded-md bg-black/65 px-2 py-1 text-[10px] tabular-nums text-white/80">
                  源素材 {selectedSegment ? formatTime(selectedSegment.trim_start_sec) : "00:00.0"}
                  {" → "}
                  {selectedSegment ? formatTime(selectedSegment.trim_end_sec) : "00:00.0"}
                </span>
              </div>
            ) : (
              <div className="flex flex-col items-center gap-2 text-muted-foreground">
                <Play className="size-8 opacity-40" />
                <p className="text-xs">
                  {segments.length
                    ? "该片段没有可预览的视频"
                    : "时间线已清空，请取消后重新连接素材"}
                </p>
              </div>
            )}
          </section>

          <aside className="min-h-0 overflow-y-auto p-3">
            <div
              className={`mb-3 flex items-center gap-1.5 rounded-lg border px-2.5 py-2 text-[10px] ${
                rendererEnabled
                  ? "border-primary/18 bg-primary/8 text-primary"
                  : "border-[oklch(0.78_0.12_85/0.22)] bg-[oklch(0.78_0.12_85/0.08)] text-[oklch(0.82_0.1_85)]"
              }`}
            >
              <Sparkles className="size-3.5" />
              {rendererEnabled
                ? "拆分、裁剪与片段顺序将由 HyperFrames 真实渲染"
                : "渲染服务未启用；专业剪辑暂不可交付"}
            </div>

            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1 text-[10px] text-muted-foreground">
                帧率
                <Select
                  value={String(draft.fps || 30)}
                  onChange={(value) =>
                    setDraft((current) => ({
                      ...current,
                      fps: Number(value) as 24 | 30 | 60,
                    }))
                  }
                  options={[
                    { value: "24", label: "24 fps" },
                    { value: "30", label: "30 fps" },
                    { value: "60", label: "60 fps" },
                  ]}
                />
              </label>
              <label className="space-y-1 text-[10px] text-muted-foreground">
                输出质量
                <Select
                  value={draft.quality || "standard"}
                  onChange={(value) =>
                    setDraft((current) => ({
                      ...current,
                      quality: value as "draft" | "standard" | "high",
                    }))
                  }
                  options={[
                    { value: "draft", label: "草稿" },
                    { value: "standard", label: "标准" },
                    { value: "high", label: "高质量" },
                  ]}
                />
              </label>
            </div>

            <label className="mt-3 block space-y-1 text-[10px] text-muted-foreground">
              交叉淡化 · {(draft.transition_seconds || 0).toFixed(2)} 秒
              <input
                type="range"
                min="0"
                max="1.5"
                step="0.05"
                value={draft.transition_seconds || 0}
                onChange={(event) =>
                  setDraft((current) => ({
                    ...current,
                    transition_seconds: Number(event.target.value),
                  }))
                }
                className="w-full accent-[oklch(0.86_0.04_95)]"
              />
            </label>

            {selectedSegment && selectedClip && (
              <div className="mt-4 border-t border-white/8 pt-3">
                <div className="mb-3 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-[11px] font-medium">{selectedClip.title}</p>
                    <p className="mt-0.5 text-[9px] text-muted-foreground">
                      独立片段 · {(selectedSegment.trim_end_sec - selectedSegment.trim_start_sec).toFixed(1)} 秒
                    </p>
                  </div>
                  <div className="flex gap-1">
                    <button
                      type="button"
                      onClick={() => moveSelected(-1)}
                      className="flex size-7 items-center justify-center rounded-md bg-white/6 text-muted-foreground hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-primary/60"
                      aria-label="片段前移"
                    >
                      <ChevronLeft className="size-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveSelected(1)}
                      className="flex size-7 items-center justify-center rounded-md bg-white/6 text-muted-foreground hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-primary/60"
                      aria-label="片段后移"
                    >
                      <ChevronRight className="size-3.5" />
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <label className="space-y-1 text-[10px] text-muted-foreground">
                    入点（秒）
                    <input
                      type="number"
                      min="0"
                      max={selectedSegment.trim_end_sec - 0.1}
                      step="0.1"
                      value={selectedSegment.trim_start_sec}
                      onChange={(event) =>
                        updateSelected({ trim_start_sec: Number(event.target.value) })
                      }
                      className="h-9 w-full rounded-lg border border-white/10 bg-black/25 px-2 text-xs outline-none focus:border-primary/50 focus:ring-2 focus:ring-primary/20"
                    />
                  </label>
                  <label className="space-y-1 text-[10px] text-muted-foreground">
                    出点（秒）
                    <input
                      type="number"
                      min={selectedSegment.trim_start_sec + 0.1}
                      max={
                        mediaDurations[selectedSegment.source_node_id] ||
                        selectedClip.durationSec ||
                        selectedSegment.trim_end_sec
                      }
                      step="0.1"
                      value={selectedSegment.trim_end_sec}
                      onChange={(event) =>
                        updateSelected({ trim_end_sec: Number(event.target.value) })
                      }
                      className="h-9 w-full rounded-lg border border-white/10 bg-black/25 px-2 text-xs outline-none focus:border-primary/50 focus:ring-2 focus:ring-primary/20"
                    />
                  </label>
                </div>

                <label className="mt-3 block space-y-1 text-[10px] text-muted-foreground">
                  片段原声 · {Math.round(selectedSegment.volume * 100)}%
                  <input
                    type="range"
                    min="0"
                    max="1"
                    step="0.05"
                    value={selectedSegment.volume}
                    onChange={(event) =>
                      updateSelected({ volume: Number(event.target.value) })
                    }
                    className="w-full accent-[oklch(0.86_0.04_95)]"
                  />
                </label>

                <label className="mt-3 block space-y-1 text-[10px] text-muted-foreground">
                  入场方式
                  <Select
                    value={selectedSegment.transition}
                    onChange={(value) =>
                      updateSelected({
                        transition: value as "none" | "crossfade",
                      })
                    }
                    options={[
                      { value: "crossfade", label: "交叉淡化" },
                      { value: "none", label: "直接切换" },
                    ]}
                  />
                </label>
              </div>
            )}
          </aside>
        </div>

        <section className="h-44 shrink-0 border-t border-white/8 bg-black/24 px-3 py-2.5">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[10px] font-medium text-foreground/80">视频轨道</span>
            <span className="text-[9px] text-muted-foreground">
              点击定位播放头 · 选择片段后可拆分、复制、删除和移动
            </span>
          </div>
          <div className="h-28 overflow-x-auto overflow-y-hidden rounded-lg border border-white/8 bg-black/35">
            <div
              className="relative h-full min-w-full cursor-crosshair"
              style={{ width: trackWidth }}
              onClick={(event) => {
                const rect = event.currentTarget.getBoundingClientRect()
                seekTimeline(((event.clientX - rect.left) / rect.width) * totalDuration)
              }}
            >
              <div className="absolute inset-x-0 top-0 h-7 border-b border-white/8">
                {rulerMarks.map((time) => (
                  <span
                    key={time}
                    className="absolute top-1 text-[8px] tabular-nums text-muted-foreground"
                    style={{ left: `${totalDuration ? (time / totalDuration) * 100 : 0}%` }}
                  >
                    {formatTime(time)}
                  </span>
                ))}
              </div>

              <div className="absolute inset-x-0 bottom-2 top-9">
                {layout.map((segment, index) => {
                  const source = clipById.get(segment.source_node_id)
                  const left = totalDuration
                    ? (segment.timeline_start_sec / totalDuration) * 100
                    : 0
                  const width = totalDuration
                    ? (segment.duration_sec / totalDuration) * 100
                    : 0
                  return (
                    <button
                      key={segment.id}
                      type="button"
                      onClick={(event) => {
                        event.stopPropagation()
                        setSelectedId(segment.id)
                        setPlayheadSec(segment.timeline_start_sec)
                        setIsPlaying(false)
                      }}
                      className={`absolute inset-y-0 overflow-hidden rounded-md border px-2 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/70 ${
                        segment.id === selectedSegment?.id
                          ? "border-primary/75 bg-primary/18 text-foreground"
                          : "border-white/10 bg-white/7 text-foreground/80 hover:bg-white/11"
                      }`}
                      style={{ left: `${left}%`, width: `${width}%` }}
                      aria-label={`片段 ${index + 1}：${source?.title || "视频"}`}
                    >
                      <span className="block truncate text-[10px] font-medium">
                        {index + 1}. {source?.title || "视频片段"}
                      </span>
                      <span className="mt-1 block truncate text-[8px] tabular-nums text-muted-foreground">
                        {segment.duration_sec.toFixed(1)}s · {segment.trim_start_sec.toFixed(1)}–{segment.trim_end_sec.toFixed(1)}
                      </span>
                    </button>
                  )
                })}
              </div>

              {totalDuration > 0 && (
                <span
                  className="pointer-events-none absolute bottom-0 top-0 z-20 w-px bg-primary shadow-[0_0_8px_oklch(0.86_0.04_95/0.7)]"
                  style={{ left: `${(playheadSec / totalDuration) * 100}%` }}
                >
                  <span className="absolute -left-1.5 top-0 size-3 rotate-45 rounded-[2px] bg-primary" />
                </span>
              )}
            </div>
          </div>
        </section>

        <footer className="flex shrink-0 items-center justify-between gap-3 border-t border-white/8 px-4 py-2.5">
          <p className="min-w-0 truncate text-[10px] text-muted-foreground" role="status" aria-live="polite">
            {announcement || "保存后运行时间线节点，按当前片段列表生成成片。"}
          </p>
          <div className="flex shrink-0 gap-2">
            <Button variant="outline" size="sm" onClick={onClose}>
              取消
            </Button>
            <Button
              size="sm"
              disabled={!segments.length}
              onClick={() =>
                onSave({
                  ...draft,
                  render_engine: "hyperframes",
                  timeline_segments: segments,
                  clip_order: timelineSourceOrder(segments),
                })
              }
            >
              <Save className="size-3.5" />
              保存剪辑
            </Button>
          </div>
        </footer>
      </div>
    </div>
  )
}
