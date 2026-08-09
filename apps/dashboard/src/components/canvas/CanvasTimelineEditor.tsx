import { useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  Film,
  GripVertical,
  MousePointer2,
  Pause,
  Play,
  RotateCcw,
  Scissors,
  Trash2,
} from "lucide-react";

import type {
  FreeNodeOperationConfig,
  TimelineClipEdit,
} from "@/lib/freeCanvas";
import {
  mediaDuration,
  reorderTimelineClips,
  timelinePixelDeltaToSeconds,
  timelinePixelsPerSecond as getTimelinePixelsPerSecond,
  timelinePixelsToTime,
  timelineTimeToPixels,
} from "@/lib/timelineEditorModel";
import { cn } from "@/lib/utils";

export type TimelineEditorClip = {
  id: string;
  title: string;
  url: string | null;
  durationSec?: number;
};

type ClipDurationMap = Record<string, number>;
type ClipEditMap = Record<string, TimelineClipEdit>;

type TrackSegment = {
  clip: TimelineEditorClip;
  duration: number;
  edit: { start: number; end: number };
  outputStart: number;
  outputEnd: number;
  width: number;
};

const MIN_CLIP_SECONDS = 0.2;
const FRAME_CELL_PX = 36;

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

function initialClipOrder(
  clips: TimelineEditorClip[],
  configured: string[] | undefined,
  excluded: string[] | undefined = [],
) {
  const requested = configured || [];
  const excludedSet = new Set(excluded);
  return [
    ...requested.filter(
      (id) => clips.some((clip) => clip.id === id) && !excludedSet.has(id),
    ),
    ...clips
      .map((clip) => clip.id)
      .filter((id) => !requested.includes(id) && !excludedSet.has(id)),
  ];
}

function normalizedEdit(edit: TimelineClipEdit | undefined, duration: number) {
  const safeDuration = Math.max(duration, MIN_CLIP_SECONDS);
  const start = clamp(
    Number(edit?.trim_start_sec || 0),
    0,
    Math.max(0, safeDuration - MIN_CLIP_SECONDS),
  );
  const end = clamp(
    Number(edit?.trim_end_sec || safeDuration),
    Math.min(safeDuration, start + MIN_CLIP_SECONDS),
    safeDuration,
  );
  return { start, end };
}

/** Dense filmstrip: denser frame grid when the segment is wider. */
function Filmstrip({
  url,
  start,
  end,
  width,
}: {
  url: string | null;
  start: number;
  end: number;
  width: number;
}) {
  const frameCount = Math.max(
    4,
    Math.min(28, Math.round(Math.max(width, FRAME_CELL_PX) / FRAME_CELL_PX)),
  );
  if (!url) {
    return (
      <span className="flex size-full items-center justify-center bg-white/[0.03] text-muted-foreground">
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
          />
        );
      })}
    </span>
  );
}

function FilmFrame({ url, time }: { url: string; time: number }) {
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
    />
  );
}

function TrimHandle({
  side,
  value,
  min,
  max,
  pixelsPerSecond,
  onChange,
  onCommit,
}: {
  side: "start" | "end";
  value: number;
  min: number;
  max: number;
  pixelsPerSecond: number;
  onChange: (value: number) => void;
  onCommit?: () => void;
}) {
  return (
    <button
      type="button"
      role="slider"
      aria-label={side === "start" ? "调整片段入点" : "调整片段出点"}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={value}
      aria-valuetext={`${side === "start" ? "入点" : "出点"} ${timeLabel(value, true)}`}
      className="absolute inset-y-[-6px] z-30 w-5 -translate-x-1/2 touch-none cursor-ew-resize focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70"
      style={{ left: side === "start" ? "0%" : "100%" }}
      onPointerDown={(event) => {
        event.preventDefault();
        event.stopPropagation();
        event.currentTarget.setPointerCapture(event.pointerId);
        const initialX = event.clientX;
        const initialValue = value;
        const update = (clientX: number) => {
          onChange(
            clamp(
              initialValue +
                timelinePixelDeltaToSeconds(
                  clientX - initialX,
                  pixelsPerSecond,
                ),
              min,
              max,
            ),
          );
        };
        const onMove = (moveEvent: PointerEvent) => update(moveEvent.clientX);
        const onUp = () => {
          window.removeEventListener("pointermove", onMove);
          window.removeEventListener("pointerup", onUp);
          onCommit?.();
        };
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onUp, { once: true });
      }}
      onKeyDown={(event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        onChange(
          clamp(value + (event.key === "ArrowLeft" ? -0.1 : 0.1), min, max),
        );
        onCommit?.();
      }}
    >
      <span
        className={cn(
          "pointer-events-none absolute inset-y-0 left-1/2 flex w-[7px] -translate-x-1/2 items-center justify-center bg-white text-black/70 shadow-[0_6px_18px_oklch(0_0_0/0.55)]",
          side === "start" ? "rounded-l-[5px]" : "rounded-r-[5px]",
        )}
      >
        <GripVertical className="size-2.5" aria-hidden />
      </span>
    </button>
  );
}

function TimelineClip({
  segment,
  pixelsPerSecond,
  index,
  selected,
  dragging,
  onSelect,
  onEdit,
  onCommit,
  onDragStart,
  onDragEnd,
  onDrop,
}: {
  segment: TrackSegment;
  pixelsPerSecond: number;
  index: number;
  selected: boolean;
  dragging: boolean;
  onSelect: () => void;
  onEdit: (edit: TimelineClipEdit) => void;
  onCommit: () => void;
  onDragStart: () => void;
  onDragEnd: () => void;
  onDrop: (placement: "before" | "after") => void;
}) {
  const { clip, duration, edit, width } = segment;

  return (
    <div
      role="group"
      aria-label={`${clip.title}，片段 ${index + 1}`}
      draggable
      onDragStart={(event) => {
        event.dataTransfer.effectAllowed = "move";
        onDragStart();
      }}
      onDragEnd={onDragEnd}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        event.preventDefault();
        const rect = event.currentTarget.getBoundingClientRect();
        onDrop(event.clientX < rect.left + rect.width / 2 ? "before" : "after");
      }}
      className={cn(
        "group/clip relative h-[58px] shrink-0 overflow-visible transition-[opacity,filter] duration-150",
        dragging && "opacity-40",
      )}
      style={{ width }}
    >
      <div
        className={cn(
          "size-full overflow-hidden rounded-[7px]",
          selected
            ? "ring-2 ring-white shadow-[0_0_0_1px_oklch(1_0_0/0.35)]"
            : "ring-1 ring-white/12 opacity-80 group-hover/clip:opacity-100",
        )}
      >
        <Filmstrip
          url={clip.url}
          start={edit.start}
          end={edit.end}
          width={width}
        />
      </div>
      <button
        type="button"
        aria-label={`选择${clip.title}`}
        aria-pressed={selected}
        onClick={onSelect}
        className="absolute inset-0 z-10 cursor-pointer rounded-[7px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60"
      />
      {selected && (
        <>
          <TrimHandle
            side="start"
            value={edit.start}
            min={0}
            max={Math.max(0, edit.end - MIN_CLIP_SECONDS)}
            pixelsPerSecond={pixelsPerSecond}
            onChange={(value) =>
              onEdit({ trim_start_sec: value, trim_end_sec: edit.end })
            }
            onCommit={onCommit}
          />
          <TrimHandle
            side="end"
            value={edit.end}
            min={Math.min(duration, edit.start + MIN_CLIP_SECONDS)}
            max={duration}
            pixelsPerSecond={pixelsPerSecond}
            onChange={(value) =>
              onEdit({ trim_start_sec: edit.start, trim_end_sec: value })
            }
            onCommit={onCommit}
          />
        </>
      )}
    </div>
  );
}

export function CanvasTimelineEditor({
  clips,
  operationConfig,
  onApply,
  onApplyAndRun,
}: {
  clips: TimelineEditorClip[];
  operationConfig?: FreeNodeOperationConfig;
  onApply: (config: FreeNodeOperationConfig) => void;
  onApplyAndRun: (config: FreeNodeOperationConfig) => void;
}) {
  const clipsRef = useRef(clips);
  const trackRef = useRef<HTMLDivElement>(null);
  const previewRef = useRef<HTMLVideoElement>(null);
  const playRafRef = useRef<number | null>(null);
  clipsRef.current = clips;

  const [durations, setDurations] = useState<ClipDurationMap>({});
  const [order, setOrder] = useState(() =>
    initialClipOrder(
      clips,
      operationConfig?.clip_order,
      operationConfig?.excluded_clip_ids,
    ),
  );
  const [edits, setEdits] = useState<ClipEditMap>(
    () => operationConfig?.clip_edits || {},
  );
  const [selectedId, setSelectedId] = useState<string | null>(
    () =>
      initialClipOrder(
        clips,
        operationConfig?.clip_order,
        operationConfig?.excluded_clip_ids,
      )[0] || null,
  );
  const [excludedIds, setExcludedIds] = useState<string[]>(
    () => operationConfig?.excluded_clip_ids || [],
  );
  const [playhead, setPlayhead] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const previousOrderKeyRef = useRef(order.join("|"));

  const clipIds = clips.map((clip) => clip.id).join("|");
  const configKey = JSON.stringify({
    order: operationConfig?.clip_order || [],
    edits: operationConfig?.clip_edits || {},
    excluded: operationConfig?.excluded_clip_ids || [],
  });

  useEffect(() => {
    const snapshot = JSON.parse(configKey) as {
      order: string[];
      edits: ClipEditMap;
      excluded: string[];
    };
    const nextOrder = initialClipOrder(
      clipsRef.current,
      snapshot.order,
      snapshot.excluded,
    );
    setOrder(nextOrder);
    setEdits(snapshot.edits);
    setExcludedIds(snapshot.excluded);
    setSelectedId((current) =>
      current && nextOrder.includes(current) ? current : nextOrder[0] || null,
    );
    setDirty(false);
  }, [clipIds, configKey]);

  const orderedClips = useMemo(
    () =>
      order
        .map((id) => clips.find((clip) => clip.id === id))
        .filter((clip): clip is TimelineEditorClip => Boolean(clip)),
    [clips, order],
  );

  const trackSegments = useMemo(() => {
    const rawDurations = orderedClips.map(
      (clip) => durations[clip.id] || clip.durationSec || 1,
    );
    const normalized = orderedClips.map((clip, index) => {
      const duration = rawDurations[index];
      return { clip, duration, edit: normalizedEdit(edits[clip.id], duration) };
    });
    const totalOutput = normalized.reduce(
      (sum, item) => sum + item.edit.end - item.edit.start,
      0,
    );
    const pixelsPerSecond = getTimelinePixelsPerSecond(totalOutput);
    let outputCursor = 0;
    return normalized.map(({ clip, duration, edit }): TrackSegment => {
      const outputLength = edit.end - edit.start;
      const segment = {
        clip,
        duration,
        edit,
        outputStart: outputCursor,
        outputEnd: outputCursor + outputLength,
        width: Math.max(48, outputLength * pixelsPerSecond),
      };
      outputCursor = segment.outputEnd;
      return segment;
    });
  }, [durations, edits, orderedClips]);

  const outputDuration = trackSegments.at(-1)?.outputEnd || 0;
  const timelinePixelsPerSecond = getTimelinePixelsPerSecond(outputDuration);
  const trackWidth = Math.max(480, outputDuration * timelinePixelsPerSecond + 24);
  const selectedSegment =
    trackSegments.find((segment) => segment.clip.id === selectedId) ||
    trackSegments[0];
  const selectedIndex = selectedSegment
    ? trackSegments.findIndex(
        (segment) => segment.clip.id === selectedSegment.clip.id,
      )
    : -1;

  /** Map output-time playhead → source time inside the active clip. */
  function sourceTimeAtPlayhead(head: number, segment = selectedSegment) {
    if (!segment) return 0;
    const local = clamp(
      head - segment.outputStart,
      0,
      Math.max(0, segment.outputEnd - segment.outputStart),
    );
    return segment.edit.start + local;
  }

  useEffect(() => {
    setPlayhead((current) => clamp(current, 0, outputDuration));
  }, [outputDuration]);

  const orderKey = order.join("|");
  useEffect(() => {
    if (previousOrderKeyRef.current === orderKey) return;
    previousOrderKeyRef.current = orderKey;
    setPlayhead(selectedSegment?.outputStart || 0);
    setPlaying(false);
  }, [orderKey, selectedSegment?.outputStart]);

  // Keep the preview video frame in sync with the playhead when paused.
  useEffect(() => {
    const video = previewRef.current;
    if (!video || !selectedSegment?.clip.url || playing) return;
    const target = sourceTimeAtPlayhead(playhead, selectedSegment);
    if (Math.abs(video.currentTime - target) > 0.04) {
      video.currentTime = target;
    }
  }, [playhead, playing, selectedSegment]);

  // Advance playhead while playing; stop at clip end (or overall end).
  useEffect(() => {
    if (!playing) {
      if (playRafRef.current !== null) {
        cancelAnimationFrame(playRafRef.current);
        playRafRef.current = null;
      }
      previewRef.current?.pause();
      return;
    }
    const video = previewRef.current;
    if (!video || !selectedSegment?.clip.url) {
      setPlaying(false);
      return;
    }
    const startSource = sourceTimeAtPlayhead(playhead, selectedSegment);
    video.currentTime = startSource;
    void video.play().catch(() => setPlaying(false));

    let last = performance.now();
    const tick = (now: number) => {
      const dt = (now - last) / 1000;
      last = now;
      setPlayhead((current) => {
        const next = current + dt;
        const clipEnd = selectedSegment.outputEnd;
        if (next >= clipEnd - 0.001 || next >= outputDuration) {
          setPlaying(false);
          return Math.min(clipEnd, outputDuration);
        }
        return next;
      });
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
    // Intentionally start playback from the current head when `playing` flips on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, selectedSegment?.clip.id, selectedSegment?.outputEnd, outputDuration]);

  function outputTimeToPixels(seconds: number) {
    return timelineTimeToPixels(
      clamp(seconds, 0, outputDuration),
      timelinePixelsPerSecond,
    );
  }

  function pixelsToOutputTime(pixels: number) {
    return timelinePixelsToTime(
      pixels,
      timelinePixelsPerSecond,
      outputDuration,
    );
  }

  const rulerTicks = useMemo(() => {
    const tickEvery = outputDuration <= 60 ? 1 : outputDuration <= 300 ? 5 : 10;
    const labelEvery =
      outputDuration <= 10
        ? 1
        : outputDuration <= 24
          ? 2
          : outputDuration <= 60
            ? 5
            : 10;
    return Array.from(
      { length: Math.floor(outputDuration / tickEvery) + 1 },
      (_, index) => {
        const second = index * tickEvery;
        return { second, label: second % labelEvery === 0 };
      },
    );
  }, [outputDuration]);

  function config(): FreeNodeOperationConfig {
    return {
      ...operationConfig,
      clip_order: order,
      clip_edits: edits,
      excluded_clip_ids: excludedIds,
    };
  }

  function commitConfig(next?: FreeNodeOperationConfig) {
    onApply(next || config());
    setDirty(false);
  }

  function moveSelected(delta: number) {
    if (!selectedSegment) return;
    setOrder((current) => {
      const next = [...current];
      const index = next.indexOf(selectedSegment.clip.id);
      const target = index + delta;
      if (index < 0 || target < 0 || target >= next.length) return current;
      [next[index], next[target]] = [next[target], next[index]];
      const nextConfig: FreeNodeOperationConfig = {
        ...operationConfig,
        clip_order: next,
        clip_edits: edits,
        excluded_clip_ids: excludedIds,
      };
      queueMicrotask(() => commitConfig(nextConfig));
      return next;
    });
  }

  function deleteSelected() {
    if (!selectedSegment) return;
    const nextOrder = order.filter((id) => id !== selectedSegment.clip.id);
    const nextExcluded = [...new Set([...excludedIds, selectedSegment.clip.id])];
    setOrder(nextOrder);
    setExcludedIds(nextExcluded);
    setSelectedId(nextOrder[Math.min(selectedIndex, nextOrder.length - 1)] || null);
    setPlaying(false);
    commitConfig({
      ...operationConfig,
      clip_order: nextOrder,
      clip_edits: edits,
      excluded_clip_ids: nextExcluded,
    });
  }

  function seekFromClientX(clientX: number) {
    const track = trackRef.current;
    if (!track) return;
    const rect = track.getBoundingClientRect();
    const next = pixelsToOutputTime(clientX - rect.left);
    setPlayhead(next);
    setPlaying(false);
    const segment =
      trackSegments.find(
        (item) => next >= item.outputStart && next < item.outputEnd,
      ) ||
      trackSegments.find(
        (item) => next >= item.outputStart && next <= item.outputEnd,
      ) ||
      trackSegments.at(-1);
    if (segment) setSelectedId(segment.clip.id);
  }

  function togglePlay() {
    if (!selectedSegment?.clip.url || outputDuration <= 0) return;
    if (playhead >= (selectedSegment.outputEnd || outputDuration) - 0.05) {
      setPlayhead(selectedSegment.outputStart);
    }
    setPlaying((value) => !value);
  }

  if (!orderedClips.length) {
    return (
      <div
        role="region"
        aria-label="画布视频剪辑台"
        className="flex h-28 flex-col items-center justify-center gap-2 rounded-2xl bg-[oklch(0.12_0.01_280/0.96)] px-4 text-[11px] text-muted-foreground ring-1 ring-white/10"
      >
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
              const nextOrder = clips.map((clip) => clip.id);
              setExcludedIds([]);
              setOrder(nextOrder);
              setSelectedId(clips[0]?.id || null);
              commitConfig({
                ...operationConfig,
                clip_order: nextOrder,
                clip_edits: edits,
                excluded_clip_ids: [],
              });
            }}
            className="rounded-md px-2.5 py-1 text-primary hover:bg-white/6 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            恢复全部
          </button>
        )}
      </div>
    );
  }

  const previewUrl = selectedSegment?.clip.url || null;

  return (
    <section
      aria-label="画布视频剪辑台"
      tabIndex={0}
      onKeyDown={(event) => {
        if (event.key === " " && !(event.target as HTMLElement).matches("button, input, textarea")) {
          event.preventDefault();
          togglePlay();
          return;
        }
        if (event.key === "Delete" || event.key === "Backspace") {
          event.preventDefault();
          deleteSelected();
        }
      }}
      className="focus-visible:outline-none"
    >
      {/* Preview — matches Lovart-style floating player above the strip */}
      <div className="relative mx-auto mb-3 aspect-video w-full max-w-md overflow-hidden rounded-xl bg-black ring-1 ring-white/12">
        {previewUrl ? (
          <video
            ref={previewRef}
            key={selectedSegment?.clip.id || "preview"}
            src={previewUrl}
            muted
            playsInline
            preload="metadata"
            className="size-full object-contain"
            onLoadedMetadata={(event) => {
              const video = event.currentTarget;
              video.currentTime = sourceTimeAtPlayhead(playhead);
            }}
          />
        ) : (
          <div className="flex size-full flex-col items-center justify-center gap-2 text-muted-foreground">
            <Film className="size-6 opacity-50" aria-hidden />
            <span className="text-[11px]">等待视频素材</span>
          </div>
        )}
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-black/70 to-transparent" />
        <div className="absolute inset-x-0 bottom-2 flex items-center justify-center gap-2">
          <button
            type="button"
            aria-label={playing ? "暂停预览" : "播放预览"}
            disabled={!previewUrl}
            onClick={togglePlay}
            className="pointer-events-auto flex items-center gap-2 rounded-full border border-white/15 bg-black/55 px-3 py-1.5 text-[11px] tabular-nums text-white/95 shadow-lg backdrop-blur-md transition hover:bg-black/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/50 disabled:opacity-40"
          >
            {playing ? (
              <Pause className="size-3.5 fill-current" aria-hidden />
            ) : (
              <Play className="size-3.5 translate-x-px fill-current" aria-hidden />
            )}
            <span>
              {timeLabel(playhead)} / {timeLabel(outputDuration)}
            </span>
          </button>
        </div>
      </div>

      {/* Track row: side tools + filmstrip */}
      <div className="flex items-center gap-2">
        <div className="flex shrink-0 flex-col gap-1.5">
          <span
            className="flex size-9 items-center justify-center rounded-xl bg-white/[0.05] text-primary ring-1 ring-white/10"
            title="裁剪模式"
            aria-hidden
          >
            <Scissors className="size-3.5" aria-hidden />
          </span>
          <button
            type="button"
            aria-label="保存剪辑"
            title={dirty ? "保存剪辑" : "已自动同步"}
            onClick={() => commitConfig()}
            className="flex size-9 items-center justify-center rounded-xl bg-white/[0.05] text-muted-foreground ring-1 ring-white/10 transition hover:bg-white/8 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <Download className="size-3.5" aria-hidden />
          </button>
        </div>

        <div className="min-w-0 flex-1 overflow-hidden rounded-2xl bg-[oklch(0.13_0.01_280/0.97)] px-3 pb-3 pt-2.5 shadow-[0_18px_42px_oklch(0_0_0/0.4)] ring-1 ring-white/14">
          <div className="overflow-x-auto overscroll-x-contain [scrollbar-width:thin]">
            <div
              ref={trackRef}
              className="relative select-none"
              style={{ width: trackWidth }}
              onPointerDown={(event) => {
                if ((event.target as HTMLElement).closest('[role="slider"]')) {
                  return;
                }
                seekFromClientX(event.clientX);
              }}
            >
              <div className="relative h-5 text-[10px] tabular-nums text-white/45">
                {rulerTicks.map(({ second, label }) => (
                  <span
                    key={second}
                    className={cn(
                      "absolute bottom-0 border-l border-white/18 pl-1",
                      label ? "h-5 text-white/55" : "h-2",
                    )}
                    style={{ left: outputTimeToPixels(second) }}
                  >
                    {label ? timeLabel(second) : null}
                  </span>
                ))}
              </div>

              <div className="relative mt-1.5 flex items-center gap-0.5 pb-1">
                {trackSegments.map((segment, index) => (
                  <TimelineClip
                    key={segment.clip.id}
                    segment={segment}
                    pixelsPerSecond={timelinePixelsPerSecond}
                    index={index}
                    selected={segment.clip.id === selectedSegment?.clip.id}
                    dragging={draggedId === segment.clip.id}
                    onSelect={() => {
                      setSelectedId(segment.clip.id);
                      setPlayhead(segment.outputStart);
                      setPlaying(false);
                    }}
                    onEdit={(edit) => {
                      setEdits((current) => ({
                        ...current,
                        [segment.clip.id]: edit,
                      }));
                      setDirty(true);
                    }}
                    onCommit={() => {
                      // Commit latest edits after handle release.
                      setEdits((current) => {
                        const nextConfig: FreeNodeOperationConfig = {
                          ...operationConfig,
                          clip_order: order,
                          clip_edits: current,
                          excluded_clip_ids: excludedIds,
                        };
                        queueMicrotask(() => commitConfig(nextConfig));
                        return current;
                      });
                    }}
                    onDragStart={() => setDraggedId(segment.clip.id)}
                    onDragEnd={() => setDraggedId(null)}
                    onDrop={(placement) => {
                      if (!draggedId || draggedId === segment.clip.id) return;
                      setOrder((current) => {
                        const next = reorderTimelineClips(
                          current,
                          draggedId,
                          segment.clip.id,
                          placement,
                        );
                        const nextConfig: FreeNodeOperationConfig = {
                          ...operationConfig,
                          clip_order: next,
                          clip_edits: edits,
                          excluded_clip_ids: excludedIds,
                        };
                        queueMicrotask(() => commitConfig(nextConfig));
                        return next;
                      });
                      setDraggedId(null);
                    }}
                  />
                ))}

                <button
                  type="button"
                  role="slider"
                  aria-label="时间线播放头"
                  aria-valuemin={0}
                  aria-valuemax={outputDuration}
                  aria-valuenow={playhead}
                  aria-valuetext={timeLabel(playhead, true)}
                  className="absolute -bottom-1 top-[-22px] z-40 w-5 -translate-x-1/2 touch-none cursor-ew-resize focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60"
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
                  <span className="pointer-events-none absolute left-1/2 top-0 h-full w-px -translate-x-1/2 bg-white shadow-[0_0_12px_oklch(1_0_0/0.55)]" />
                  <span className="pointer-events-none absolute left-1/2 top-0 h-3.5 w-2.5 -translate-x-1/2 rounded-b-md bg-white shadow-sm" />
                </button>
              </div>
            </div>
          </div>
        </div>

        <div className="flex shrink-0 flex-col gap-1.5">
          <span
            className="flex size-9 items-center justify-center rounded-xl bg-white/[0.05] text-muted-foreground/80 ring-1 ring-white/10"
            title="选择片段"
            aria-hidden
          >
            <MousePointer2 className="size-3.5" aria-hidden />
          </span>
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

      <div className="mt-2 flex flex-wrap items-center gap-1.5 pl-11 pr-11 text-[10px] text-muted-foreground">
        <span className="rounded-md bg-white/[0.05] px-2 py-1 text-foreground/75 ring-1 ring-white/8">
          拖动两端 裁剪素材
        </span>
        {dirty && (
          <span className="text-primary/80" aria-label="有未保存修改">
            同步中…
          </span>
        )}
        <span className="min-w-0 flex-1 truncate tabular-nums">
          {selectedSegment?.clip.title} · 入点{" "}
          {timeLabel(selectedSegment?.edit.start || 0, true)} · 出点{" "}
          {timeLabel(selectedSegment?.edit.end || 0, true)}
        </span>
        <button
          type="button"
          aria-label="片段前移"
          title="片段前移"
          onClick={() => moveSelected(-1)}
          disabled={selectedIndex <= 0}
          className="flex size-7 items-center justify-center rounded-md hover:bg-white/6 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-25"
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
          className="flex size-7 items-center justify-center rounded-md hover:bg-white/6 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-25"
        >
          <ChevronRight className="size-3.5" aria-hidden />
        </button>
        <button
          type="button"
          aria-label="删除当前素材"
          title="Delete 删除当前素材"
          onClick={deleteSelected}
          className="flex h-7 items-center gap-1 rounded-md px-2 hover:bg-destructive/10 hover:text-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <Trash2 className="size-3" aria-hidden /> 删除
        </button>
        <button
          type="button"
          aria-label="重置剪辑"
          title="重置剪辑"
          onClick={() => {
            const nextOrder = clips.map((clip) => clip.id);
            setExcludedIds([]);
            setOrder(nextOrder);
            setEdits({});
            setPlayhead(0);
            setPlaying(false);
            commitConfig({
              ...operationConfig,
              clip_order: nextOrder,
              clip_edits: {},
              excluded_clip_ids: [],
            });
          }}
          className="flex size-7 items-center justify-center rounded-md hover:bg-white/6 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <RotateCcw className="size-3.5" aria-hidden />
        </button>
      </div>

      {/* Hidden metadata probes for accurate clip lengths */}
      {clips.map((clip) =>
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
    </section>
  );
}
