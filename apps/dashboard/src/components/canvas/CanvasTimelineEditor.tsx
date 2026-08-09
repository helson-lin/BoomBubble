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
import { cn } from "@/lib/utils";

export type TimelineEditorClip = {
  id: string;
  title: string;
  url: string | null;
  durationSec?: number;
};

type ClipDurationMap = Record<string, number>;
type ClipEditMap = Record<string, TimelineClipEdit>;

const MIN_CLIP_SECONDS = 0.2;

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

function timeLabel(seconds: number) {
  const safe = Math.max(0, seconds || 0);
  if (safe < 60) return `${safe.toFixed(1)}s`;
  const minutes = Math.floor(safe / 60);
  return `${minutes}:${String(Math.floor(safe % 60)).padStart(2, "0")}`;
}

function rulerLabel(seconds: number) {
  const safe = Math.max(0, Math.round(seconds || 0));
  const minutes = Math.floor(safe / 60);
  return `${String(minutes).padStart(2, "0")}:${String(safe % 60).padStart(2, "0")}`;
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
  const start = clamp(Number(edit?.trim_start_sec || 0), 0, safeDuration);
  const end = clamp(
    Number(edit?.trim_end_sec || safeDuration),
    Math.min(safeDuration, start + MIN_CLIP_SECONDS),
    safeDuration,
  );
  return { start, end };
}

function ClipFrames({ url, label }: { url: string | null; label: string }) {
  if (!url) {
    return (
      <span className="flex size-full items-center justify-center bg-white/[0.035] text-muted-foreground">
        <Film className="size-4" aria-hidden />
      </span>
    );
  }
  return (
    <span className="grid size-full grid-cols-3 overflow-hidden bg-black/60">
      {[0.12, 0.5, 0.86].map((ratio) => (
        <video
          key={ratio}
          src={url}
          aria-label={label}
          muted
          playsInline
          preload="metadata"
          className="size-full object-cover opacity-85"
          onLoadedMetadata={(event) => {
            const video = event.currentTarget;
            if (Number.isFinite(video.duration)) {
              video.currentTime = Math.max(0, video.duration * ratio);
            }
          }}
        />
      ))}
    </span>
  );
}

function TrimHandle({
  side,
  value,
  min,
  max,
  duration,
  onChange,
}: {
  side: "start" | "end";
  value: number;
  min: number;
  max: number;
  duration: number;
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
      aria-valuetext={`${side === "start" ? "入点" : "出点"} ${timeLabel(value)}`}
      className={cn(
        "absolute inset-y-0 z-20 w-3 cursor-ew-resize bg-primary text-primary-foreground shadow-[0_7px_20px_oklch(0_0_0/0.35)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-black",
        side === "start" ? "rounded-l-md" : "rounded-r-md",
      )}
      style={{ left: `calc(${(value / Math.max(duration, 0.001)) * 100}% - 6px)` }}
      onPointerDown={(event) => {
        event.preventDefault();
        event.stopPropagation();
        const track = event.currentTarget.parentElement;
        if (!track) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        const update = (clientX: number) => {
          const rect = track.getBoundingClientRect();
          onChange(
            clamp(
              ((clientX - rect.left) / Math.max(rect.width, 1)) * duration,
              min,
              max,
            ),
          );
        };
        update(event.clientX);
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
      <GripVertical className="pointer-events-none absolute left-1/2 top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2" />
    </button>
  );
}

function TimelineClip({
  clip,
  duration,
  edit,
  selected,
  width,
  onSelect,
  onEdit,
}: {
  clip: TimelineEditorClip;
  duration: number;
  edit: TimelineClipEdit | undefined;
  selected: boolean;
  width?: string;
  onSelect: () => void;
  onEdit: (edit: TimelineClipEdit) => void;
}) {
  const { start, end } = normalizedEdit(edit, duration);
  const left = (start / Math.max(duration, 0.001)) * 100;
  const right = 100 - (end / Math.max(duration, 0.001)) * 100;

  return (
    <div className="shrink-0" style={{ width: width || clamp(duration * 26, 116, 190) }}>
      <button
        type="button"
        onClick={onSelect}
        className={cn(
          "mb-1 flex w-full items-center gap-1 px-0.5 text-left text-[10px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
          selected ? "text-foreground" : "text-muted-foreground",
        )}
      >
        <span className="truncate">{clip.title}</span>
        <span className="ml-auto shrink-0 tabular-nums opacity-75">
          {timeLabel(end - start)}
        </span>
      </button>
      <div
        className={cn(
          "relative h-14 overflow-visible rounded-md bg-black/55 transition",
          selected
            ? "ring-2 ring-primary shadow-[0_12px_28px_oklch(0_0_0/0.38)]"
            : "ring-1 ring-white/10 hover:ring-white/25",
        )}
        onPointerDown={onSelect}
      >
        <ClipFrames url={clip.url} label={`${clip.title} 缩略图`} />
        <span
          className="pointer-events-none absolute inset-y-0 left-0 bg-black/75"
          style={{ width: `${left}%` }}
        />
        <span
          className="pointer-events-none absolute inset-y-0 right-0 bg-black/75"
          style={{ width: `${right}%` }}
        />
        {selected && (
          <>
            <TrimHandle
              side="start"
              value={start}
              min={0}
              max={Math.max(0, end - MIN_CLIP_SECONDS)}
              duration={duration}
              onChange={(value) =>
                onEdit({ trim_start_sec: value, trim_end_sec: end })
              }
            />
            <TrimHandle
              side="end"
              value={end}
              min={Math.min(duration, start + MIN_CLIP_SECONDS)}
              max={duration}
              duration={duration}
              onChange={(value) =>
                onEdit({ trim_start_sec: start, trim_end_sec: value })
              }
            />
          </>
        )}
      </div>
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
  const previewRef = useRef<HTMLVideoElement>(null);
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
  const [isPlaying, setIsPlaying] = useState(false);
  const [dirty, setDirty] = useState(false);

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
  const selectedClip =
    orderedClips.find((clip) => clip.id === selectedId) || orderedClips[0];
  const selectedDuration = selectedClip
    ? durations[selectedClip.id] || selectedClip.durationSec || 1
    : 1;
  const selectedEdit = normalizedEdit(
    selectedClip ? edits[selectedClip.id] : undefined,
    selectedDuration,
  );
  const selectedIndex = selectedClip
    ? orderedClips.findIndex((clip) => clip.id === selectedClip.id)
    : -1;
  const timelineSegments = useMemo(() => {
    let cursor = 0;
    return orderedClips.map((clip) => {
      const duration = durations[clip.id] || clip.durationSec || 1;
      const edit = normalizedEdit(edits[clip.id], duration);
      const segment = {
        clip,
        sourceDuration: duration,
        edit,
        start: cursor,
        end: cursor + edit.end - edit.start,
      };
      cursor = segment.end;
      return segment;
    });
  }, [durations, edits, orderedClips]);
  const totalDuration = timelineSegments.at(-1)?.end || 0;
  const rulerTicks = useMemo(() => {
    const lastWholeSecond = Math.floor(totalDuration);
    const labelEvery = totalDuration <= 12 ? 1 : Math.max(2, Math.ceil(totalDuration / 10));
    const ticks = Array.from({ length: lastWholeSecond + 1 }, (_, second) => ({
      second,
      label: second % labelEvery === 0,
    }));
    return ticks;
  }, [totalDuration]);
  const selectedSegment = timelineSegments.find(
    (segment) => segment.clip.id === selectedClip?.id,
  );

  function moveSelected(delta: number) {
    if (!selectedClip) return;
    setOrder((current) => {
      const next = [...current];
      const index = next.indexOf(selectedClip.id);
      const target = index + delta;
      if (index < 0 || target < 0 || target >= next.length) return current;
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
    setDirty(true);
  }

  function config(): FreeNodeOperationConfig {
    return {
      ...operationConfig,
      clip_order: order,
      clip_edits: edits,
      excluded_clip_ids: excludedIds,
    };
  }

  function seekTo(seconds: number) {
    const next = clamp(seconds, 0, totalDuration);
    setPlayhead(next);
    const segment =
      timelineSegments.find((item) => next >= item.start && next <= item.end) ||
      timelineSegments.at(-1);
    if (!segment) return;
    setSelectedId(segment.clip.id);
    if (segment.clip.id === selectedClip?.id && previewRef.current) {
      previewRef.current.currentTime =
        segment.edit.start + clamp(next - segment.start, 0, segment.end - segment.start);
    }
  }

  function seekFromClientX(clientX: number) {
    const track = trackRef.current;
    if (!track) return;
    const rect = track.getBoundingClientRect();
    seekTo(((clientX - rect.left) / Math.max(rect.width, 1)) * totalDuration);
  }

  if (!orderedClips.length) {
    return (
      <div className="flex h-24 items-center justify-center gap-2 rounded-xl bg-black/25 px-4 text-[10px] text-muted-foreground ring-1 ring-white/10">
        <Film className="size-4 text-primary/70" aria-hidden />
        {clips.length ? "当前片段已全部移除。" : "连接一个或多个视频节点后，可直接在这里裁剪。"}
        {clips.length > 0 && (
          <button
            type="button"
            onClick={() => {
              setExcludedIds([]);
              setOrder(clips.map((clip) => clip.id));
              setSelectedId(clips[0]?.id || null);
              setDirty(true);
            }}
            className="ml-1 text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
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
        if (event.key !== "Delete" || !selectedClip) return;
        event.preventDefault();
        const next = order.filter((id) => id !== selectedClip.id);
        setOrder(next);
        setExcludedIds((current) => [...new Set([...current, selectedClip.id])]);
        setSelectedId(next[Math.min(selectedIndex, next.length - 1)] || null);
        setDirty(true);
      }}
      className="rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
    >
      <div className="mb-3 flex h-28 items-center justify-center">
        {selectedClip?.url ? (
          <button
            type="button"
            aria-label={isPlaying ? "暂停当前片段" : "播放当前片段"}
            aria-pressed={isPlaying}
            onClick={() => {
              const video = previewRef.current;
              if (!video) return;
              if (video.paused) void video.play();
              else video.pause();
            }}
            className="group/preview relative h-28 w-72 overflow-hidden rounded-lg bg-black shadow-[0_15px_34px_oklch(0_0_0/0.46)] ring-1 ring-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <video
              key={selectedClip.id}
              ref={previewRef}
              src={selectedClip.url}
              muted
              playsInline
              preload="metadata"
              className="size-full object-contain"
              onPlay={() => setIsPlaying(true)}
              onPause={() => setIsPlaying(false)}
              onLoadedMetadata={(event) => {
                event.currentTarget.currentTime =
                  selectedEdit.start +
                  clamp(
                    playhead - (selectedSegment?.start || 0),
                    0,
                    selectedEdit.end - selectedEdit.start,
                  );
              }}
              onTimeUpdate={(event) => {
                if (!selectedSegment) return;
                const video = event.currentTarget;
                if (video.currentTime >= selectedEdit.end) {
                  video.pause();
                  video.currentTime = selectedEdit.start;
                }
                setPlayhead(
                  selectedSegment.start +
                    Math.max(0, video.currentTime - selectedEdit.start),
                );
              }}
            />
            <span className="absolute bottom-2 left-2 flex items-center gap-2 rounded-md bg-black/65 px-2 py-1 text-[10px] text-white backdrop-blur-md">
              {isPlaying ? <Pause className="size-3 fill-current" aria-hidden /> : <Play className="size-3 fill-current" aria-hidden />}
              {timeLabel(selectedEdit.start)} / {timeLabel(selectedEdit.end)}
            </span>
          </button>
        ) : (
          <div className="flex h-20 w-52 items-center justify-center gap-2 rounded-lg bg-black/35 text-[9px] text-muted-foreground ring-1 ring-white/8">
            <Film className="size-4" aria-hidden />
            当前片段尚无预览
          </div>
        )}
      </div>

      <div className="flex items-center gap-2">
        <div className="flex shrink-0 flex-col gap-2">
          <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary ring-1 ring-primary/20">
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
            className="flex size-9 items-center justify-center rounded-lg bg-white/[0.045] text-muted-foreground ring-1 ring-white/10 transition hover:bg-white/8 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-30"
          >
            <Download className="size-4" aria-hidden />
          </button>
        </div>

        <div className="min-w-0 flex-1 overflow-hidden rounded-xl bg-[oklch(0.12_0.008_280/0.97)] px-3 pb-3 pt-2 shadow-[0_18px_44px_oklch(0_0_0/0.46)] ring-1 ring-white/24">
          <div className="relative mb-1 h-5 text-[10px] tabular-nums text-muted-foreground">
            {rulerTicks.map(({ second, label }) => (
              <span
                key={second}
                className="absolute top-0 h-5 -translate-x-1/2 border-l border-white/20 pl-1"
                style={{ left: `${(second / Math.max(totalDuration, 0.001)) * 100}%` }}
              >
                {label ? rulerLabel(second) : null}
              </span>
            ))}
          </div>
          <div className="relative overflow-x-auto px-1 pb-4 pt-1">
            <div
              ref={trackRef}
              className="relative flex min-w-[520px] items-end gap-1.5"
              onPointerDown={(event) => {
                if ((event.target as HTMLElement).closest('[role="slider"]')) return;
                seekFromClientX(event.clientX);
              }}
            >
              {timelineSegments.map((segment) => (
                <TimelineClip
                  key={segment.clip.id}
                  clip={segment.clip}
                  duration={segment.sourceDuration}
                  edit={edits[segment.clip.id]}
                  selected={segment.clip.id === selectedClip?.id}
                  width={`${Math.max(12, ((segment.end - segment.start) / Math.max(totalDuration, 0.001)) * 100)}%`}
                  onSelect={() => {
                    setSelectedId(segment.clip.id);
                    setPlayhead(segment.start);
                  }}
                  onEdit={(edit) => {
                    setEdits((current) => ({
                      ...current,
                      [segment.clip.id]: edit,
                    }));
                    setDirty(true);
                  }}
                />
              ))}
              <button
                type="button"
                role="slider"
                aria-label="时间线播放头"
                aria-valuemin={0}
                aria-valuemax={totalDuration}
                aria-valuenow={playhead}
                aria-valuetext={rulerLabel(playhead)}
                className="absolute -bottom-3 top-[-27px] z-30 w-3 -translate-x-1/2 cursor-ew-resize focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                style={{ left: `${(playhead / Math.max(totalDuration, 0.001)) * 100}%` }}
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
                  seekTo(playhead + (event.key === "ArrowLeft" ? -0.1 : 0.1));
                }}
              >
                <span className="pointer-events-none absolute left-1/2 top-0 h-full w-px -translate-x-1/2 bg-white shadow-[0_8px_22px_oklch(0_0_0/0.5)]" />
                <span className="pointer-events-none absolute left-1/2 top-0 size-3 -translate-x-1/2 rounded-sm bg-white" />
              </button>
            </div>
            <div className="mt-1 h-px min-w-[520px] bg-white/12" />
          </div>
        </div>

        <div className="flex shrink-0 flex-col gap-2">
          <span className="flex size-9 items-center justify-center rounded-lg bg-white/[0.045] text-muted-foreground ring-1 ring-white/10">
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
            className="flex size-9 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-[0_9px_24px_oklch(0_0_0/0.36)] transition hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <Check className="size-4" aria-hidden />
          </button>
        </div>
      </div>

      <div className="mt-2 flex items-center gap-3 px-11 text-[10px] text-muted-foreground">
        <span className="min-w-0 flex-1 truncate">
          {selectedClip?.title} · 入点 {timeLabel(selectedEdit.start)} · 出点 {timeLabel(selectedEdit.end)}
        </span>
        <button
          type="button"
          onClick={() => moveSelected(-1)}
          disabled={selectedIndex <= 0}
          className="flex items-center gap-1 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-25"
        >
          <ChevronLeft className="size-3" aria-hidden /> 前移
        </button>
        <button
          type="button"
          onClick={() => moveSelected(1)}
          disabled={selectedIndex < 0 || selectedIndex === orderedClips.length - 1}
          className="flex items-center gap-1 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-25"
        >
          后移 <ChevronRight className="size-3" aria-hidden />
        </button>
        <button
          type="button"
          onClick={() => {
            if (!selectedClip) return;
            const next = order.filter((id) => id !== selectedClip.id);
            setOrder(next);
            setExcludedIds((current) => [
              ...new Set([...current, selectedClip.id]),
            ]);
            setSelectedId(next[Math.min(selectedIndex, next.length - 1)] || null);
            setDirty(true);
          }}
          className="flex items-center gap-1 hover:text-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <Trash2 className="size-3" aria-hidden /> Delete 删除当前素材
        </button>
        <button
          type="button"
          aria-label="重置剪辑"
          onClick={() => {
            setExcludedIds([]);
            setOrder(clips.map((clip) => clip.id));
            setEdits({});
            setPlayhead(0);
            setDirty(true);
          }}
          className="flex items-center gap-1 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <RotateCcw className="size-3" aria-hidden /> 重置
        </button>
      </div>

      {clips.map((clip) =>
        clip.url ? (
          <video
            key={`metadata:${clip.id}`}
            src={clip.url}
            muted
            playsInline
            preload="metadata"
            className="hidden"
            onLoadedMetadata={(event) => {
              if (!Number.isFinite(event.currentTarget.duration)) return;
              setDurations((current) => ({
                ...current,
                [clip.id]: event.currentTarget.duration,
              }));
            }}
          />
        ) : null,
      )}
    </section>
  );
}
