import { useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  Film,
  GripVertical,
  MousePointer2,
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

function ThumbnailStrip({
  url,
  start,
  end,
}: {
  url: string | null;
  start: number;
  end: number;
}) {
  if (!url) {
    return (
      <span className="flex size-full items-center justify-center bg-white/[0.025] text-muted-foreground">
        <Film className="size-4" aria-hidden />
      </span>
    );
  }
  return (
    <span className="grid size-full grid-cols-4 overflow-hidden bg-black/70">
      {[0.08, 0.34, 0.62, 0.88].map((ratio) => (
        <ThumbnailFrame
          key={ratio}
          url={url}
          time={start + (end - start) * ratio}
        />
      ))}
    </span>
  );
}

function ThumbnailFrame({ url, time }: { url: string; time: number }) {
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
      className="pointer-events-none size-full object-cover opacity-90"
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
}: {
  side: "start" | "end";
  value: number;
  min: number;
  max: number;
  pixelsPerSecond: number;
  onChange: (value: number) => void;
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
      className="absolute inset-y-[-5px] z-30 w-5 -translate-x-1/2 touch-none cursor-ew-resize focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
      style={{ left: side === "start" ? "0%" : "100%" }}
      onPointerDown={(event) => {
        event.preventDefault();
        event.stopPropagation();
        const track = event.currentTarget.parentElement;
        if (!track) return;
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
      }}
    >
      <span
        className={cn(
          "pointer-events-none absolute inset-y-0 left-1/2 flex w-2 -translate-x-1/2 items-center justify-center bg-primary text-primary-foreground shadow-[0_8px_22px_oklch(0_0_0/0.45)]",
          side === "start" ? "rounded-l-md" : "rounded-r-md",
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
        "group/clip relative h-16 shrink-0 overflow-visible rounded-md bg-black/60 transition-[opacity,box-shadow] duration-150",
        selected
          ? "ring-2 ring-primary shadow-[0_10px_24px_oklch(0_0_0/0.4)]"
          : "ring-1 ring-white/14 hover:ring-white/30",
        dragging && "opacity-40",
      )}
      style={{ width }}
    >
      <div className="size-full overflow-hidden rounded-md">
        <ThumbnailStrip url={clip.url} start={edit.start} end={edit.end} />
      </div>
      <button
        type="button"
        aria-label={`选择${clip.title}`}
        aria-pressed={selected}
        onClick={onSelect}
        className="absolute inset-0 z-10 cursor-pointer rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
      />
      <span className="pointer-events-none absolute left-1.5 top-1 rounded bg-black/70 px-1.5 py-0.5 text-[10px] font-medium text-white backdrop-blur-sm">
        {index + 1} · {clip.title}
      </span>
      <span className="pointer-events-none absolute bottom-1 right-1.5 rounded bg-black/70 px-1 py-0.5 text-[10px] tabular-nums text-white/85 backdrop-blur-sm">
        {timeLabel(edit.end - edit.start, true)}
      </span>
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
        width: outputLength * pixelsPerSecond,
      };
      outputCursor = segment.outputEnd;
      return segment;
    });
  }, [durations, edits, orderedClips]);

  const outputDuration = trackSegments.at(-1)?.outputEnd || 0;
  const timelinePixelsPerSecond = getTimelinePixelsPerSecond(outputDuration);
  const trackWidth = Math.max(520, outputDuration * timelinePixelsPerSecond);
  const selectedSegment =
    trackSegments.find((segment) => segment.clip.id === selectedId) ||
    trackSegments[0];
  const selectedIndex = selectedSegment
    ? trackSegments.findIndex(
        (segment) => segment.clip.id === selectedSegment.clip.id,
      )
    : -1;

  useEffect(() => {
    setPlayhead((current) => clamp(current, 0, outputDuration));
  }, [outputDuration]);

  const orderKey = order.join("|");
  useEffect(() => {
    if (previousOrderKeyRef.current === orderKey) return;
    previousOrderKeyRef.current = orderKey;
    setPlayhead(selectedSegment?.outputStart || 0);
  }, [orderKey, selectedSegment?.outputStart]);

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
      outputDuration <= 10 ? 1 : outputDuration <= 24 ? 2 : outputDuration <= 60 ? 5 : 10;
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

  function moveSelected(delta: number) {
    if (!selectedSegment) return;
    setOrder((current) => {
      const next = [...current];
      const index = next.indexOf(selectedSegment.clip.id);
      const target = index + delta;
      if (index < 0 || target < 0 || target >= next.length) return current;
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
    setDirty(true);
  }

  function deleteSelected() {
    if (!selectedSegment) return;
    const next = order.filter((id) => id !== selectedSegment.clip.id);
    setOrder(next);
    setExcludedIds((current) => [
      ...new Set([...current, selectedSegment.clip.id]),
    ]);
    setSelectedId(next[Math.min(selectedIndex, next.length - 1)] || null);
    setDirty(true);
  }

  function seekFromClientX(clientX: number) {
    const track = trackRef.current;
    if (!track) return;
    const rect = track.getBoundingClientRect();
    const next = pixelsToOutputTime(clientX - rect.left);
    setPlayhead(next);
    const segment =
      trackSegments.find(
        (item) => next >= item.outputStart && next <= item.outputEnd,
      ) || trackSegments.at(-1);
    if (segment) setSelectedId(segment.clip.id);
  }

  if (!orderedClips.length) {
    return (
      <div className="flex h-24 items-center justify-center gap-2 rounded-xl bg-black/30 px-4 text-[11px] text-muted-foreground ring-1 ring-white/10">
        <Film className="size-4 text-primary/75" aria-hidden />
        {clips.length
          ? "全部片段已移除，可恢复后继续剪辑。"
          : "连接一个或多个视频节点后，可直接在这里裁剪。"}
        {clips.length > 0 && (
          <button
            type="button"
            onClick={() => {
              setExcludedIds([]);
              setOrder(clips.map((clip) => clip.id));
              setSelectedId(clips[0]?.id || null);
              setDirty(true);
            }}
            className="ml-1 rounded-md px-2 py-1 text-primary hover:bg-white/6 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            恢复全部
          </button>
        )}
      </div>
    );
  }

  return (
    <section
      aria-label="画布视频剪辑台"
      tabIndex={0}
      onKeyDown={(event) => {
        if (event.key !== "Delete") return;
        event.preventDefault();
        deleteSelected();
      }}
      className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
    >
      <div className="mb-2 flex items-center justify-between px-11 text-[11px]">
        <div className="flex min-w-0 items-center gap-2">
          <span className="truncate font-medium text-foreground">
            {selectedSegment?.clip.title}
          </span>
          <span className="shrink-0 text-muted-foreground">
            {trackSegments.length} 个片段
          </span>
        </div>
        <div className="flex items-center gap-2 tabular-nums text-muted-foreground">
          {dirty && <span className="size-1.5 rounded-full bg-primary" aria-label="有未保存修改" />}
          <span>成片 {timeLabel(outputDuration, true)}</span>
        </div>
      </div>

      <div className="flex items-center gap-2">
        <div className="flex shrink-0 flex-col gap-2">
          <span
            className="flex size-9 items-center justify-center text-primary/80"
            title="裁剪模式"
            aria-hidden
          >
            <Scissors className="size-4" aria-hidden />
          </span>
          <button
            type="button"
            aria-label="保存剪辑"
            title="保存剪辑"
            disabled={!dirty}
            onClick={() => {
              onApply(config());
              setDirty(false);
            }}
            className="flex size-9 items-center justify-center rounded-lg bg-white/[0.045] text-muted-foreground ring-1 ring-white/10 transition hover:bg-white/8 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-30"
          >
            <Download className="size-4" aria-hidden />
          </button>
        </div>

        <div className="min-w-0 flex-1 overflow-hidden rounded-xl bg-[oklch(0.115_0.008_280/0.98)] px-3 pb-3 pt-2 shadow-[0_18px_42px_oklch(0_0_0/0.44)] ring-1 ring-white/22">
          <div className="overflow-x-auto overscroll-x-contain pb-1">
            <div
              ref={trackRef}
              className="relative"
              style={{ width: trackWidth }}
              onPointerDown={(event) => {
                if ((event.target as HTMLElement).closest('[role="slider"]')) return;
                seekFromClientX(event.clientX);
              }}
            >
              <div className="relative h-5 text-[10px] tabular-nums text-muted-foreground">
                {rulerTicks.map(({ second, label }) => (
                  <span
                    key={second}
                    className={cn(
                      "absolute bottom-0 border-l border-white/20 pl-1",
                      label ? "h-5" : "h-2",
                    )}
                    style={{ left: outputTimeToPixels(second) }}
                  >
                    {label ? timeLabel(second) : null}
                  </span>
                ))}
              </div>

              <div className="relative mt-1 flex items-center gap-0 pb-1">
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
                    }}
                    onEdit={(edit) => {
                      setEdits((current) => ({
                        ...current,
                        [segment.clip.id]: edit,
                      }));
                      setDirty(true);
                    }}
                    onDragStart={() => setDraggedId(segment.clip.id)}
                    onDragEnd={() => setDraggedId(null)}
                    onDrop={(placement) => {
                      if (!draggedId || draggedId === segment.clip.id) return;
                      setOrder((current) =>
                        reorderTimelineClips(
                          current,
                          draggedId,
                          segment.clip.id,
                          placement,
                        ),
                      );
                      setDraggedId(null);
                      setDirty(true);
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
                  className="absolute -bottom-2 top-[-25px] z-40 w-5 -translate-x-1/2 touch-none cursor-ew-resize focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  style={{ left: outputTimeToPixels(playhead) }}
                  onPointerDown={(event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    event.currentTarget.setPointerCapture(event.pointerId);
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
                    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
                    event.preventDefault();
                    setPlayhead((current) =>
                      clamp(
                        current + (event.key === "ArrowLeft" ? -0.1 : 0.1),
                        0,
                        outputDuration,
                      ),
                    );
                  }}
                >
                  <span className="pointer-events-none absolute left-1/2 top-0 h-full w-px -translate-x-1/2 bg-white shadow-[0_8px_20px_oklch(0_0_0/0.55)]" />
                  <span className="pointer-events-none absolute left-1/2 top-0 h-3 w-2.5 -translate-x-1/2 rounded-b-sm bg-white" />
                </button>
              </div>
            </div>
          </div>
        </div>

        <div className="flex shrink-0 flex-col gap-2">
          <span
            className="flex size-9 items-center justify-center text-muted-foreground/70"
            title="选择片段"
            aria-hidden
          >
            <MousePointer2 className="size-4" aria-hidden />
          </span>
          <button
            type="button"
            aria-label="保存剪辑并合成"
            title="保存并合成"
            onClick={() => {
              onApplyAndRun(config());
              setDirty(false);
            }}
            className="flex size-9 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-[0_9px_24px_oklch(0_0_0/0.38)] transition hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <Check className="size-4" aria-hidden />
          </button>
        </div>
      </div>

      <div className="mt-2 flex h-7 items-center gap-1.5 pl-11 pr-10 text-[10px] text-muted-foreground">
        <span className="min-w-0 flex-1 truncate tabular-nums">
          入点 {timeLabel(selectedSegment?.edit.start || 0, true)} · 出点{" "}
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
          disabled={selectedIndex < 0 || selectedIndex === trackSegments.length - 1}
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
            setExcludedIds([]);
            setOrder(clips.map((clip) => clip.id));
            setEdits({});
            setPlayhead(0);
            setDirty(true);
          }}
          className="flex size-7 items-center justify-center rounded-md hover:bg-white/6 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <RotateCcw className="size-3.5" aria-hidden />
        </button>
      </div>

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
