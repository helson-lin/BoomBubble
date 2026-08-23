import { useEffect, useMemo, useRef, useState } from "react";
import type { DragEvent } from "react";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  Film,
  GripVertical,
  Layers,
  Loader2,
  Maximize2,
  MousePointer2,
  Pause,
  Play,
  Redo2,
  RotateCcw,
  Save,
  Scissors,
  SlidersHorizontal,
  Trash2,
  TriangleAlert,
  Undo2,
  Volume2,
  VolumeX,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";

import type {
  FreeNodeOperationConfig,
  TimelineClipEdit,
  TimelineSegment,
  TimelineAudioSegment,
  TimelineOverlaySegment,
} from "@/lib/freeCanvas";
import {
  clampTimelineZoom,
  duplicateTimelineSegment,
  hydrateTimelineSegments,
  hydrateTimelineOverlaySegments,
  mediaDuration,
  MIN_CLIP_SECONDS,
  newTimelineSegmentId,
  normalizeSegmentEdit,
  reorderTimelineClips,
  serializeTimelineConfig,
  hydrateTimelineAudioSegments,
  serializeTimelineAudioConfig,
  serializeTimelineOverlayConfig,
  splitTimelineSegment,
  TIMELINE_ZOOM_MAX,
  TIMELINE_ZOOM_MIN,
  TIMELINE_ZOOM_STEP,
  timelinePixelDeltaToSeconds,
  timelineZoomedPixelsPerSecond,
  timelinePixelsToTime,
  timelineTimeToPixels,
} from "@/lib/timelineEditorModel";
import {
  downloadMediaFile,
  MediaPlayer,
  mediaDownloadFilename,
  type MediaPlayerHandle,
} from "@/components/ui/media-player";
import { resolveCachedMediaUrl } from "@/lib/mediaCache";
import { cn } from "@/lib/utils";

export type TimelineEditorClip = {
  id: string;
  title: string;
  url: string | null;
  durationSec?: number;
  mediaKind?: "video" | "audio";
};

/** Server-side render/download status for the composed timeline video. */
export type TimelineExportState = {
  status:
    | "idle"
    | "pending"
    | "running"
    | "success"
    | "failed"
    | "cancelled"
    | "skipped";
  stage?: string | null;
  progress?: number | null;
  error?: string | null;
  outputUrl?: string | null;
};

type ClipDurationMap = Record<string, number>;
type EditorTool = "select" | "blade";
/** timeline = full cut; segment = only the selected clip. */
type PlayScope = "timeline" | "segment";

type TrackSegment = {
  segment: TimelineSegment;
  source: TimelineEditorClip;
  duration: number;
  edit: { start: number; end: number };
  outputStart: number;
  outputEnd: number;
  width: number;
  partLabel: string;
};

const FRAME_CELL_PX = 36;
// The track lane reserves this space for the fixed audio/video labels. The
// ruler, playhead, and pointer-to-time mapping must share the lane origin,
// rather than using the outer timeline card's left edge.
const TIMELINE_LANE_OFFSET_PX = 64;

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

function timeLabel(seconds: number, precise = false) {
  const safe = Math.max(0, Number.isFinite(seconds) ? seconds : 0);
  const minutes = Math.floor(safe / 60);
  const wholeSeconds = Math.floor(safe % 60);
  const base = `${String(minutes).padStart(2, "0")}:${String(wholeSeconds).padStart(2, "0")}`;
  return precise ? `${base}.${Math.floor((safe % 1) * 10)}` : base;
}

/** Dense filmstrip: denser frame grid when the segment is wider. */
function Filmstrip({
  url,
  start,
  end,
  width,
  onMediaError,
}: {
  url: string | null;
  start: number;
  end: number;
  width: number;
  onMediaError?: () => void;
}) {
  const frameCount = Math.max(
    4,
    Math.min(28, Math.round(Math.max(width, FRAME_CELL_PX) / FRAME_CELL_PX)),
  );
  if (!url) {
    return (
      <span className="flex size-full items-center justify-center bg-muted text-muted-foreground">
        <Film className="size-4" aria-hidden />
      </span>
    );
  }
  return (
    <span
      className="grid size-full overflow-hidden bg-black"
      style={{ gridTemplateColumns: `repeat(${frameCount}, minmax(0, 1fr))` }}
    >
      {Array.from({ length: frameCount }, (_, index) => {
        const ratio =
          frameCount === 1 ? 0.5 : index / Math.max(1, frameCount - 1);
        return (
          <FilmFrame
            key={index}
            url={url}
            time={start + (end - start) * ratio}
            onMediaError={onMediaError}
          />
        );
      })}
    </span>
  );
}

function FilmFrame({
  url,
  time,
  onMediaError,
}: {
  url: string;
  time: number;
  onMediaError?: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    const video = videoRef.current;
    const duration = mediaDuration(video);
    if (video && duration !== null) {
      video.currentTime = clamp(time, 0, duration);
    }
  }, [time]);

  return (
    <video
      ref={videoRef}
      src={url}
      aria-hidden
      muted
      playsInline
      preload="metadata"
      className="pointer-events-none size-full object-cover"
      onLoadedMetadata={(event) => {
        const video = event.currentTarget;
        const duration = mediaDuration(video);
        if (duration !== null) video.currentTime = clamp(time, 0, duration);
      }}
      onError={onMediaError}
    />
  );
}

function TrimEdge({
  side,
  value,
  min,
  max,
  pixelsPerSecond,
  onChange,
  onTrimStart,
  onTrimEnd,
  onCommit,
}: {
  side: "start" | "end";
  value: number;
  min: number;
  max: number;
  pixelsPerSecond: number;
  onChange: (value: number) => void;
  onTrimStart: () => void;
  onTrimEnd: () => void;
  onCommit: () => void;
}) {
  return (
    <button
      type="button"
      role="slider"
      aria-label={side === "start" ? "调整片段入点" : "调整片段出点"}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={value}
      aria-valuetext={timeLabel(value, true)}
      className={cn(
        // Keep the interaction on the actual border. The old 12px handle and
        // its visible knob consumed too much of the clip's usable width.
        "absolute inset-y-0 z-20 w-0.5 touch-none cursor-ew-resize bg-transparent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
        side === "start" ? "left-0" : "right-0",
      )}
      onPointerDown={(event) => {
        event.preventDefault();
        event.stopPropagation();
        event.currentTarget.setPointerCapture(event.pointerId);
        onTrimStart();
        const originX = event.clientX;
        const originValue = value;
        const onMove = (moveEvent: PointerEvent) => {
          const delta = timelinePixelDeltaToSeconds(
            moveEvent.clientX - originX,
            pixelsPerSecond,
          );
          // Trim handles edit source time: dragging left handle right increases start.
          onChange(clamp(originValue + delta, min, max));
        };
        const onUp = () => {
          window.removeEventListener("pointermove", onMove);
          window.removeEventListener("pointerup", onUp);
          onTrimEnd();
          onCommit();
        };
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onUp, { once: true });
      }}
      onKeyDown={(event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        event.stopPropagation();
        onTrimStart();
        const step = event.key === "ArrowLeft" ? -0.1 : 0.1;
        onChange(clamp(value + step, min, max));
        onTrimEnd();
        onCommit();
      }}
    />
  );
}

function TimelineClip({
  segment,
  pixelsPerSecond,
  index,
  selected,
  dragging,
  tool,
  onSelectAt,
  onBlade,
  onEdit,
  onTrimStart,
  onTrimEnd,
  onCommit,
  onDragStart,
  onDragEnd,
  onDrop,
  onMediaError,
}: {
  segment: TrackSegment;
  pixelsPerSecond: number;
  index: number;
  selected: boolean;
  dragging: boolean;
  tool: EditorTool;
  /** Select this segment and seek to the click position (output time via clientX). */
  onSelectAt: (clientX: number) => void;
  onBlade: (clientX: number) => void;
  onEdit: (edit: TimelineClipEdit) => void;
  onTrimStart: () => void;
  onTrimEnd: () => void;
  onCommit: () => void;
  onDragStart: () => void;
  onDragEnd: () => void;
  onDrop: (placement: "before" | "after") => void;
  onMediaError?: (url: string | null) => void;
}) {
  const { source, duration, edit, width, partLabel } = segment;

  return (
    <div
      role="group"
      aria-label={`${partLabel}，片段 ${index + 1}`}
      data-timeline-segment={segment.segment.id}
      data-selected={selected ? "true" : "false"}
      onDragOver={(event) => {
        if (tool === "select") event.preventDefault();
      }}
      onDrop={(event) => {
        if (tool !== "select") return;
        event.preventDefault();
        const rect = event.currentTarget.getBoundingClientRect();
        onDrop(event.clientX < rect.left + rect.width / 2 ? "before" : "after");
      }}
      className={cn(
        "group/clip relative h-[58px] shrink-0 overflow-visible transition-[opacity,filter] duration-150",
        dragging && "opacity-40",
        tool === "blade" && "cursor-crosshair",
      )}
      style={{ width }}
    >
      <div
        className={cn(
          "size-full overflow-hidden rounded-[7px]",
          selected
            ? "ring-2 ring-primary shadow-[0_0_0_1px_oklch(1_0_0/0.35),0_0_16px_oklch(0.75_0.12_250/0.35)]"
            : "ring-1 ring-white/12 opacity-85 group-hover/clip:opacity-100 group-hover/clip:ring-white/30",
        )}
      >
        <Filmstrip
          url={source.url}
          start={edit.start}
          end={edit.end}
          width={width}
          onMediaError={() => onMediaError?.(source.url)}
        />
      </div>
      {/* Hit target: click always selects (and seeks). Not draggable — drag uses the grip. */}
      <button
        type="button"
        aria-label={
          tool === "blade" ? `在此处切片 ${partLabel}` : `选择${partLabel}`
        }
        aria-pressed={selected}
        onPointerDown={(event) => {
          // Stop the track seek handler from fighting selection; we handle it.
          event.stopPropagation();
        }}
        onClick={(event) => {
          event.stopPropagation();
          if (tool === "blade") {
            onBlade(event.clientX);
            return;
          }
          onSelectAt(event.clientX);
        }}
        className="absolute inset-0 z-10 rounded-[7px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60"
      />
      {tool === "select" && (
        <button
          type="button"
          draggable
          aria-label={`拖动排序 ${partLabel}`}
          title="拖动排序"
          className="absolute left-0.5 top-1/2 z-30 flex h-8 w-4 -translate-y-1/2 cursor-grab items-center justify-center rounded bg-black/55 text-white/75 opacity-0 transition hover:bg-black/75 hover:text-white active:cursor-grabbing group-hover/clip:opacity-100"
          onPointerDown={(event) => event.stopPropagation()}
          onDragStart={(event) => {
            event.stopPropagation();
            event.dataTransfer.effectAllowed = "move";
            onDragStart();
          }}
          onDragEnd={onDragEnd}
        >
          <GripVertical className="size-3" aria-hidden />
        </button>
      )}
      <span className="pointer-events-none absolute left-5 top-1 z-20 max-w-[calc(100%-28px)] truncate rounded bg-black/70 px-1.5 py-0.5 text-[10px] font-medium text-white/90">
        {index + 1} · {partLabel}
      </span>
      <span className="pointer-events-none absolute bottom-1 right-1.5 z-20 rounded bg-black/65 px-1 py-0.5 text-[9px] tabular-nums text-white/80">
        {timeLabel(edit.end - edit.start, true)}
      </span>
      {selected && tool === "select" && (
        <>
          <TrimEdge
            side="start"
            value={edit.start}
            min={0}
            max={Math.max(0, edit.end - MIN_CLIP_SECONDS)}
            pixelsPerSecond={pixelsPerSecond}
            onChange={(value) =>
              onEdit({ trim_start_sec: value, trim_end_sec: edit.end })
            }
            onTrimStart={onTrimStart}
            onTrimEnd={onTrimEnd}
            onCommit={onCommit}
          />
          <TrimEdge
            side="end"
            value={edit.end}
            min={Math.min(duration, edit.start + MIN_CLIP_SECONDS)}
            max={duration}
            pixelsPerSecond={pixelsPerSecond}
            onChange={(value) =>
              onEdit({ trim_start_sec: edit.start, trim_end_sec: value })
            }
            onTrimStart={onTrimStart}
            onTrimEnd={onTrimEnd}
            onCommit={onCommit}
          />
        </>
      )}
    </div>
  );
}

function SecondsField({
  label,
  value,
  min,
  max,
  onCommit,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  onCommit: (value: number) => void;
}) {
  const [draft, setDraft] = useState(() =>
    (Math.round(value * 10) / 10).toFixed(1),
  );

  useEffect(() => {
    setDraft((Math.round(value * 10) / 10).toFixed(1));
  }, [value]);

  function commit() {
    const parsed = Number.parseFloat(draft);
    if (!Number.isFinite(parsed)) {
      setDraft((Math.round(value * 10) / 10).toFixed(1));
      return;
    }
    onCommit(Math.min(max, Math.max(min, Math.round(parsed * 10) / 10)));
  }

  return (
    <label className="flex min-w-0 flex-col gap-1">
      <span className="text-[10px] text-muted-foreground">{label}</span>
      <input
        type="number"
        inputMode="decimal"
        step={0.1}
        min={min}
        max={max}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            event.preventDefault();
            event.currentTarget.blur();
          }
        }}
        className="h-8 w-full rounded-md bg-background px-2 text-xs tabular-nums ring-1 ring-border transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
      />
    </label>
  );
}

/** Standalone-editor properties panel for the selected segment. */
function SegmentProperties({
  row,
  index,
  total,
  canDelete,
  canMovePrev,
  canMoveNext,
  onEditTrim,
  onCommit,
  onDuplicate,
  onDelete,
  onMove,
}: {
  row: TrackSegment;
  index: number;
  total: number;
  canDelete: boolean;
  canMovePrev: boolean;
  canMoveNext: boolean;
  onEditTrim: (edit: TimelineClipEdit) => void;
  onCommit: () => void;
  onDuplicate: () => void;
  onDelete: () => void;
  onMove: (delta: number) => void;
}) {
  const { source, duration, edit } = row;
  const actionClass =
    "flex h-8 items-center justify-center gap-1.5 rounded-md px-2 text-xs text-foreground/85 ring-1 ring-border transition hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-30";

  return (
    <section
      className="hidden min-h-0 min-w-0 flex-col overflow-y-auto border-l border-border/70 bg-background lg:flex"
      style={{ gridArea: "properties" }}
      data-testid="segment-properties"
    >
      <div className="flex items-center gap-2 border-b border-border/70 px-4 py-3">
        <SlidersHorizontal className="size-4 text-muted-foreground" aria-hidden />
        <h2 className="text-xs font-semibold">属性</h2>
        <span className="ml-auto text-[10px] tabular-nums text-muted-foreground">
          片段 {index + 1}/{total}
        </span>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-4 px-4 py-4">
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-foreground/90">
            {source.title}
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            片段时长 {timeLabel(edit.end - edit.start, true)} · 源素材{" "}
            {timeLabel(duration)}
          </p>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <SecondsField
            label="入点（秒）"
            value={edit.start}
            min={0}
            max={Math.max(0, edit.end - MIN_CLIP_SECONDS)}
            onCommit={(value) => {
              onEditTrim({ trim_start_sec: value, trim_end_sec: edit.end });
              onCommit();
            }}
          />
          <SecondsField
            label="出点（秒）"
            value={edit.end}
            min={Math.min(duration, edit.start + MIN_CLIP_SECONDS)}
            max={duration}
            onCommit={(value) => {
              onEditTrim({ trim_start_sec: edit.start, trim_end_sec: value });
              onCommit();
            }}
          />
        </div>

        <div className="grid grid-cols-2 gap-2">
          <button type="button" className={actionClass} onClick={onDuplicate}>
            <Copy className="size-3.5" aria-hidden /> 复制片段
          </button>
          <button
            type="button"
            className={cn(actionClass, "hover:bg-destructive/10 hover:text-destructive")}
            onClick={onDelete}
            disabled={!canDelete}
            title={canDelete ? "删除选中片段 (Delete)" : "至少保留一个片段"}
          >
            <Trash2 className="size-3.5" aria-hidden /> 删除
          </button>
          <button
            type="button"
            className={actionClass}
            onClick={() => onMove(-1)}
            disabled={!canMovePrev}
          >
            <ChevronLeft className="size-3.5" aria-hidden /> 前移
          </button>
          <button
            type="button"
            className={actionClass}
            onClick={() => onMove(1)}
            disabled={!canMoveNext}
          >
            <ChevronRight className="size-3.5" aria-hidden /> 后移
          </button>
        </div>

        <p className="mt-auto text-[10px] leading-relaxed text-muted-foreground">
          提示：Cmd/Ctrl+Z 撤销，Cmd/Ctrl+Shift+Z 重做；S 在播放头切片。
        </p>
      </div>
    </section>
  );
}

/** Properties panel for the selected audio segment (volume focus). */
function AudioSegmentProperties({
  segment,
  source,
  range,
  onPatch,
}: {
  segment: TimelineAudioSegment;
  source: TimelineEditorClip | undefined;
  range: { duration: number; start: number; end: number };
  onPatch: (patch: Partial<TimelineAudioSegment>) => void;
}) {
  const volume = Math.min(2, Math.max(0, Number(segment.volume ?? 1)));

  return (
    <section
      className="hidden min-h-0 min-w-0 flex-col overflow-y-auto border-l border-border/70 bg-background lg:flex"
      style={{ gridArea: "properties" }}
      data-testid="audio-segment-properties"
    >
      <div className="flex items-center gap-2 border-b border-border/70 px-4 py-3">
        <SlidersHorizontal className="size-4 text-muted-foreground" aria-hidden />
        <h2 className="text-xs font-semibold">属性</h2>
        <span className="ml-auto text-[10px] tabular-nums text-muted-foreground">
          音频片段
        </span>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-4 px-4 py-4">
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-foreground/90">
            {source?.title || "音频"}
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            片段时长 {timeLabel(range.end - range.start, true)} · 源素材{" "}
            {timeLabel(range.duration)}
          </p>
        </div>

        <label className="flex flex-col gap-2">
          <span className="flex items-center justify-between text-[10px] text-muted-foreground">
            <span>音量</span>
            <span className="tabular-nums text-foreground/80">
              {Math.round(volume * 100)}%
            </span>
          </span>
          <input
            type="range"
            min={0}
            max={2}
            step={0.05}
            value={volume}
            aria-label="音频音量"
            onChange={(event) =>
              onPatch({ volume: Math.min(2, Math.max(0, Number(event.target.value))) })
            }
            className="h-1.5 w-full cursor-pointer appearance-none rounded-full bg-muted accent-primary"
          />
        </label>

        <p className="mt-auto text-[10px] leading-relaxed text-muted-foreground">
          提示：在时间轴上拖动音频块调整位置；切片工具 (C) 或 S 可切断音频，音量导出时混入成片。
        </p>
      </div>
    </section>
  );
}

function EmptySegmentProperties() {
  return (
    <aside
      className="hidden min-h-0 min-w-0 flex-col items-center justify-center border-l border-border/70 bg-card/30 px-6 text-center lg:flex"
      style={{ gridArea: "properties" }}
      aria-label="片段属性"
    >
      <div className="flex size-10 items-center justify-center rounded-xl border border-border bg-muted/50 text-muted-foreground">
        <SlidersHorizontal className="size-4" aria-hidden />
      </div>
      <p className="mt-3 text-xs font-medium text-foreground/80">这里还是空的</p>
      <p className="mt-1 max-w-44 text-[10px] leading-relaxed text-muted-foreground">
        点击时间轴中的片段以编辑裁剪、顺序或音频属性
      </p>
    </aside>
  );
}

/** Overlay video lane (track 2+): blocks are draggable and blade-cuttable. */
function OverlayTimelineLane({
  rows,
  pixelsPerSecond,
  timelineDuration,
  blade,
  selectedId,
  onSelect,
  onMove,
  onMoveCommit,
  onBlade,
  onDragOver,
  onDrop,
}: {
  rows: TrackSegment[];
  pixelsPerSecond: number;
  timelineDuration: number;
  blade?: boolean;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onMove: (id: string, startTimeSec: number) => void;
  onMoveCommit: () => void;
  onBlade: (segmentId: string, clientX: number) => void;
  onDragOver: (event: DragEvent<HTMLElement>) => void;
  onDrop: (event: DragEvent<HTMLElement>) => void;
}) {
  const overlayDragRef = useRef<{
    id: string;
    startX: number;
    origStart: number;
    length: number;
    moved: boolean;
  } | null>(null);

  return (
    <div
      className="relative flex min-h-[64px] items-center border-t border-border/70 bg-muted/20 pb-1 pl-16"
      onDragOver={onDragOver}
      onDrop={onDrop}
    >
      <div className="absolute inset-y-0 left-0 z-10 flex w-14 items-center justify-center border-r border-border/70 bg-background/80 px-2 text-muted-foreground">
        <span title="叠加视频轨道">
          <Layers className="size-3.5" aria-hidden />
        </span>
      </div>
      {rows.map((row) => (
        <button
          key={row.segment.id}
          type="button"
          aria-label={`编辑叠加片段 ${row.partLabel}`}
          aria-pressed={selectedId === row.segment.id}
          onPointerDown={(event) => {
            event.stopPropagation();
            onSelect(selectedId === row.segment.id ? null : row.segment.id);
            event.currentTarget.setPointerCapture(event.pointerId);
            overlayDragRef.current = {
              id: row.segment.id,
              startX: event.clientX,
              origStart: row.outputStart,
              length: row.outputEnd - row.outputStart,
              moved: false,
            };
          }}
          onPointerMove={(event) => {
            const drag = overlayDragRef.current;
            if (!drag || drag.id !== row.segment.id || blade) return;
            const deltaSec = (event.clientX - drag.startX) / pixelsPerSecond;
            if (!drag.moved && Math.abs(deltaSec) * pixelsPerSecond < 3) return;
            drag.moved = true;
            const maxStart = Math.max(0, timelineDuration - drag.length);
            onMove(drag.id, clamp(drag.origStart + deltaSec, 0, maxStart));
          }}
          onPointerUp={(event) => {
            const drag = overlayDragRef.current;
            if (!drag || drag.id !== row.segment.id) return;
            if (event.currentTarget.hasPointerCapture(event.pointerId)) {
              event.currentTarget.releasePointerCapture(event.pointerId);
            }
            overlayDragRef.current = null;
            if (drag.moved) onMoveCommit();
          }}
          onPointerCancel={() => {
            overlayDragRef.current = null;
          }}
          onClick={(event) => {
            if (blade) {
              event.stopPropagation();
              onBlade(row.segment.id, event.clientX);
            }
          }}
          className={cn(
            "absolute top-1/2 z-20 h-[52px] -translate-y-1/2 touch-none overflow-visible rounded-[7px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60",
            blade ? "cursor-crosshair" : "cursor-grab active:cursor-grabbing",
            selectedId === row.segment.id
              ? "ring-2 ring-primary shadow-[0_0_0_1px_oklch(1_0_0/0.35)]"
              : "ring-1 ring-white/25 opacity-90 hover:opacity-100",
          )}
          style={{ left: TIMELINE_LANE_OFFSET_PX + row.outputStart * pixelsPerSecond, width: row.width }}
        >
          <span className="pointer-events-none absolute inset-0 overflow-hidden rounded-[7px]">
            <Filmstrip
              url={row.source.url}
              start={row.edit.start}
              end={row.edit.end}
              width={row.width}
            />
          </span>
          <span className="pointer-events-none absolute left-1.5 top-1 max-w-[calc(100%-12px)] truncate rounded bg-black/70 px-1.5 py-0.5 text-[10px] font-medium text-white/90">
            {row.partLabel}
          </span>
          <span className="pointer-events-none absolute bottom-1 right-1.5 rounded bg-black/65 px-1 py-0.5 text-[9px] tabular-nums text-white/80">
            {timeLabel(row.outputEnd - row.outputStart, true)}
          </span>
        </button>
      ))}
      {!rows.length && (
        <span className="pointer-events-none absolute left-20 top-1/2 -translate-y-1/2 whitespace-nowrap text-[10px] text-muted-foreground/55">
          从素材列表拖入视频，作为画中画叠加在主轨之上
        </span>
      )}
    </div>
  );
}

function AudioTimelineLane({
  segments,
  sources,
  durations,
  pixelsPerSecond,
  timelineDuration,
  blade,
  selectedId,
  onSelect,
  onMove,
  onMoveCommit,
  onBlade,
  onDelete,
}: {
  segments: TimelineAudioSegment[];
  sources: TimelineEditorClip[];
  durations: ClipDurationMap;
  pixelsPerSecond: number;
  timelineDuration: number;
  /** Blade tool active — clicking a block cuts it at that position. */
  blade?: boolean;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  /** Live update of start_time_sec while dragging. */
  onMove: (id: string, startTimeSec: number) => void;
  /** Called once when a drag gesture ends. */
  onMoveCommit: () => void;
  /** Blade-tool click: cut this block at the pointer's output time. */
  onBlade: (segmentId: string, clientX: number) => void;
  onDelete?: (segmentId: string) => void;
}) {
  const sourceById = new Map(sources.map((source) => [source.id, source]));
  const audioDragRef = useRef<{
    id: string;
    startX: number;
    origStart: number;
    length: number;
    moved: boolean;
  } | null>(null);

  return (
    <div
      className="relative flex min-h-12 items-center border-b border-border/70 bg-muted/20 pb-1"
      data-testid="audio-timeline-track"
    >
      <div className="absolute inset-y-0 left-0 z-10 flex w-14 items-center justify-center border-r border-border/70 bg-background/80 px-2 text-muted-foreground">
        <span title="音频轨道">
          <Volume2 className="size-3.5" aria-hidden />
        </span>
      </div>
      {segments.map((segment) => {
        const source = sourceById.get(segment.source_id);
        const startTime = Math.max(0, Number(segment.start_time_sec || 0));
        const duration = Math.max(
          0.2,
          Number(durations[segment.source_id] || source?.durationSec || 1),
        );
        const trimStart = Math.min(duration - 0.2, Math.max(0, Number(segment.trim_start_sec || 0)));
        const trimEnd = Math.min(duration, Math.max(trimStart + 0.2, Number(segment.trim_end_sec ?? duration)));
        const width = Math.max(40, (trimEnd - trimStart) * pixelsPerSecond);
        return (
          <button
            key={segment.id}
            type="button"
            aria-label={`编辑音频 ${source?.title || segment.source_id}`}
            aria-pressed={selectedId === segment.id}
            onPointerDown={(event) => {
              // Mirror video clips: keep the track's seek handler out of the
              // way so clicks land on selection / dragging.
              event.stopPropagation();
              onSelect(selectedId === segment.id ? null : segment.id);
              event.currentTarget.setPointerCapture(event.pointerId);
              audioDragRef.current = {
                id: segment.id,
                startX: event.clientX,
                origStart: startTime,
                length: trimEnd - trimStart,
                moved: false,
              };
            }}
            onPointerMove={(event) => {
              const drag = audioDragRef.current;
              if (!drag || drag.id !== segment.id || blade) return;
              const deltaSec = (event.clientX - drag.startX) / pixelsPerSecond;
              if (!drag.moved && Math.abs(deltaSec) * pixelsPerSecond < 3) return;
              drag.moved = true;
              const maxStart = Math.max(0, timelineDuration - drag.length);
              onMove(drag.id, clamp(drag.origStart + deltaSec, 0, maxStart));
            }}
            onPointerUp={(event) => {
              const drag = audioDragRef.current;
              if (!drag || drag.id !== segment.id) return;
              if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                event.currentTarget.releasePointerCapture(event.pointerId);
              }
              audioDragRef.current = null;
              if (drag.moved) onMoveCommit();
            }}
            onPointerCancel={() => {
              audioDragRef.current = null;
            }}
            onClick={(event) => {
              if (blade) {
                event.stopPropagation();
                onBlade(segment.id, event.clientX);
              }
            }}
            className={cn(
              "group/audio absolute top-1/2 z-20 h-8 -translate-y-1/2 touch-none overflow-hidden rounded bg-primary/75 px-2 text-left text-[10px] text-primary-foreground transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
              blade ? "cursor-crosshair" : "cursor-grab active:cursor-grabbing",
              selectedId === segment.id && "ring-2 ring-primary ring-offset-1 ring-offset-background",
            )}
            style={{ left: TIMELINE_LANE_OFFSET_PX + startTime * pixelsPerSecond, width }}
          >
            <span className="block truncate">{source?.title || "音频"}</span>
            <span className="block text-[9px] opacity-80">{(segment.volume ?? 1).toFixed(1)}×</span>
            {onDelete ? (
              <span
                role="button"
                tabIndex={-1}
                aria-label={`删除音频 ${source?.title || segment.source_id}`}
                title="删除该音频片段"
                onPointerDown={(event) => {
                  event.stopPropagation();
                  event.preventDefault();
                  onDelete(segment.id);
                }}
                onClick={(event) => event.stopPropagation()}
                className={cn(
                  "absolute right-0.5 top-0.5 z-10 flex size-4 items-center justify-center rounded bg-black/65 text-white/85 transition hover:bg-destructive",
                  selectedId === segment.id
                    ? "opacity-100"
                    : "pointer-events-none opacity-0 group-hover/audio:opacity-100 group-hover/audio:pointer-events-auto",
                )}
              >
                <X className="size-2.5" aria-hidden />
              </span>
            ) : null}
          </button>
        );
      })}
      {!segments.length && (
        <span className="pointer-events-none absolute left-20 top-1/2 -translate-y-1/2 whitespace-nowrap text-[10px] text-muted-foreground/55">
          连接 TTS 或 BGM 节点后，音频会显示在这里；拖动调整位置
        </span>
      )}
    </div>
  );
}

export function CanvasTimelineEditor({
  clips,
  audioClips = [],
  operationConfig,
  onApply,
  onApplyAndRun,
  workspace = false,
  openCut = false,
  exportState = null,
  hideExportAction = false,
}: {
  clips: TimelineEditorClip[];
  audioClips?: TimelineEditorClip[];
  operationConfig?: FreeNodeOperationConfig;
  onApply: (config: FreeNodeOperationConfig) => void;
  onApplyAndRun: (config: FreeNodeOperationConfig) => void;
  workspace?: boolean;
  /** Render the preview and timeline as named grid areas for the standalone editor. */
  openCut?: boolean;
  /** Latest server render status for the composed timeline (export flow). */
  exportState?: TimelineExportState | null;
  hideExportAction?: boolean;
}) {
  const clipsRef = useRef(clips);
  const rootRef = useRef<HTMLElement>(null);
  const trackRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const previewRef = useRef<MediaPlayerHandle>(null);
  const audioPreviewRef = useRef<HTMLAudioElement>(null);
  const playRafRef = useRef<number | null>(null);
  const segmentsRef = useRef<TimelineSegment[]>([]);
  const selectedIdRef = useRef<string | null>(null);
  const operationConfigRef = useRef(operationConfig);
  const onApplyRef = useRef(onApply);
  clipsRef.current = clips;
  operationConfigRef.current = operationConfig;
  onApplyRef.current = onApply;

  const [durations, setDurations] = useState<ClipDurationMap>({});
  /** blob: URLs resolved from the browser Cache API, keyed by source URL. */
  const [cachedUrls, setCachedUrls] = useState<Record<string, string>>({});
  const [failedCachedUrls, setFailedCachedUrls] = useState<Set<string>>(
    () => new Set(),
  );
  const cachedBlobUrlsRef = useRef<Set<string>>(new Set());
  const inflightCacheRef = useRef<Set<string>>(new Set());
  const [segments, setSegments] = useState<TimelineSegment[]>(() =>
    hydrateTimelineSegments(clips, operationConfig),
  );
  const [audioSegments, setAudioSegments] = useState<TimelineAudioSegment[]>(() =>
    hydrateTimelineAudioSegments(audioClips, operationConfig),
  );
  const [overlaySegments, setOverlaySegments] = useState<TimelineOverlaySegment[]>(
    () => hydrateTimelineOverlaySegments(clips, operationConfig),
  );
  const [selectedId, setSelectedId] = useState<string | null>(
    () => hydrateTimelineSegments(clips, operationConfig)[0]?.id || null,
  );
  const [selectedAudioId, setSelectedAudioId] = useState<string | null>(null);
  const [selectedOverlayId, setSelectedOverlayId] = useState<string | null>(null);
  /** Overlay lanes stay hidden until the user asks for one or adds a block. */
  const [overlayLaneRequested, setOverlayLaneRequested] = useState(false);
  const [playhead, setPlayhead] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [playScope, setPlayScope] = useState<PlayScope>("segment");
  const [muted, setMuted] = useState(false);
  const [videoMuted, setVideoMuted] = useState(
    () => operationConfig?.video_muted ?? false,
  );
  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [dragOverTime, setDragOverTime] = useState<number | null>(null);
  const [viewportWidth, setViewportWidth] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [tool, setTool] = useState<EditorTool>("select");
  /** Undo/redo stacks for committed timeline edits (max 50 steps). */
  const historyRef = useRef<{
    past: TimelineSegment[][];
    future: TimelineSegment[][];
  }>({ past: [], future: [] });
  const [historyInfo, setHistoryInfo] = useState({ undo: false, redo: false });
  const [downloadingExport, setDownloadingExport] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  /** 1 = auto-fit scale; user can zoom in/out for finer cuts. */
  const [zoom, setZoom] = useState(1);
  const zoomRef = useRef(1);
  const [timelineScaleLocked, setTimelineScaleLocked] = useState(false);
  const lockedPixelsPerSecondRef = useRef(0);
  const playScopeRef = useRef<PlayScope>("segment");
  const trackSegmentsRef = useRef<TrackSegment[]>([]);
  zoomRef.current = zoom;
  playScopeRef.current = playScope;
  const previousOrderKeyRef = useRef(
    hydrateTimelineSegments(clips, operationConfig)
      .map((segment) => segment.id)
      .join("|"),
  );
  /** Last committed segment snapshot — the baseline every undo restores to. */
  const committedSegmentsRef = useRef<TimelineSegment[]>(segments);
  const committedKeyRef = useRef<string>(JSON.stringify(segments));

  segmentsRef.current = segments;
  selectedIdRef.current = selectedId;
  const commitConfigRef = useRef(commitConfig);
  commitConfigRef.current = commitConfig;

  function focusEditor() {
    rootRef.current?.focus({ preventScroll: true });
  }

  const sourceIds = clips.map((clip) => clip.id).join("|");
  const audioSourceIds = audioClips.map((clip) => clip.id).join("|");
  const configKey = JSON.stringify({
    segments: operationConfig?.timeline_segments || [],
    order: operationConfig?.clip_order || [],
    edits: operationConfig?.clip_edits || {},
    excluded: operationConfig?.excluded_clip_ids || [],
    audio: operationConfig?.audio_segments || [],
  });

  useEffect(() => {
    const next = hydrateTimelineSegments(clipsRef.current, {
      timeline_segments: operationConfig?.timeline_segments,
      clip_order: operationConfig?.clip_order,
      clip_edits: operationConfig?.clip_edits,
      excluded_clip_ids: operationConfig?.excluded_clip_ids,
    });
    const nextAudio = hydrateTimelineAudioSegments(audioClips, operationConfig);
    const nextOverlays = hydrateTimelineOverlaySegments(clipsRef.current, {
      timeline_segments: operationConfig?.timeline_segments,
      clip_order: operationConfig?.clip_order,
      clip_edits: operationConfig?.clip_edits,
      excluded_clip_ids: operationConfig?.excluded_clip_ids,
      overlay_segments: operationConfig?.overlay_segments,
    });
    setSegments(next);
    setAudioSegments(nextAudio);
    setOverlaySegments(nextOverlays);
    setSelectedAudioId((current) =>
      current && nextAudio.some((segment) => segment.id === current)
        ? current
        : null,
    );
    setSelectedOverlayId((current) =>
      current && nextOverlays.some((segment) => segment.id === current)
        ? current
        : null,
    );
    setVideoMuted(operationConfig?.video_muted ?? false);
    setSelectedId((current) =>
      current && next.some((segment) => segment.id === current)
        ? current
        : next[0]?.id || null,
    );
    setDirty(false);
    setTimelineScaleLocked(false);
    lockedPixelsPerSecondRef.current = 0;
    committedSegmentsRef.current = next;
    committedKeyRef.current = JSON.stringify(next);
    historyRef.current = { past: [], future: [] };
    setHistoryInfo({ undo: false, redo: false });
    // only rehydrate when upstream sources / saved config change
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceIds, audioSourceIds, configKey]);

  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    const update = () => setViewportWidth(element.clientWidth);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  // Cache clip media in the browser (Cache API + blob URLs) so playback,
  // scrubbing, and filmstrips run on local bytes instead of re-streaming the
  // online asset on every seek.
  useEffect(() => {
    let cancelled = false;
    for (const clip of clips) {
      const url = clip.url;
      if (!url || cachedUrls[url] || inflightCacheRef.current.has(url)) continue;
      inflightCacheRef.current.add(url);
      void resolveCachedMediaUrl(url)
        .then((blobUrl) => {
          if (cancelled || !blobUrl) return;
          cachedBlobUrlsRef.current.add(blobUrl);
          setCachedUrls((current) => ({ ...current, [url]: blobUrl }));
        })
        .finally(() => {
          inflightCacheRef.current.delete(url);
        });
    }
    return () => {
      cancelled = true;
    };
    // cachedUrls is intentionally omitted: the guard above prevents refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clips]);

  // Release blob handles when the editor unmounts; the Cache API copies stay.
  useEffect(
    () => () => {
      for (const blobUrl of cachedBlobUrlsRef.current) {
        URL.revokeObjectURL(blobUrl);
      }
      cachedBlobUrlsRef.current.clear();
    },
    [],
  );

  const resolvedClips = useMemo(
    () =>
      clips.map((clip) => ({
        ...clip,
        url:
          (clip.url && !failedCachedUrls.has(clip.url) && cachedUrls[clip.url]) ||
          clip.url,
      })),
    [clips, cachedUrls, failedCachedUrls],
  );

  function fallbackFromCachedUrl(resolvedUrl: string | null) {
    if (!resolvedUrl?.startsWith("blob:")) return;
    const originalUrl = Object.entries(cachedUrls).find(
      ([, cachedUrl]) => cachedUrl === resolvedUrl,
    )?.[0];
    if (!originalUrl) return;
    setFailedCachedUrls((current) => {
      if (current.has(originalUrl)) return current;
      const next = new Set(current);
      next.add(originalUrl);
      return next;
    });
    setCachedUrls((current) => {
      if (!current[originalUrl]) return current;
      const next = { ...current };
      delete next[originalUrl];
      return next;
    });
  }

  const sourceById = useMemo(() => {
    const map = new Map<string, TimelineEditorClip>();
    for (const clip of resolvedClips) map.set(clip.id, clip);
    return map;
  }, [resolvedClips]);

  const trackSegments = useMemo(() => {
    const normalized = segments
      .map((segment) => {
        const source = sourceById.get(segment.source_id);
        if (!source) return null;
        const duration =
          durations[source.id] || source.durationSec || 1;
        return {
          segment,
          source,
          duration,
          edit: normalizeSegmentEdit(segment, duration),
        };
      })
      .filter(
        (
          item,
        ): item is {
          segment: TimelineSegment;
          source: TimelineEditorClip;
          duration: number;
          edit: { start: number; end: number };
        } => Boolean(item),
      );

    const totalOutput = normalized.reduce(
      (sum, item) => sum + item.edit.end - item.edit.start,
      0,
    );
    const pixelsPerSecond = timelineScaleLocked
      ? lockedPixelsPerSecondRef.current
      : timelineZoomedPixelsPerSecond(totalOutput, zoom);
    let outputCursor = 0;

    // Part labels: "开场" or "开场 · 2/3" when sliced
    const sourceCounts = new Map<string, number>();
    for (const item of normalized) {
      sourceCounts.set(
        item.source.id,
        (sourceCounts.get(item.source.id) || 0) + 1,
      );
    }
    const sourceIndex = new Map<string, number>();

    return normalized.map(({ segment, source, duration, edit }): TrackSegment => {
      const outputLength = edit.end - edit.start;
      const seen = (sourceIndex.get(source.id) || 0) + 1;
      sourceIndex.set(source.id, seen);
      const total = sourceCounts.get(source.id) || 1;
      const partLabel =
        total > 1 ? `${source.title} · ${seen}/${total}` : source.title;
      const row: TrackSegment = {
        segment,
        source,
        duration,
        edit,
        outputStart: outputCursor,
        outputEnd: outputCursor + outputLength,
        width: Math.max(36, outputLength * pixelsPerSecond),
        partLabel,
      };
      outputCursor = row.outputEnd;
      return row;
    });
  }, [durations, segments, sourceById, timelineScaleLocked, zoom]);

  const mainOutputDuration = trackSegments.at(-1)?.outputEnd || 0;
  const overlayEndMax = overlaySegments.reduce((max, segment) => {
    const source = sourceById.get(segment.source_id);
    const duration = Math.max(
      MIN_CLIP_SECONDS,
      Number(durations[segment.source_id] || source?.durationSec || 1),
    );
    const edit = normalizeSegmentEdit(segment, duration);
    return Math.max(max, segment.start_time_sec + (edit.end - edit.start));
  }, 0);
  const outputDuration = Math.max(mainOutputDuration, overlayEndMax);
  const timelinePixelsPerSecond = timelineScaleLocked
    ? lockedPixelsPerSecondRef.current
    : timelineZoomedPixelsPerSecond(outputDuration, zoom);
  // Keep a little runway after the last clip so the ruler remains useful for
  // adding media and always fills the visible editor width.
  const rulerDuration = Math.max(outputDuration + 5, 10);
  const timelineDuration = Math.max(
    outputDuration,
    rulerDuration,
    viewportWidth / timelinePixelsPerSecond,
  );
  const trackWidth = Math.max(
    320,
    viewportWidth,
    TIMELINE_LANE_OFFSET_PX + timelineDuration * timelinePixelsPerSecond + 48,
  );
  const selectedSegment =
    trackSegments.find((item) => item.segment.id === selectedId) ||
    trackSegments[0];
  const selectedIndex = selectedSegment
    ? trackSegments.findIndex(
        (item) => item.segment.id === selectedSegment.segment.id,
      )
    : -1;
  const previewMuted = muted || videoMuted;
  trackSegmentsRef.current = trackSegments;
  const outputDurationRef = useRef(outputDuration);
  outputDurationRef.current = outputDuration;

  /** Overlay rows shaped like TrackSegment so preview/playback share logic. */
  const overlayVisualRows = useMemo<TrackSegment[]>(() => {
    return [...overlaySegments]
      .sort((a, b) => a.track - b.track)
      .map((segment): TrackSegment | null => {
        const source = sourceById.get(segment.source_id);
        if (!source) return null;
        const duration = Math.max(
          MIN_CLIP_SECONDS,
          Number(durations[segment.source_id] || source.durationSec || 1),
        );
        const edit = normalizeSegmentEdit(
          {
            trim_start_sec: segment.trim_start_sec,
            trim_end_sec: segment.trim_end_sec,
          },
          duration,
        );
        const length = edit.end - edit.start;
        return {
          segment: { id: segment.id, source_id: segment.source_id },
          source,
          duration,
          edit,
          outputStart: segment.start_time_sec,
          outputEnd: segment.start_time_sec + length,
          width: Math.max(36, length * timelinePixelsPerSecond),
          partLabel: source.title,
        };
      })
      .filter((row): row is TrackSegment => Boolean(row));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [overlaySegments, sourceById, durations, timelinePixelsPerSecond]);
  const overlayVisualRef = useRef(overlayVisualRows);
  overlayVisualRef.current = overlayVisualRows;

  /** Topmost visual row at an output time: overlays win over the main track. */
  function visualRowAt(time: number): TrackSegment | null {
    const covering = overlayVisualRef.current.filter(
      (row) => time >= row.outputStart && time < row.outputEnd,
    );
    if (covering.length) return covering[covering.length - 1];
    return rowAtOutputTime(time);
  }

  function sourceTimeAtPlayhead(head: number, row = selectedSegment) {
    if (!row) return 0;
    const local = clamp(
      head - row.outputStart,
      0,
      Math.max(0, row.outputEnd - row.outputStart),
    );
    return row.edit.start + local;
  }

  function segmentAtOutputTime(time: number) {
    return (
      trackSegments.find(
        (item) => time >= item.outputStart && time < item.outputEnd,
      ) ||
      trackSegments.find(
        (item) => time >= item.outputStart && time <= item.outputEnd,
      ) ||
      trackSegments.at(-1) ||
      null
    );
  }

  useEffect(() => {
    setPlayhead((current) => clamp(current, 0, outputDuration));
  }, [outputDuration]);

  const orderKey = segments.map((segment) => segment.id).join("|");
  useEffect(() => {
    if (previousOrderKeyRef.current === orderKey) return;
    previousOrderKeyRef.current = orderKey;
    setPlayhead(selectedSegment?.outputStart || 0);
    setPlaying(false);
  }, [orderKey, selectedSegment?.outputStart]);

  function rowAtOutputTime(time: number, rows = trackSegmentsRef.current) {
    return (
      rows.find((item) => time >= item.outputStart && time < item.outputEnd) ||
      rows.find((item) => time >= item.outputStart && time <= item.outputEnd) ||
      rows.at(-1) ||
      null
    );
  }

  function sourceTimeForRow(head: number, row: TrackSegment) {
    const local = clamp(
      head - row.outputStart,
      0,
      Math.max(0, row.outputEnd - row.outputStart),
    );
    return row.edit.start + local;
  }

  // Keep muted flag on the element (also after src changes).
  useEffect(() => {
    const video = previewRef.current?.video;
    if (video) video.muted = previewMuted;
  }, [previewMuted, playhead, playing]);

  // Sync preview frame to playhead when paused.
  useEffect(() => {
    const video = previewRef.current?.video;
    const row = visualRowAt(playhead) || selectedSegment;
    if (!video || !row?.source.url || playing) return;
    const target = sourceTimeAtPlayhead(playhead, row);
    if (Math.abs(video.currentTime - target) > 0.04) {
      video.currentTime = target;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playhead, playing, selectedSegment?.segment.id, trackSegments]);

  // Keep the first connected voice track aligned with the virtual playhead.
  // The exported mix is authoritative; this lightweight preview gives users
  // immediate feedback while they edit the TTS clip in the timeline.
  useEffect(() => {
    const audio = audioPreviewRef.current;
    const segment = audioSegments[0];
    const source = segment && audioClips.find((clip) => clip.id === segment.source_id);
    if (!audio || !segment || !source?.url) return;
    const trimStart = Math.max(0, Number(segment.trim_start_sec || 0));
    const trimEnd = Number(
      segment.trim_end_sec ??
        durations[segment.source_id] ??
        source.durationSec ??
        trimStart + 1,
    );
    const start = Math.max(0, Number(segment.start_time_sec || 0));
    const end = start + Math.max(0.2, trimEnd - trimStart);
    audio.volume = Math.min(1, Math.max(0, Number(segment.volume ?? 1)));
    if (!playing || playhead < start || playhead >= end) {
      audio.pause();
      return;
    }
    const target = trimStart + (playhead - start);
    if (Math.abs(audio.currentTime - target) > 0.12) audio.currentTime = target;
    void audio.play().catch(() => undefined);
    // durations only refines trimEnd fallback; playhead ticks cover updates.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [audioClips, audioSegments, playhead, playing]);

  // Playback: timeline-wide or selected-segment only, with audio when unmuted.
  useEffect(() => {
    if (!playing) {
      if (playRafRef.current !== null) {
        cancelAnimationFrame(playRafRef.current);
        playRafRef.current = null;
      }
      previewRef.current?.pause();
      return;
    }
    const video = previewRef.current?.video;
    const total = outputDurationRef.current;
    if (!video || total <= 0) {
      setPlaying(false);
      return;
    }
    video.muted = previewMuted;

    const resolveEnd = (head: number) => {
      if (playScopeRef.current !== "segment") return total;
      const rows = trackSegmentsRef.current;
      const selected = selectedIdRef.current;
      const row =
        rows.find((item) => item.segment.id === selected) ||
        rowAtOutputTime(head, rows);
      return row?.outputEnd ?? total;
    };

    const resolveStart = (head: number) => {
      if (playScopeRef.current !== "segment") {
        return head >= total - 0.05 ? 0 : head;
      }
      const rows = trackSegmentsRef.current;
      const selected = selectedIdRef.current;
      const row =
        rows.find((item) => item.segment.id === selected) ||
        rowAtOutputTime(head, rows);
      if (!row) return head;
      // Restart the segment when playhead sits past / at its end.
      if (head < row.outputStart || head >= row.outputEnd - 0.05) {
        return row.outputStart;
      }
      return head;
    };

    let last = performance.now();
    // Initialize from the render that started playback. Waiting for the
    // state updater below leaves a frame where playback is running with 0 as
    // the head, which makes "本段" jump to the first clip and stop.
    const start = resolveStart(playhead);
    let lastHead = start;

    const syncVideo = (head: number) => {
      const row = visualRowAt(head);
      if (!row?.source.url) return;
      const target = sourceTimeForRow(head, row);
      if (Math.abs(video.currentTime - target) > 0.12) {
        video.currentTime = target;
      }
      if (video.paused) void video.play().catch(() => setPlaying(false));
    };

    setPlayhead(start);
    // Defer seek until after React applies the correct src for this head.
    queueMicrotask(() => syncVideo(start));

    const tick = (now: number) => {
      const dt = (now - last) / 1000;
      last = now;
      const current = lastHead;
      const row = visualRowAt(current);
      const end = resolveEnd(current);
      let next = current + dt;

      // The media element is the source of truth while it is actually
      // playing. RAF/wall-clock time drifts from the decoder clock (and is
      // especially noticeable after a source switch), so map the current
      // source time back onto the virtual output timeline every frame.
      if (
        row &&
        video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA &&
        Number.isFinite(video.currentTime) &&
        !video.paused
      ) {
        const local = clamp(
          video.currentTime - row.edit.start,
          0,
          Math.max(0, row.outputEnd - row.outputStart),
        );
        next = row.outputStart + local;
      }

      if (row && next >= row.outputEnd - 0.04) {
        const overlayActive = overlayVisualRef.current.some(
          (candidate) => candidate.segment.id === row.segment.id,
        );
        if (overlayActive) {
          if (next >= end - 0.02) {
            lastHead = next;
            setPlayhead(next);
            setPlaying(false);
          } else {
            // Overlay finished — keep wall-clock running; visualRowAt picks
            // the underlying main-track clip on the next frame.
            lastHead = next;
            setPlayhead(next);
            if (video.paused) syncVideo(next);
          }
        } else {
          const rows = trackSegmentsRef.current;
          const rowIndex = rows.findIndex(
            (candidate) => candidate.segment.id === row.segment.id,
          );
          const nextRow = rows[rowIndex + 1];
          if (playScopeRef.current === "timeline" && nextRow) {
            // Move the virtual playhead first. The key on MediaPlayer then
            // loads the next source and onLoadedMetadata seeks to its trim in.
            next = nextRow.outputStart;
            lastHead = next;
            setPlayhead(next);
          } else {
            next = end;
            lastHead = next;
            setPlayhead(next);
            setPlaying(false);
          }
        }
      } else {
        lastHead = next;
        setPlayhead(next);
        // When metadata is still loading, retain the small wall-clock
        // fallback so playback can reach the first real media frame. Once
        // currentTime is advancing, the branch above takes over.
        if (video.paused) syncVideo(next);
      }
      playRafRef.current = requestAnimationFrame(tick);
    };
    playRafRef.current = requestAnimationFrame(tick);
    return () => {
      if (playRafRef.current !== null) {
        cancelAnimationFrame(playRafRef.current);
        playRafRef.current = null;
      }
      video.pause();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, previewMuted, playScope]);

  // Trap wheel on the whole editor so trackpad pan never moves the canvas.
  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      event.stopPropagation();
      if (event.ctrlKey || event.metaKey) {
        const direction = event.deltaY > 0 ? -1 : 1;
        const next = clampTimelineZoom(
          zoomRef.current + direction * TIMELINE_ZOOM_STEP,
        );
        zoomRef.current = next;
        setZoom(next);
        return;
      }
      const scroller = scrollRef.current;
      if (!scroller) return;
      // Trackpads send deltaX; mouse wheels mainly deltaY — both pan the strip.
      scroller.scrollLeft += event.deltaX + event.deltaY;
    };
    root.addEventListener("wheel", onWheel, { passive: false, capture: true });
    return () => root.removeEventListener("wheel", onWheel, true);
  }, []);

  function outputTimeToPixels(seconds: number) {
    return TIMELINE_LANE_OFFSET_PX + timelineTimeToPixels(
      clamp(seconds, 0, timelineDuration),
      timelinePixelsPerSecond,
    );
  }

  function pixelsToOutputTime(pixels: number) {
    return timelinePixelsToTime(
      pixels - TIMELINE_LANE_OFFSET_PX,
      timelinePixelsPerSecond,
      timelineDuration,
    );
  }

  function audioClipRange(segment: TimelineAudioSegment) {
    const source = audioClips.find((clip) => clip.id === segment.source_id);
    const duration = Math.max(
      0.2,
      Number(durations[segment.source_id] || source?.durationSec || 1),
    );
    const start = Math.min(duration - 0.2, Math.max(0, Number(segment.trim_start_sec || 0)));
    const end = Math.min(duration, Math.max(start + 0.2, Number(segment.trim_end_sec ?? duration)));
    return { duration, start, end };
  }

  function updateAudioSegment(id: string, patch: Partial<TimelineAudioSegment>) {
    const next = audioSegments.map((segment) =>
      segment.id === id ? { ...segment, ...patch } : segment,
    );
    setAudioSegments(next);
    setDirty(true);
    return next;
  }

  function commitAudioSegments(next: TimelineAudioSegment[]) {
    setAudioSegments(next);
    onApply({
      ...configFrom(segments),
      ...serializeTimelineAudioConfig(next, operationConfig),
    });
    setDirty(false);
  }

  const audioSegmentsRef = useRef(audioSegments);
  audioSegmentsRef.current = audioSegments;

  function moveAudioSegment(id: string, startTimeSec: number) {
    updateAudioSegment(id, {
      start_time_sec: Math.max(0, Math.round(startTimeSec * 100) / 100),
    });
  }

  function commitCurrentAudio() {
    commitAudioSegments(audioSegmentsRef.current);
  }

  const overlaySegmentsRef = useRef(overlaySegments);
  overlaySegmentsRef.current = overlaySegments;
  const selectedOverlayIdRef = useRef(selectedOverlayId);
  selectedOverlayIdRef.current = selectedOverlayId;
  const deleteOverlayRef = useRef(() => {});
  deleteOverlayRef.current = deleteSelectedOverlay;
  const selectedAudioIdRef = useRef(selectedAudioId);
  selectedAudioIdRef.current = selectedAudioId;
  const deleteAudioRef = useRef(() => {});
  deleteAudioRef.current = deleteSelectedAudio;
  const deleteVideoRef = useRef(() => {});
  deleteVideoRef.current = deleteSelected;

  function commitOverlaySegments(next: TimelineOverlaySegment[]) {
    setOverlaySegments(next);
    onApply({
      ...configFrom(segments),
      ...serializeTimelineAudioConfig(audioSegmentsRef.current, operationConfig),
      ...serializeTimelineOverlayConfig(next, operationConfig),
    });
    setDirty(false);
  }

  function updateOverlaySegment(
    id: string,
    patch: Partial<TimelineOverlaySegment>,
  ) {
    const next = overlaySegments.map((segment) =>
      segment.id === id ? { ...segment, ...patch } : segment,
    );
    setOverlaySegments(next);
    setDirty(true);
    return next;
  }

  function moveOverlaySegment(id: string, startTimeSec: number) {
    updateOverlaySegment(id, {
      start_time_sec: Math.max(0, Math.round(startTimeSec * 100) / 100),
    });
  }

  function commitCurrentOverlays() {
    commitOverlaySegments(overlaySegmentsRef.current);
  }

  function deleteSelectedOverlay() {
    const current = overlaySegmentsRef.current;
    const id = selectedOverlayId;
    if (!id || !current.some((segment) => segment.id === id)) return;
    commitOverlaySegments(current.filter((segment) => segment.id !== id));
    setSelectedOverlayId(null);
  }

  function deleteSelectedAudio() {
    const current = audioSegmentsRef.current;
    const id = selectedAudioId;
    if (!id || !current.some((segment) => segment.id === id)) return;
    commitAudioSegments(current.filter((segment) => segment.id !== id));
    setSelectedAudioId(null);
  }

  /** Blade cut of one overlay block at an output-time position. */
  function splitOverlayAtOutputTime(
    outputTime: number,
    segment: TimelineOverlaySegment,
  ) {
    const source = sourceById.get(segment.source_id);
    const duration = Math.max(
      MIN_CLIP_SECONDS,
      Number(durations[segment.source_id] || source?.durationSec || 1),
    );
    const edit = normalizeSegmentEdit(segment, duration);
    const local = outputTime - segment.start_time_sec;
    if (
      local < MIN_CLIP_SECONDS ||
      edit.end - edit.start - local < MIN_CLIP_SECONDS
    ) {
      return false;
    }
    const cutTrim = edit.start + local;
    const rightId = newTimelineSegmentId("overlay");
    commitOverlaySegments(
      overlaySegmentsRef.current.flatMap((item) =>
        item.id !== segment.id
          ? [item]
          : [
              { ...item, trim_end_sec: cutTrim },
              {
                ...item,
                id: rightId,
                start_time_sec: Math.max(0, outputTime),
                trim_start_sec: cutTrim,
              },
            ],
      ),
    );
    return true;
  }

  function bladeOnOverlaySegment(segmentId: string, clientX: number) {
    focusEditor();
    setSelectedOverlayId(segmentId);
    const segment = overlaySegmentsRef.current.find(
      (item) => item.id === segmentId,
    );
    if (!segment) return;
    setPlaying(false);
    splitOverlayAtOutputTime(outputTimeFromClientX(clientX), segment);
  }

  /** Drop an asset from the library onto an overlay lane. */
  function handleOverlayDrop(
    event: DragEvent<HTMLElement>,
    track: number | null,
  ) {
    const sourceId = event.dataTransfer.getData(
      "application/x-boombubble-clip",
    );
    if (!sourceId) return;
    event.preventDefault();
    event.stopPropagation();
    const source = clipsRef.current.find((clip) => clip.id === sourceId);
    if (!source) return;
    const dropTime = outputTimeFromClientX(event.clientX);
    const nextTrack =
      track ??
      overlaySegmentsRef.current.reduce(
        (max, segment) => Math.max(max, segment.track),
        1,
      ) + 1;
    const segment: TimelineOverlaySegment = {
      id: newTimelineSegmentId("overlay"),
      source_id: sourceId,
      track: Math.max(2, nextTrack),
      start_time_sec: Math.max(0, Math.round(dropTime * 100) / 100),
    };
    setPlaying(false);
    commitOverlaySegments([...overlaySegmentsRef.current, segment]);
    setSelectedOverlayId(segment.id);
    setDragOverTime(null);
  }

  /** Blade cut of one audio block at an output-time position. */
  function splitAudioAtOutputTime(
    outputTime: number,
    segment: TimelineAudioSegment,
  ) {
    const range = audioClipRange(segment);
    const local = outputTime - Math.max(0, Number(segment.start_time_sec || 0));
    if (
      local < MIN_CLIP_SECONDS ||
      range.end - range.start - local < MIN_CLIP_SECONDS
    ) {
      return false;
    }
    const cutTrim = range.start + local;
    const rightId = `${segment.id}-b${Date.now().toString(36)}`;
    commitAudioSegments(
      audioSegmentsRef.current.flatMap((item) =>
        item.id !== segment.id
          ? [item]
          : [
              { ...item, trim_end_sec: cutTrim },
              {
                id: rightId,
                source_id: item.source_id,
                start_time_sec: Math.max(0, outputTime),
                trim_start_sec: cutTrim,
                trim_end_sec: range.end,
                volume: item.volume ?? 1,
                fade_in_sec: 0,
                fade_out_sec: item.fade_out_sec ?? 0,
              },
            ],
      ),
    );
    return true;
  }

  function bladeOnAudioSegment(segmentId: string, clientX: number) {
    focusEditor();
    setSelectedAudioId(segmentId);
    const segment = audioSegmentsRef.current.find(
      (item) => item.id === segmentId,
    );
    if (!segment) return;
    setPlaying(false);
    splitAudioAtOutputTime(outputTimeFromClientX(clientX), segment);
  }

  const rulerTicks = useMemo(() => {
    const tickEvery = timelineDuration <= 60 ? 1 : timelineDuration <= 300 ? 5 : 10;
    const labelEvery =
      timelineDuration <= 10
        ? 1
        : timelineDuration <= 24
          ? 2
          : timelineDuration <= 60
            ? 5
            : 10;
    return Array.from(
      { length: Math.floor(timelineDuration / tickEvery) + 1 },
      (_, index) => {
        const second = index * tickEvery;
        return { second, label: second % labelEvery === 0 };
      },
    );
  }, [timelineDuration]);

  function outputTimeFromClientX(clientX: number) {
    const track = trackRef.current;
    if (!track) return 0;
    const rect = track.getBoundingClientRect();
    return clamp(pixelsToOutputTime(clientX - rect.left), 0, timelineDuration);
  }

  function handleAssetDragOver(event: DragEvent<HTMLElement>) {
    if (!event.dataTransfer.types.includes("application/x-boombubble-clip")) {
      return;
    }
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
    setDragOverTime(outputTimeFromClientX(event.clientX));
  }

  function handleAssetDragLeave(event: DragEvent<HTMLElement>) {
    if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
    setDragOverTime(null);
  }

  function handleAssetDrop(event: DragEvent<HTMLElement>) {
    const sourceId = event.dataTransfer.getData("application/x-boombubble-clip");
    if (!sourceId) return;
    event.preventDefault();
    const source = clipsRef.current.find((clip) => clip.id === sourceId);
    if (!source) return;

    const dropTime = outputTimeFromClientX(event.clientX);
    const rows = trackSegmentsRef.current;
    const targetIndex = rows.findIndex((row) => dropTime < row.outputEnd);
    const insertionIndex =
      targetIndex < 0
        ? segmentsRef.current.length
        : dropTime <
            rows[targetIndex].outputStart +
              (rows[targetIndex].outputEnd - rows[targetIndex].outputStart) / 2
          ? targetIndex
          : targetIndex + 1;
    const newSegment: TimelineSegment = {
      id: `${sourceId}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      source_id: sourceId,
    };
    const next = [...segmentsRef.current];
    next.splice(Math.max(0, insertionIndex), 0, newSegment);
    const insertedStart = rows
      .slice(0, insertionIndex)
      .reduce((sum, row) => sum + row.outputEnd - row.outputStart, 0);
    setPlaying(false);
    applySegments(next, { selectId: newSegment.id });
    setPlayhead(insertedStart);
    setDragOverTime(null);
  }

  function configFrom(nextSegments: TimelineSegment[]): FreeNodeOperationConfig {
    return {
      ...operationConfig,
      video_muted: videoMuted,
      ...serializeTimelineConfig(nextSegments, operationConfig),
      ...serializeTimelineAudioConfig(audioSegments, operationConfig),
      ...serializeTimelineOverlayConfig(overlaySegments, operationConfig),
    };
  }

  function config(): FreeNodeOperationConfig {
    return configFrom(segments);
  }

  /** One undo step per committed change (trim gesture, split, move, …). */
  function commitConfig(next?: FreeNodeOperationConfig) {
    const target = next || config();
    const nextSegments: TimelineSegment[] = (target.timeline_segments || []).map(
      (segment) => ({
        id: String(segment.id),
        source_id: String(segment.source_id),
        trim_start_sec:
          segment.trim_start_sec === undefined
            ? undefined
            : Number(segment.trim_start_sec),
        trim_end_sec:
          segment.trim_end_sec === undefined
            ? undefined
            : Number(segment.trim_end_sec),
      }),
    );
    const key = JSON.stringify(nextSegments);
    if (key !== committedKeyRef.current) {
      historyRef.current = {
        past: [...historyRef.current.past, committedSegmentsRef.current].slice(
          -50,
        ),
        future: [],
      };
      committedSegmentsRef.current = nextSegments;
      committedKeyRef.current = key;
      setHistoryInfo({ undo: true, redo: false });
    }
    onApply(target);
    setDirty(false);
  }

  function restoreSegments(next: TimelineSegment[]) {
    setPlaying(false);
    setSegments(next);
    setSelectedId((current) =>
      current && next.some((segment) => segment.id === current)
        ? current
        : next[0]?.id || null,
    );
    onApply(configFrom(next));
    setDirty(false);
  }

  function undoTimeline() {
    const { past, future } = historyRef.current;
    const previous = past[past.length - 1];
    if (!previous) return;
    historyRef.current = {
      past: past.slice(0, -1),
      future: [committedSegmentsRef.current, ...future].slice(0, 50),
    };
    const restored = previous.map((segment) => ({ ...segment }));
    committedSegmentsRef.current = restored;
    committedKeyRef.current = JSON.stringify(restored);
    setHistoryInfo({
      undo: historyRef.current.past.length > 0,
      redo: true,
    });
    restoreSegments(restored);
  }

  function redoTimeline() {
    const { past, future } = historyRef.current;
    const next = future[0];
    if (!next) return;
    historyRef.current = {
      past: [...past, committedSegmentsRef.current].slice(-50),
      future: future.slice(1),
    };
    const restored = next.map((segment) => ({ ...segment }));
    committedSegmentsRef.current = restored;
    committedKeyRef.current = JSON.stringify(restored);
    setHistoryInfo({
      undo: true,
      redo: historyRef.current.future.length > 0,
    });
    restoreSegments(restored);
  }

  function duplicateSelected() {
    const current = segmentsRef.current;
    if (!current.length) return;
    const selected = selectedIdRef.current;
    const id =
      selected && current.some((segment) => segment.id === selected)
        ? selected
        : current[0]?.id;
    if (!id) return;
    const result = duplicateTimelineSegment(current, id);
    if (!result) return;
    setPlaying(false);
    applySegments(result.next, { selectId: result.newId });
  }

  function applySegments(
    next: TimelineSegment[],
    options?: {
      selectId?: string | null;
      commit?: boolean;
      /** Sources fully removed by this edit — kept out on rehydrate. */
      excludeSources?: string[];
    },
  ) {
    setSegments(next);
    if (options?.selectId !== undefined) setSelectedId(options.selectId);
    setDirty(true);
    if (options?.commit !== false) {
      queueMicrotask(() => {
        const base = configFrom(next);
        const removed = options?.excludeSources || [];
        commitConfig(
          removed.length
            ? {
                ...base,
                excluded_clip_ids: [
                  ...new Set([
                    ...(operationConfig?.excluded_clip_ids || []),
                    ...removed,
                  ]),
                ],
              }
            : base,
        );
      });
    }
  }

  function moveSelected(delta: number) {
    if (!selectedSegment) return;
    const ids = segments.map((segment) => segment.id);
    const index = ids.indexOf(selectedSegment.segment.id);
    const target = index + delta;
    if (index < 0 || target < 0 || target >= ids.length) return;
    const nextIds = [...ids];
    [nextIds[index], nextIds[target]] = [nextIds[target], nextIds[index]];
    const byId = new Map(segments.map((segment) => [segment.id, segment]));
    applySegments(
      nextIds
        .map((id) => byId.get(id))
        .filter((item): item is TimelineSegment => Boolean(item)),
    );
  }

  function deleteSelected() {
    const current = segmentsRef.current;
    if (current.length <= 1) return;
    const selected = selectedIdRef.current;
    const id =
      selected && current.some((segment) => segment.id === selected)
        ? selected
        : null;
    if (!id) return;
    const index = current.findIndex((segment) => segment.id === id);
    const next = current.filter((segment) => segment.id !== id);
    const nextSelected =
      next[Math.min(Math.max(0, index), next.length - 1)]?.id || null;
    // Sources with no remaining segments are excluded so rehydration does
    // not silently append them back at the end of the track.
    const remaining = new Set(next.map((segment) => segment.source_id));
    const excludeSources = [
      ...new Set(
        current
          .map((segment) => segment.source_id)
          .filter((sourceId) => !remaining.has(sourceId)),
      ),
    ];
    setPlaying(false);
    applySegments(next, { selectId: nextSelected, excludeSources });
  }

  // Global Delete/Backspace while this timeline card is the active editor.
  // Capture phase so it wins over the canvas free-node delete shortcut.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Delete" && event.key !== "Backspace") return;
      const target = event.target as HTMLElement | null;
      if (
        target?.matches("input, textarea, select") ||
        target?.isContentEditable
      ) {
        return;
      }
      const root = rootRef.current;
      if (!root) return;
      const active = document.activeElement as HTMLElement | null;
      const card = root.closest("[data-free-node]");
      const inThisEditor =
        active === root ||
        root.contains(active) ||
        target?.closest?.("[data-timeline-editor]") === root ||
        Boolean(card && (card.contains(active) || card.contains(target)));
      if (!inThisEditor) return;
      // Selected overlay / audio blocks delete on their own lane first.
      const overlayId = selectedOverlayIdRef.current;
      if (overlayId) {
        const overlays = overlaySegmentsRef.current;
        if (overlays.some((segment) => segment.id === overlayId)) {
          event.preventDefault();
          event.stopPropagation();
          deleteOverlayRef.current();
          return;
        }
      }
      const audioId = selectedAudioIdRef.current;
      if (audioId) {
        const audio = audioSegmentsRef.current;
        if (audio.some((segment) => segment.id === audioId)) {
          event.preventDefault();
          event.stopPropagation();
          deleteAudioRef.current();
          return;
        }
      }
      // Video segments route through deleteSelected so exclusion + undo
      // behave identically to the toolbar action.
      if (segmentsRef.current.length > 1 && selectedIdRef.current) {
        event.preventDefault();
        event.stopPropagation();
        deleteVideoRef.current();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  function seekFromClientX(clientX: number) {
    const track = trackRef.current;
    if (!track) return 0;
    // getBoundingClientRect already shifts with horizontal scroll of the parent.
    const rect = track.getBoundingClientRect();
    const next = pixelsToOutputTime(clientX - rect.left);
    setPlayhead(next);
    setPlaying(false);
    const row = segmentAtOutputTime(next);
    if (row) setSelectedId(row.segment.id);
    return next;
  }

  function selectSegmentAtClientX(segmentId: string, clientX: number) {
    focusEditor();
    setSelectedId(segmentId);
    setSelectedAudioId(null);
    setPlaying(false);
    seekFromClientX(clientX);
  }

  function changeZoom(nextZoom: number, anchorOutputTime = playhead) {
    const clamped = clampTimelineZoom(nextZoom);
    setTimelineScaleLocked(false);
    lockedPixelsPerSecondRef.current = 0;
    setZoom(clamped);
    // Keep playhead roughly in view after zoom.
    queueMicrotask(() => {
      const scroller = scrollRef.current;
      if (!scroller) return;
      const pps = timelineZoomedPixelsPerSecond(outputDuration, clamped);
      const target =
        TIMELINE_LANE_OFFSET_PX +
        timelineTimeToPixels(anchorOutputTime, pps) -
        scroller.clientWidth / 2;
      scroller.scrollLeft = Math.max(0, target);
    });
  }

  function beginTimelineTrim() {
    if (timelineScaleLocked) return;
    // Keep the current visual scale while the trim changes outputDuration.
    // Otherwise the auto-fit scale recomputes on every pointer move and makes
    // the whole timeline appear to zoom instead of only changing the clip.
    lockedPixelsPerSecondRef.current = timelinePixelsPerSecond;
    setTimelineScaleLocked(true);
  }

  function endTimelineTrim() {
    // Keep the captured scale after the gesture too. Releasing the handle
    // must not immediately snap the whole timeline back to a new auto-fit
    // scale based on the trimmed duration.
  }

  function togglePlay(scope: PlayScope = playScope) {
    if (outputDuration <= 0) return;
    if (playing) {
      setPlaying(false);
      return;
    }
    if (scope !== playScope) setPlayScope(scope);
    playScopeRef.current = scope;
    if (scope === "segment" && selectedSegment) {
      if (
        playhead < selectedSegment.outputStart ||
        playhead >= selectedSegment.outputEnd - 0.05
      ) {
        setPlayhead(selectedSegment.outputStart);
      }
    } else if (playhead >= outputDuration - 0.05) {
      setPlayhead(0);
    }
    setPlaying(true);
  }

  function canSplitAt(outputTime: number, row = segmentAtOutputTime(outputTime)) {
    if (!row) return false;
    const cut = sourceTimeAtPlayhead(outputTime, row);
    return (
      cut - row.edit.start >= MIN_CLIP_SECONDS &&
      row.edit.end - cut >= MIN_CLIP_SECONDS
    );
  }

  function splitAtOutputTime(outputTime: number) {
    const row = segmentAtOutputTime(outputTime);
    if (!row) return false;
    const cut = sourceTimeAtPlayhead(outputTime, row);
    const next = splitTimelineSegment(
      segmentsRef.current,
      row.segment.id,
      cut,
      row.duration,
    );
    if (!next) return false;
    // Select the right half after the cut (common NLE behavior).
    const right = next[next.findIndex((s) => s.id === row.segment.id) + 1];
    setPlaying(false);
    applySegments(next, { selectId: right?.id || row.segment.id });
    setTool("select");
    return true;
  }

  function splitAtPlayhead() {
    // S cuts the selected clip type: audio/overlay blocks split in place.
    if (selectedOverlayId) {
      const segment = overlaySegmentsRef.current.find(
        (item) => item.id === selectedOverlayId,
      );
      if (segment && splitOverlayAtOutputTime(playhead, segment)) {
        setTool("select");
        return true;
      }
    }
    if (selectedAudioId) {
      const segment = audioSegmentsRef.current.find(
        (item) => item.id === selectedAudioId,
      );
      if (segment && splitAudioAtOutputTime(playhead, segment)) {
        setTool("select");
        return true;
      }
    }
    return splitAtOutputTime(playhead);
  }

  function bladeOnSegment(row: TrackSegment, clientX: number) {
    focusEditor();
    setSelectedId(row.segment.id);
    setSelectedAudioId(null);
    const track = trackRef.current;
    if (!track) return;
    const rect = track.getBoundingClientRect();
    const outputTime = pixelsToOutputTime(clientX - rect.left);
    // Clamp cut inside this segment's output range.
    const clamped = clamp(outputTime, row.outputStart, row.outputEnd);
    setPlayhead(clamped);
    splitAtOutputTime(clamped);
  }

  function runExport() {
    onApplyAndRun(config());
    setDirty(false);
    setPlaying(false);
  }

  async function handleExportDownload() {
    const url = exportState?.outputUrl;
    if (!url || downloadingExport) return;
    setDownloadingExport(true);
    try {
      await downloadMediaFile(url, mediaDownloadFilename("video", { url }));
      setDownloadError(null);
    } catch {
      setDownloadError("下载失败，请重试");
    } finally {
      setDownloadingExport(false);
    }
  }

  const previewRow = visualRowAt(playhead) || selectedSegment;
  const previewUrl = previewRow?.source.url || null;
  const selectedAudio =
    audioSegments.find((segment) => segment.id === selectedAudioId) || null;
  const audioRange = selectedAudio
    ? audioClipRange(selectedAudio)
    : { duration: 1, start: 0, end: 1 };
  const overlayRowsByTrack = new Map<number, TrackSegment[]>();
  for (const row of overlayVisualRows) {
    const track =
      overlaySegments.find((segment) => segment.id === row.segment.id)?.track ??
      2;
    overlayRowsByTrack.set(track, [...(overlayRowsByTrack.get(track) || []), row]);
  }
  const overlayTracksDesc = [...overlayRowsByTrack.keys()].sort(
    (a, b) => b - a,
  );
  const splitReady = canSplitAt(playhead);
  const exportBusy =
    exportState?.status === "pending" || exportState?.status === "running";
  const exportSuccess = exportState?.status === "success";
  const exportError =
    exportState?.status === "failed"
      ? exportState.error || "请稍后重试"
      : null;
  const exportProgress = exportState?.progress ?? null;

  if (!trackSegments.length) {
    return (
      <div
        ref={trackRef}
        role="region"
        data-timeline-editor
        aria-label="画布视频剪辑台"
        className={cn(
          "relative flex min-h-28 min-w-full flex-col items-center justify-center gap-2 rounded-xl bg-card px-4 text-[11px] text-muted-foreground ring-1 ring-border transition-colors",
          dragOverTime !== null && "bg-primary/10 ring-2 ring-primary/60",
        )}
        onDragOver={handleAssetDragOver}
        onDragLeave={handleAssetDragLeave}
        onDrop={handleAssetDrop}
      >
        {dragOverTime !== null && (
          <div
            className="pointer-events-none absolute inset-y-3 left-1/2 w-0.5 -translate-x-1/2 rounded-full bg-primary shadow-[0_0_12px_hsl(var(--primary)/0.7)]"
            aria-hidden
          />
        )}
        <Film className="size-5 text-primary/70" aria-hidden />
        <p className="text-center leading-relaxed">
          {clips.length
            ? "全部片段已移除，可恢复后继续剪辑。"
            : "连接一个或多个视频节点后，可直接在这里裁剪。"}
        </p>
        {clips.length > 0 && (
          <button
            type="button"
            onClick={() => {
              const next = hydrateTimelineSegments(clips, {
                clip_order: clips.map((clip) => clip.id),
                clip_edits: {},
                excluded_clip_ids: [],
              });
              applySegments(next, { selectId: next[0]?.id || null });
              setPlayhead(0);
            }}
            className="rounded-md px-2.5 py-1 text-primary hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            恢复全部
          </button>
        )}
      </div>
    );
  }

  return (
    <section
      ref={rootRef}
      data-timeline-editor
      aria-label="画布视频剪辑台"
      tabIndex={0}
      onPointerDown={() => focusEditor()}
      onKeyDown={(event) => {
        const target = event.target as HTMLElement;
        if (target.matches("input, textarea")) return;

        if (event.key === " " && !target.matches("button")) {
          event.preventDefault();
          event.stopPropagation();
          togglePlay(playScope);
          return;
        }
        if (
          (event.metaKey || event.ctrlKey) &&
          (event.key === "z" ||
            event.key === "Z" ||
            event.key === "y" ||
            event.key === "Y")
        ) {
          event.preventDefault();
          event.stopPropagation();
          if (event.shiftKey || event.key.toLowerCase() === "y") {
            redoTimeline();
          } else {
            undoTimeline();
          }
          return;
        }
        if (event.key === "v" || event.key === "V") {
          event.preventDefault();
          event.stopPropagation();
          setTool("select");
          return;
        }
        if (event.key === "c" || event.key === "C" || event.key === "b" || event.key === "B") {
          // C / B: blade mode (Premiere C, CapCut-style cut)
          event.preventDefault();
          event.stopPropagation();
          setTool("blade");
          return;
        }
        if (event.key === "s" || event.key === "S") {
          // S: split at playhead
          event.preventDefault();
          event.stopPropagation();
          splitAtPlayhead();
          return;
        }
        if (event.key === "=" || event.key === "+") {
          event.preventDefault();
          event.stopPropagation();
          changeZoom(zoom + TIMELINE_ZOOM_STEP);
          return;
        }
        if (event.key === "-" || event.key === "_") {
          event.preventDefault();
          event.stopPropagation();
          changeZoom(zoom - TIMELINE_ZOOM_STEP);
          return;
        }
        if (event.key === "0") {
          event.preventDefault();
          event.stopPropagation();
          changeZoom(1);
          return;
        }
        if (event.key === "Delete" || event.key === "Backspace") {
          event.preventDefault();
          event.stopPropagation();
          if (selectedOverlayId) deleteSelectedOverlay();
          else if (selectedAudioId) deleteSelectedAudio();
          else deleteSelected();
        }
      }}
      className={cn(
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40",
        workspace && "flex min-h-0 flex-1 flex-col",
        openCut && "contents",
      )}
    >
      <audio
        ref={audioPreviewRef}
        src={audioClips[0]?.url || undefined}
        preload="auto"
        aria-hidden
        className="hidden"
      />
      {openCut && selectedAudio ? (
        <AudioSegmentProperties
          segment={selectedAudio}
          source={audioClips.find((clip) => clip.id === selectedAudio.source_id)}
          range={audioRange}
          onPatch={(patch) =>
            commitAudioSegments(updateAudioSegment(selectedAudio.id, patch))
          }
        />
      ) : openCut && selectedSegment ? (
        <SegmentProperties
          row={selectedSegment}
          index={Math.max(0, selectedIndex)}
          total={trackSegments.length}
          canDelete={segments.length > 1}
          canMovePrev={selectedIndex > 0}
          canMoveNext={selectedIndex >= 0 && selectedIndex < trackSegments.length - 1}
          onEditTrim={(edit) => {
            setSegments((current) =>
              current.map((segment) =>
                segment.id === selectedSegment.segment.id
                  ? {
                      ...segment,
                      trim_start_sec: edit.trim_start_sec,
                      trim_end_sec: edit.trim_end_sec,
                    }
                  : segment,
              ),
            );
            setDirty(true);
          }}
          onCommit={() => {
            setSegments((current) => {
              queueMicrotask(() => commitConfig(configFrom(current)));
              return current;
            });
          }}
          onDuplicate={() => {
            focusEditor();
            duplicateSelected();
          }}
          onDelete={() => {
            focusEditor();
            deleteSelected();
          }}
          onMove={(delta) => {
            focusEditor();
            moveSelected(delta);
          }}
        />
      ) : openCut ? (
        <EmptySegmentProperties />
      ) : null}

      {/* Preview player — fixed 16:9 frame via shared MediaPlayer */}
      <div
        className={cn(
          "relative mb-3 w-full overflow-hidden rounded-xl ring-1 ring-border",
          workspace && "min-h-0 flex-1",
          openCut && "[grid-area:preview] mb-0 h-full min-h-0 rounded-none ring-0",
        )}
      >
        <MediaPlayer
          ref={previewRef}
          // The cache resolver can replace the original URL with a blob URL
          // for the same clip. Remount so a previous media error/load state
          // cannot leak into the newly resolved source.
          key={previewUrl || previewRow?.source.id || "preview"}
          src={previewUrl}
          aspectRatio="16/9"
          fit="contain"
          muted={previewMuted}
          preload="auto"
          className={cn(
            "rounded-xl",
            workspace && "h-full",
            openCut && "h-full rounded-none",
            !previewUrl && "bg-muted",
          )}
          empty={
            <>
              <Film className="size-6 text-primary/70 opacity-80" aria-hidden />
              <span className="text-[11px]">连接一个或多个视频节点后，可直接在这里裁剪。</span>
            </>
          }
          onLoadedMetadata={(event) => {
            const video = event.currentTarget;
            video.muted = previewMuted;
            const row = visualRowAt(playhead) || selectedSegment;
            if (row) video.currentTime = sourceTimeAtPlayhead(playhead, row);
            if (playing) void video.play().catch(() => setPlaying(false));
          }}
          onError={() => fallbackFromCachedUrl(previewUrl)}
        />
        {previewUrl ? (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-32 bg-gradient-to-t from-black/90 via-black/55 to-transparent" />
        ) : null}
        {previewUrl ? (
        <div className="absolute inset-x-0 bottom-0 px-3 pb-3 pt-12">
          <input
            type="range"
            min={0}
            max={Math.max(0.1, outputDuration)}
            step={0.01}
            value={Math.min(outputDuration, playhead)}
            aria-label="预览进度"
            onChange={(event) => {
              setPlaying(false);
              setPlayhead(clamp(Number(event.target.value), 0, outputDuration));
            }}
            className="mb-2 h-1.5 w-full cursor-pointer appearance-none rounded-full bg-white/35 accent-primary"
          />
          <div className="flex items-center justify-between gap-3">
            <span className="min-w-24 text-[11px] tabular-nums text-white/90">
              {timeLabel(playhead, true)} / {timeLabel(outputDuration, true)}
            </span>
            <button
              type="button"
              aria-label={playing ? "暂停预览" : "播放预览"}
              disabled={!previewUrl}
              onClick={() => togglePlay("timeline")}
              className="pointer-events-auto flex size-9 items-center justify-center rounded-full border border-white/20 bg-white text-black shadow-lg transition hover:scale-105 hover:bg-white/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70 disabled:opacity-40"
            >
              {playing ? <Pause className="size-4 fill-current" /> : <Play className="ml-0.5 size-4 fill-current" />}
            </button>
            <div className="flex min-w-24 items-center justify-end gap-1">
              <button
                type="button"
                aria-label={muted ? "打开预览声音" : "静音预览"}
                title={muted ? "打开音频" : "静音"}
                onClick={() => {
                  setMuted((value) => {
                    const next = !value;
                    const video = previewRef.current?.video;
                    if (video) video.muted = next || videoMuted;
                    return next;
                  });
                }}
                className="pointer-events-auto flex size-8 items-center justify-center rounded-md text-white/80 transition hover:bg-white/15 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60"
              >
                {muted ? <VolumeX className="size-3.5" /> : <Volume2 className="size-3.5" />}
              </button>
              <button
                type="button"
                aria-label="全屏预览"
                title="全屏预览"
                onClick={() => void previewRef.current?.video?.requestFullscreen?.()}
                className="pointer-events-auto flex size-8 items-center justify-center rounded-md text-white/80 transition hover:bg-white/15 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60"
              >
                <Maximize2 className="size-3.5" />
              </button>
            </div>
          </div>
          <div className="mt-2 flex justify-center gap-1.5">
          <button
            type="button"
            aria-label={playing && playScope === "segment" ? "暂停本段" : "播放本段"}
            disabled={!previewUrl}
            onClick={() => togglePlay("segment")}
            className={cn(
              "pointer-events-auto flex items-center gap-1.5 rounded-full border px-2.5 py-1.5 text-[11px] tabular-nums text-white/95 shadow-lg backdrop-blur-md transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/50 disabled:opacity-40",
              playing && playScope === "segment"
                ? "border-primary/50 bg-primary/80"
                : "border-white/15 bg-black/55 hover:bg-black/70",
            )}
          >
            {playing && playScope === "segment" ? (
              <Pause className="size-3.5 fill-current" aria-hidden />
            ) : (
              <Play className="size-3.5 translate-x-px fill-current" aria-hidden />
            )}
            <span>本段</span>
          </button>
          <button
            type="button"
            aria-label={playing && playScope === "timeline" ? "暂停全片" : "播放全片"}
            disabled={!previewUrl}
            onClick={() => togglePlay("timeline")}
            className={cn(
              "pointer-events-auto flex items-center gap-1.5 rounded-full border px-2.5 py-1.5 text-[11px] tabular-nums text-white/95 shadow-lg backdrop-blur-md transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/50 disabled:opacity-40",
              playing && playScope === "timeline"
                ? "border-primary/50 bg-primary/80"
                : "border-white/15 bg-black/55 hover:bg-black/70",
            )}
          >
            {playing && playScope === "timeline" ? (
              <Pause className="size-3.5 fill-current" aria-hidden />
            ) : (
              <Play className="size-3.5 translate-x-px fill-current" aria-hidden />
            )}
            <span>全片</span>
          </button>
          </div>
        </div>
        ) : null}
      </div>

      {/* Tools + filmstrip track */}
      <div
        className={cn(
          "flex items-center gap-2",
          workspace && "shrink-0",
          openCut && "[grid-area:timeline] min-h-0 flex-col items-stretch gap-0 border-t border-border bg-card/80",
        )}
      >
        {openCut && (
          <div className="flex shrink-0 items-center justify-between gap-3 border-b border-border/80 bg-background/70 px-4 py-2">
            <div className="flex items-center gap-1">
              <button
                type="button"
                aria-label="选择工具"
                aria-pressed={tool === "select"}
                title="选择 (V)"
                onClick={() => setTool("select")}
                className={cn(
                  "flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
                  tool === "select"
                    ? "bg-accent text-foreground ring-1 ring-border"
                    : "text-foreground/75 hover:bg-accent/70 hover:text-foreground",
                )}
              >
                <MousePointer2 className="size-3.5" aria-hidden />
                选择
              </button>
              <button
                type="button"
                aria-label="切片工具"
                aria-pressed={tool === "blade"}
                title="切片 (C)"
                onClick={() => setTool((current) => (current === "blade" ? "select" : "blade"))}
                className={cn(
                  "flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
                  tool === "blade"
                    ? "bg-accent text-foreground ring-1 ring-border"
                    : "text-foreground/75 hover:bg-accent/70 hover:text-foreground",
                )}
              >
                <Scissors className="size-3.5" aria-hidden />
                切片
              </button>
              <button
                type="button"
                aria-label="在播放头切片"
                title="在播放头处切片 (S)"
                disabled={!splitReady}
                onClick={() => splitAtPlayhead()}
                className="flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs text-foreground/75 transition hover:bg-accent/70 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-30"
              >
                <Scissors className="size-3.5" aria-hidden />
                播放头切片
              </button>
              <span className="mx-1 h-5 w-px bg-border" />
              <button
                type="button"
                aria-label="撤销"
                title="撤销 (Cmd/Ctrl+Z)"
                disabled={!historyInfo.undo}
                onClick={() => undoTimeline()}
                className="flex h-8 size-8 items-center justify-center rounded-md text-foreground/75 transition hover:bg-accent/70 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-30"
              >
                <Undo2 className="size-3.5" aria-hidden />
              </button>
              <button
                type="button"
                aria-label="重做"
                title="重做 (Cmd/Ctrl+Shift+Z)"
                disabled={!historyInfo.redo}
                onClick={() => redoTimeline()}
                className="flex h-8 size-8 items-center justify-center rounded-md text-foreground/75 transition hover:bg-accent/70 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-30"
              >
                <Redo2 className="size-3.5" aria-hidden />
              </button>
              <span className="mx-1 h-5 w-px bg-border" />
              <button
                type="button"
                aria-label="复制片段"
                title="复制选中片段（插入到其后）"
                onClick={() => {
                  focusEditor();
                  duplicateSelected();
                }}
                className="flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs text-foreground/75 transition hover:bg-accent/70 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                <Copy className="size-3.5" aria-hidden />
                复制
              </button>
              <span className="mx-1 h-5 w-px bg-border" />
              <button
                type="button"
                aria-label="保存剪辑"
                title={dirty ? "保存剪辑" : "已自动同步"}
                onClick={() => commitConfig()}
                className="flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs text-foreground/75 transition hover:bg-accent/70 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                <Save className="size-3.5" aria-hidden />
                保存
              </button>
            </div>
            <div className="flex items-center gap-2">
              <div className="hidden items-center gap-2 rounded-md bg-muted/50 px-3 py-1.5 text-xs text-muted-foreground sm:flex">
                <Film className="size-3.5" aria-hidden />
                <span>Main scene</span>
                <span className="text-border">·</span>
                <span>{trackSegments.length} 段 · {timeLabel(outputDuration, true)}</span>
              </div>
              {exportError ? (
                <span
                  className="flex max-w-52 items-center gap-1 truncate rounded-md bg-destructive/10 px-2 py-1.5 text-[11px] text-destructive"
                  title={exportError}
                >
                  <TriangleAlert className="size-3.5 shrink-0" aria-hidden />
                  <span className="truncate">导出失败：{exportError}</span>
                </span>
              ) : null}
              {exportBusy ? (
                <span
                  className="flex items-center gap-1.5 rounded-md bg-muted px-2.5 py-1.5 text-[11px] tabular-nums text-muted-foreground"
                  role="status"
                >
                  <Loader2 className="size-3.5 animate-spin" aria-hidden />
                  {exportState?.stage || "正在合成"}
                  {exportProgress != null
                    ? ` ${Math.round(exportProgress)}%`
                    : "…"}
                </span>
              ) : null}
              {downloadError ? (
                <span className="rounded-md bg-destructive/10 px-2 py-1.5 text-[11px] text-destructive">
                  {downloadError}
                </span>
              ) : null}
              {exportState?.status === "success" && exportState.outputUrl ? (
                <button
                  type="button"
                  aria-label="下载成片"
                  title="下载合成后的 MP4 视频"
                  disabled={downloadingExport}
                  onClick={() => void handleExportDownload()}
                  className="flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground shadow-sm transition hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-60"
                >
                  {downloadingExport ? (
                    <Loader2 className="size-3.5 animate-spin" aria-hidden />
                  ) : (
                    <Download className="size-3.5" aria-hidden />
                  )}
                  {downloadingExport ? "下载中…" : "下载成片"}
                </button>
              ) : null}
              {!hideExportAction && <button
                type="button"
                aria-label="导出视频"
                title={
                  exportBusy
                    ? "正在服务端合成，请稍候"
                    : exportSuccess
                      ? "重新合成并导出当前剪辑"
                      : "保存剪辑并在服务端合成，完成后可下载成片"
                }
                disabled={exportBusy || !trackSegments.length}
                onClick={runExport}
                className="flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground shadow-sm transition hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-60"
              >
                {exportBusy ? (
                  <Loader2 className="size-3.5 animate-spin" aria-hidden />
                ) : exportSuccess ? (
                  <RotateCcw className="size-3.5" aria-hidden />
                ) : (
                  <Download className="size-3.5" aria-hidden />
                )}
                {exportBusy ? "导出中…" : exportSuccess ? "重新导出" : "导出视频"}
              </button>}
            </div>
          </div>
        )}

        <div className={cn("flex shrink-0 flex-col gap-1.5", openCut && "hidden")}>
          <button
            type="button"
            aria-label="选择工具"
            aria-pressed={tool === "select"}
            title="选择 (V) · 拖两端裁剪 · 拖片段排序"
            onClick={() => setTool("select")}
            className={cn(
              "flex size-9 items-center justify-center rounded-xl ring-1 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
              tool === "select"
                ? "bg-primary/20 text-primary ring-primary/40"
                : "bg-muted text-muted-foreground ring-border hover:bg-accent hover:text-foreground",
            )}
          >
            <MousePointer2 className="size-3.5" aria-hidden />
          </button>
          <button
            type="button"
            aria-label="切片工具"
            aria-pressed={tool === "blade"}
            title="切片 (C) · 点击片段或播放头处切断"
            onClick={() => setTool((current) => (current === "blade" ? "select" : "blade"))}
            className={cn(
              "flex size-9 items-center justify-center rounded-xl ring-1 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
              tool === "blade"
                ? "bg-primary/20 text-primary ring-primary/40"
                : "bg-muted text-muted-foreground ring-border hover:bg-accent hover:text-foreground",
            )}
          >
            <Scissors className="size-3.5" aria-hidden />
          </button>
          <button
            type="button"
            aria-label="在播放头切片"
            title={
              splitReady
                ? "在播放头处切片 (S)"
                : "将播放头移到片段中间再切片（两端至少 0.2 秒）"
            }
            disabled={!splitReady}
            onClick={() => splitAtPlayhead()}
            className="flex size-9 items-center justify-center rounded-xl bg-muted text-muted-foreground ring-1 ring-border transition hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-30"
          >
            <span className="relative flex size-3.5 items-center justify-center">
              <Scissors className="size-3.5" aria-hidden />
              <span className="absolute -bottom-0.5 left-1/2 h-2 w-px -translate-x-1/2 bg-current" />
            </span>
          </button>
          <button
            type="button"
            aria-label="保存剪辑"
            title={dirty ? "保存剪辑" : "已自动同步"}
            onClick={() => commitConfig()}
            className="flex size-9 items-center justify-center rounded-xl bg-muted text-muted-foreground ring-1 ring-border transition hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <Download className="size-3.5" aria-hidden />
          </button>
        </div>

        <div className={cn(
          "min-w-0 flex-1 overflow-hidden rounded-xl bg-card px-3 pb-3 pt-2.5 shadow-[var(--shadow-elevated)] ring-1 ring-border",
          openCut && "flex min-h-0 flex-col rounded-none bg-transparent p-0 shadow-none ring-0",
        )}>
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <span className="text-[10px] text-muted-foreground">
              {trackSegments.length} 段 · 成片 {timeLabel(outputDuration, true)}
            </span>
            <div
              role="group"
              aria-label="时间轴缩放"
              className="flex items-center gap-0.5"
            >
              <button
                type="button"
                aria-label={overlayLaneRequested || overlaySegments.length > 0 ? "叠加轨道已显示" : "添加叠加轨道（画中画）"}
                aria-pressed={overlayLaneRequested || overlaySegments.length > 0}
                title={
                  overlaySegments.length > 0
                    ? "已有叠加轨道"
                    : overlayLaneRequested
                      ? "已显示叠加轨放置区，拖入素材即可创建"
                      : "添加叠加轨道（画中画）：拖入素材叠放在主轨之上"
                }
                onClick={() => setOverlayLaneRequested(true)}
                disabled={overlaySegments.length > 0}
                className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:pointer-events-none disabled:opacity-60"
              >
                <Layers className="size-3.5" aria-hidden />
              </button>
              <button
                type="button"
                aria-label="缩小时间轴"
                title="缩小 (−)"
                disabled={zoom <= TIMELINE_ZOOM_MIN}
                onClick={() => changeZoom(zoom - TIMELINE_ZOOM_STEP)}
                className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-30"
              >
                <ZoomOut className="size-3.5" aria-hidden />
              </button>
              <button
                type="button"
                aria-label="重置时间轴缩放"
                title="适应宽度 (0)"
                onClick={() => changeZoom(1)}
                className="min-w-12 rounded-md px-1.5 py-1 text-center text-[10px] tabular-nums text-muted-foreground transition hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                {Math.round(zoom * 100)}%
              </button>
              <button
                type="button"
                aria-label="放大时间轴"
                title="放大 (+)"
                disabled={zoom >= TIMELINE_ZOOM_MAX}
                onClick={() => changeZoom(zoom + TIMELINE_ZOOM_STEP)}
                className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-30"
              >
                <ZoomIn className="size-3.5" aria-hidden />
              </button>
            </div>
          </div>
          <div
            ref={scrollRef}
            className={cn(
              "min-h-0 overflow-x-auto overscroll-x-contain [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden",
              openCut && "flex-1",
            )}
          >
            <div
              ref={trackRef}
              className={cn(
                "relative select-none",
                tool === "blade" && "cursor-crosshair",
              )}
              style={{ width: trackWidth }}
              onDragOver={handleAssetDragOver}
              onDragLeave={handleAssetDragLeave}
              onDrop={handleAssetDrop}
              onPointerDown={(event) => {
                if ((event.target as HTMLElement).closest('[role="slider"]')) {
                  return;
                }
                if (
                  (event.target as HTMLElement).closest(
                    "[data-timeline-segment]",
                  )
                ) {
                  return;
                }
                // Click empty ruler/gutter seeks without fighting segment clicks.
                focusEditor();
                seekFromClientX(event.clientX);
              }}
            >
              <div className="relative h-5 text-[10px] tabular-nums text-foreground/70">
                {rulerTicks.map(({ second, label }) => (
                  <span
                    key={second}
                    className={cn(
                      "absolute bottom-0 border-l border-border pl-1",
                      label ? "h-5 text-foreground/75" : "h-2",
                    )}
                    style={{ left: outputTimeToPixels(second) }}
                  >
                    {label ? timeLabel(second) : null}
                  </span>
                ))}
              </div>

              {dragOverTime !== null && (
                <div
                  className="pointer-events-none absolute inset-y-0 z-30 w-0.5 rounded-full bg-primary shadow-[0_0_12px_hsl(var(--primary)/0.7)]"
                  style={{ left: outputTimeToPixels(dragOverTime) }}
                  aria-hidden
                />
              )}

              {/* Video + audio lanes share one coordinate space so clips and
                  audio blocks stay aligned, and the playhead spans both. */}
              <div className="relative mt-1.5">
                {/* Overlay video tracks (V2+), highest first. Hidden until
                    the user adds one or drops media onto the drop lane. */}
                {(overlaySegments.length > 0 || overlayLaneRequested) && (
                  <>
                    {[...overlayTracksDesc].map((track) => (
                      <OverlayTimelineLane
                        key={track}
                        rows={overlayRowsByTrack.get(track) || []}
                        pixelsPerSecond={timelinePixelsPerSecond}
                        timelineDuration={timelineDuration}
                        blade={tool === "blade"}
                        selectedId={selectedOverlayId}
                        onSelect={(id) => {
                          setSelectedOverlayId(id);
                          if (id) setPlaying(false);
                        }}
                        onMove={moveOverlaySegment}
                        onMoveCommit={commitCurrentOverlays}
                        onBlade={bladeOnOverlaySegment}
                        onDragOver={handleAssetDragOver}
                        onDrop={(event) => handleOverlayDrop(event, track)}
                      />
                    ))}
                    {/* Drop lane: drop an asset here to create the next track. */}
                    <div
                      className="relative flex min-h-9 items-center border-t border-dashed border-border/60 bg-muted/10 pb-1 pl-16"
                      onDragOver={handleAssetDragOver}
                      onDrop={(event) => handleOverlayDrop(event, null)}
                    >
                      <div className="absolute inset-y-0 left-0 z-10 flex w-14 items-center justify-center border-r border-border/60 bg-background/80 px-2 text-muted-foreground/70">
                        <span title="新建叠加轨道">
                          <Layers className="size-3.5" aria-hidden />
                        </span>
                      </div>
                      <span className="pointer-events-none absolute left-20 top-1/2 -translate-y-1/2 whitespace-nowrap text-[10px] text-muted-foreground/50">
                        拖入素材创建新的叠加轨（画中画）
                      </span>
                    </div>
                  </>
                )}
                <div className="relative flex min-h-[104px] items-center gap-0.5 border-y border-border/70 bg-muted/20 pb-1 pl-16">
                  <div className="absolute inset-y-0 left-0 z-10 flex w-14 flex-col items-center justify-center gap-3 border-r border-border/70 bg-background/80 py-2 text-muted-foreground">
                    <span title="视频轨道">
                      <Film className="size-3.5" aria-hidden />
                    </span>
                    <button
                      type="button"
                      aria-label={videoMuted ? "打开视频轨道原声" : "静音视频轨道"}
                      title={videoMuted ? "打开视频轨道原声" : "静音视频轨道"}
                      onClick={(event) => {
                        event.stopPropagation();
                        setVideoMuted((value) => {
                          const next = !value;
                          onApply({ ...config(), video_muted: next });
                          return next;
                        });
                      }}
                      className="rounded p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-primary"
                    >
                      {videoMuted ? <VolumeX className="size-3.5" aria-hidden /> : <Volume2 className="size-3.5" aria-hidden />}
                    </button>
                  </div>
                  {trackSegments.map((row, index) => (
                  <TimelineClip
                    key={row.segment.id}
                    segment={row}
                    pixelsPerSecond={timelinePixelsPerSecond}
                    index={index}
                    selected={row.segment.id === selectedSegment?.segment.id}
                    dragging={draggedId === row.segment.id}
                    tool={tool}
                    onSelectAt={(clientX) =>
                      selectSegmentAtClientX(row.segment.id, clientX)
                    }
                    onBlade={(clientX) => bladeOnSegment(row, clientX)}
                    onEdit={(edit) => {
                      setSegments((current) =>
                        current.map((segment) =>
                          segment.id === row.segment.id
                            ? {
                                ...segment,
                                trim_start_sec: edit.trim_start_sec,
                                trim_end_sec: edit.trim_end_sec,
                              }
                            : segment,
                        ),
                      );
                      setDirty(true);
                    }}
                    onTrimStart={beginTimelineTrim}
                    onTrimEnd={endTimelineTrim}
                    onCommit={() => {
                      setSegments((current) => {
                        queueMicrotask(() =>
                          commitConfig(configFrom(current)),
                        );
                        return current;
                      });
                    }}
                    onDragStart={() => setDraggedId(row.segment.id)}
                    onDragEnd={() => setDraggedId(null)}
                    onDrop={(placement) => {
                      if (!draggedId || draggedId === row.segment.id) return;
                      const ids = segments.map((segment) => segment.id);
                      const nextIds = reorderTimelineClips(
                        ids,
                        draggedId,
                        row.segment.id,
                        placement,
                      );
                      const byId = new Map(
                        segments.map((segment) => [segment.id, segment]),
                      );
                      applySegments(
                        nextIds
                          .map((id) => byId.get(id))
                          .filter((item): item is TimelineSegment =>
                            Boolean(item),
                          ),
                      );
                      setDraggedId(null);
                    }}
                    onMediaError={fallbackFromCachedUrl}
                  />
                ))}
                </div>

                <AudioTimelineLane
                  segments={audioSegments}
                  sources={audioClips}
                  durations={durations}
                  pixelsPerSecond={timelinePixelsPerSecond}
                  timelineDuration={timelineDuration}
                  blade={tool === "blade"}
                  selectedId={selectedAudioId}
                  onSelect={(id) => {
                    setSelectedAudioId(id);
                    if (id) setPlaying(false);
                  }}
                  onMove={moveAudioSegment}
                  onMoveCommit={commitCurrentAudio}
                  onBlade={bladeOnAudioSegment}
                  onDelete={(segmentId) => {
                    focusEditor();
                    setSelectedAudioId(segmentId);
                    const current = audioSegmentsRef.current;
                    if (!current.some((segment) => segment.id === segmentId)) return;
                    commitAudioSegments(
                      current.filter((segment) => segment.id !== segmentId),
                    );
                    setSelectedAudioId(null);
                  }}
                />

                {/* Playhead spans the ruler, video lane, and audio lane. */}
                <button
                  type="button"
                  role="slider"
                  aria-label="时间线播放头"
                  aria-valuemin={0}
                  aria-valuemax={outputDuration}
                  aria-valuenow={playhead}
                  aria-valuetext={timeLabel(playhead, true)}
                  className="absolute -bottom-1 top-[-22px] z-40 w-5 -translate-x-1/2 touch-none cursor-ew-resize focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/70"
                  style={{ left: outputTimeToPixels(playhead) }}
                  onPointerDown={(event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    event.currentTarget.setPointerCapture(event.pointerId);
                    setPlaying(false);
                    seekFromClientX(event.clientX);
                    const onMove = (moveEvent: PointerEvent) =>
                      seekFromClientX(moveEvent.clientX);
                    const onUp = () => {
                      window.removeEventListener("pointermove", onMove);
                      window.removeEventListener("pointerup", onUp);
                    };
                    window.addEventListener("pointermove", onMove);
                    window.addEventListener("pointerup", onUp, { once: true });
                  }}
                  onKeyDown={(event) => {
                    if (
                      event.key !== "ArrowLeft" &&
                      event.key !== "ArrowRight"
                    ) {
                      return;
                    }
                    event.preventDefault();
                    setPlaying(false);
                    setPlayhead((current) =>
                      clamp(
                        current + (event.key === "ArrowLeft" ? -0.1 : 0.1),
                        0,
                        outputDuration,
                      ),
                    );
                  }}
                >
                  <span className="pointer-events-none absolute left-1/2 top-0 h-full w-0.5 -translate-x-1/2 bg-primary shadow-[0_0_10px_var(--primary)]" />
                  <span className="pointer-events-none absolute left-1/2 top-0 h-3.5 w-3 -translate-x-1/2 rounded-b-md bg-primary shadow-[0_1px_4px_oklch(0_0_0/0.28)]" />
                </button>
              </div>
            </div>
          </div>
        </div>

        <div className={cn("flex shrink-0 flex-col gap-1.5", openCut && "hidden")}>
          <button
            type="button"
            aria-label="保存剪辑并合成"
            title="保存并合成"
            onClick={() => {
              onApplyAndRun(config());
              setDirty(false);
              setPlaying(false);
            }}
            className="flex size-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-[0_9px_24px_oklch(0_0_0/0.38)] transition hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <Check className="size-3.5" aria-hidden />
          </button>
        </div>
      </div>

      <div className={cn(
        "mt-2 flex flex-wrap items-center gap-1.5 pl-11 pr-2 text-[10px] text-muted-foreground",
        openCut && "hidden",
      )}>
        <span className="rounded-md bg-muted px-2 py-1 text-foreground/75 ring-1 ring-border">
          {tool === "blade"
            ? "点击片段切片 · S 切断 · Delete 删除"
            : "滚轮平移时间轴 · 本段/全片预览 · 可开声音"}
        </span>
        {dirty && (
          <span className="text-primary/80" aria-label="有未保存修改">
            同步中…
          </span>
        )}
        <span className="min-w-0 flex-1 truncate tabular-nums">
          {selectedSegment ? (
            <>
              已选 {selectedSegment.partLabel} · 入点{" "}
              {timeLabel(selectedSegment.edit.start, true)} · 出点{" "}
              {timeLabel(selectedSegment.edit.end, true)}
            </>
          ) : (
            "点击片段以选中"
          )}
        </span>
        <button
          type="button"
          aria-label="切片选中片段"
          title={
            splitReady
              ? "在播放头处切片选中片段 (S)"
              : "先点击选中片段，再把播放头移到中间"
          }
          disabled={!splitReady}
          onClick={() => {
            focusEditor();
            splitAtPlayhead();
          }}
          className="flex h-7 items-center gap-1 rounded-md px-2 text-foreground/85 ring-1 ring-border transition hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-30"
        >
          <Scissors className="size-3" aria-hidden /> 切片
        </button>
        <button
          type="button"
          aria-label="片段前移"
          title="片段前移"
          onClick={() => moveSelected(-1)}
          disabled={selectedIndex <= 0}
          className="flex size-7 items-center justify-center rounded-md hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-25"
        >
          <ChevronLeft className="size-3.5" aria-hidden />
        </button>
        <button
          type="button"
          aria-label="片段后移"
          title="片段后移"
          onClick={() => moveSelected(1)}
          disabled={
            selectedIndex < 0 || selectedIndex === trackSegments.length - 1
          }
          className="flex size-7 items-center justify-center rounded-md hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-25"
        >
          <ChevronRight className="size-3.5" aria-hidden />
        </button>
        <button
          type="button"
          aria-label="撤销"
          title="撤销 (Cmd/Ctrl+Z)"
          onClick={undoTimeline}
          disabled={!historyInfo.undo}
          className="flex size-7 items-center justify-center rounded-md hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-25"
        >
          <Undo2 className="size-3.5" aria-hidden />
        </button>
        <button
          type="button"
          aria-label="重做"
          title="重做 (Cmd/Ctrl+Shift+Z)"
          onClick={redoTimeline}
          disabled={!historyInfo.redo}
          className="flex size-7 items-center justify-center rounded-md hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-25"
        >
          <Redo2 className="size-3.5" aria-hidden />
        </button>
        <button
          type="button"
          aria-label="复制当前片段"
          title="复制选中片段（插入到其后）"
          onClick={() => {
            focusEditor();
            duplicateSelected();
          }}
          className="flex h-7 items-center gap-1 rounded-md px-2 text-foreground/85 ring-1 ring-border transition hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <Copy className="size-3" aria-hidden /> 复制
        </button>
        <button
          type="button"
          aria-label="删除当前片段"
          title="Delete / Backspace 删除当前选中片段"
          onClick={() => {
            focusEditor();
            deleteSelected();
          }}
          disabled={segments.length <= 1 || !selectedSegment}
          className="flex h-7 items-center gap-1 rounded-md px-2 hover:bg-destructive/10 hover:text-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-25"
        >
          <Trash2 className="size-3" aria-hidden /> 删除
          <kbd className="ml-0.5 rounded bg-muted px-1 text-[9px] text-muted-foreground">
            Del
          </kbd>
        </button>
        <button
          type="button"
          aria-label="重置剪辑"
          title="重置为完整素材（撤销裁剪与切片）"
          onClick={() => {
            const next = hydrateTimelineSegments(clips, {
              clip_order: clips.map((clip) => clip.id),
              clip_edits: {},
              excluded_clip_ids: [],
            });
            setPlayhead(0);
            setPlaying(false);
            setTool("select");
            setZoom(1);
            applySegments(next, { selectId: next[0]?.id || null });
          }}
          className="flex size-7 items-center justify-center rounded-md hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <RotateCcw className="size-3.5" aria-hidden />
        </button>
      </div>

      {/* Hidden metadata probes for accurate source lengths */}
      {resolvedClips.map((clip) =>
        clip.url ? (
          <video
            key={`metadata:${clip.id}`}
            src={clip.url}
            aria-hidden
            muted
            playsInline
            preload="metadata"
            className="hidden"
            onLoadedMetadata={(event) => {
              const duration = mediaDuration(event.currentTarget);
              if (duration === null) return;
              setDurations((current) => ({
                ...current,
                [clip.id]: duration,
              }));
            }}
          />
        ) : null,
      )}
      {audioClips.map((clip) =>
        clip.url ? (
          <audio
            key={`audio-metadata:${clip.id}`}
            src={clip.url}
            aria-hidden
            preload="metadata"
            className="hidden"
            onLoadedMetadata={(event) => {
              const el = event.currentTarget;
              const store = () => {
                const duration = el.duration;
                if (!Number.isFinite(duration) || duration <= 0) return;
                setDurations((current) => {
                  if (current[clip.id] === duration) return current;
                  return { ...current, [clip.id]: duration };
                });
              };
              if (Number.isFinite(el.duration)) {
                store();
                return;
              }
              // Streamed MP3s without a Xing header report Infinity until
              // seeked to the end; force the decoder to resolve the length.
              try {
                el.currentTime = 1e101;
              } catch {
                return;
              }
              el.ontimeupdate = () => {
                el.ontimeupdate = null;
                store();
                el.currentTime = 0;
              };
            }}
          />
        ) : null,
      )}
    </section>
  );
}
