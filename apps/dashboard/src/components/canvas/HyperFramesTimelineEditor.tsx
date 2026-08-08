import { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Clapperboard,
  Play,
  Save,
  Sparkles,
  X,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { mediaUriUrl } from "@/lib/api";
import type {
  FreeNode,
  FreeNodeOperationConfig,
  TimelineClipEdit,
} from "@/lib/freeCanvas";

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
>;

function clipUrl(clip: TimelineClip): string {
  const selected = clip.variants?.find((item) => item.id === clip.selectedVariantId);
  return (
    selected?.previewUrl ||
    selected?.remoteUrl ||
    (selected?.outputUri ? mediaUriUrl(selected.outputUri) : "") ||
    clip.previewUrl ||
    clip.remoteUrl ||
    (clip.outputUri ? mediaUriUrl(clip.outputUri) : "") ||
    ""
  );
}

function sourceDuration(clip: TimelineClip, measured?: number): number {
  return Math.max(0.1, Number(measured) || Number(clip.durationSec) || 10);
}

function normalizedEdit(
  clip: TimelineClip,
  edit?: TimelineClipEdit,
  measuredDuration?: number,
): Required<TimelineClipEdit> {
  const duration = sourceDuration(clip, measuredDuration);
  const start = Math.max(0, Math.min(duration - 0.1, Number(edit?.trim_start_sec) || 0));
  const end = Math.max(
    start + 0.1,
    Math.min(duration, Number(edit?.trim_end_sec) || duration),
  );
  return {
    trim_start_sec: start,
    trim_end_sec: end,
    volume: Math.max(0, Math.min(1, Number(edit?.volume ?? 1))),
    transition: edit?.transition === "none" ? "none" : "crossfade",
  };
}

export function HyperFramesTimelineEditor({
  open,
  node,
  clips,
  rendererEnabled,
  onSave,
  onClose,
}: {
  open: boolean;
  node: FreeNode;
  clips: TimelineClip[];
  rendererEnabled: boolean;
  onSave: (config: FreeNodeOperationConfig) => void;
  onClose: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [draft, setDraft] = useState<FreeNodeOperationConfig>({});
  const [selectedId, setSelectedId] = useState("");
  const [mediaDurations, setMediaDurations] = useState<Record<string, number>>(
    {},
  );

  useEffect(() => {
    if (!open) return;
    const order = [
      ...(node.operationConfig?.clip_order || []).filter((id) =>
        clips.some((clip) => clip.id === id),
      ),
      ...clips.map((clip) => clip.id).filter(
        (id) => !(node.operationConfig?.clip_order || []).includes(id),
      ),
    ];
    setDraft({
      render_engine: "hyperframes",
      fps: 30,
      quality: "standard",
      transition_seconds: 0.35,
      bgm_volume: 0.2,
      burn_subtitles: true,
      ...node.operationConfig,
      clip_order: order,
    });
    setSelectedId((current) =>
      order.includes(current) ? current : order[0] || "",
    );
    setMediaDurations({});
  }, [clips, node.id, node.operationConfig, open]);

  useEffect(() => {
    if (!open) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [onClose, open]);

  const ordered = useMemo(
    () =>
      (draft.clip_order || [])
        .map((id) => clips.find((clip) => clip.id === id))
        .filter((clip): clip is TimelineClip => Boolean(clip)),
    [clips, draft.clip_order],
  );
  const selected = ordered.find((clip) => clip.id === selectedId) || ordered[0];
  const selectedEdit = selected
    ? normalizedEdit(
        selected,
        draft.clip_edits?.[selected.id],
        mediaDurations[selected.id],
      )
    : null;
  const durations = ordered.map((clip) => {
    const edit = normalizedEdit(
      clip,
      draft.clip_edits?.[clip.id],
      mediaDurations[clip.id],
    );
    return edit.trim_end_sec - edit.trim_start_sec;
  });
  const totalDuration = durations.reduce((sum, value) => sum + value, 0);

  if (!open) return null;

  function updateClip(id: string, patch: Partial<TimelineClipEdit>) {
    const clip = clips.find((item) => item.id === id);
    if (!clip) return;
    const current = normalizedEdit(
      clip,
      draft.clip_edits?.[id],
      mediaDurations[id],
    );
    setDraft((value) => ({
      ...value,
      clip_edits: {
        ...value.clip_edits,
        [id]: { ...current, ...patch },
      },
    }));
  }

  function moveClip(id: string, delta: number) {
    const order = [...(draft.clip_order || [])];
    const index = order.indexOf(id);
    const next = index + delta;
    if (index < 0 || next < 0 || next >= order.length) return;
    [order[index], order[next]] = [order[next], order[index]];
    setDraft((value) => ({ ...value, clip_order: order }));
  }

  return (
    <div
      className="fixed inset-0 z-[320] flex bg-black/78 p-3 backdrop-blur-md sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-label="HyperFrames 专业剪辑"
    >
      <div className="glass-deep mx-auto flex min-h-0 w-full max-w-7xl flex-col overflow-hidden rounded-xl border border-white/12 shadow-2xl shadow-black/60">
        <header className="flex h-13 shrink-0 items-center justify-between border-b border-white/8 px-4">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="flex size-8 items-center justify-center rounded-lg bg-primary/12 text-primary">
              <Clapperboard className="size-4" />
            </span>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold">HyperFrames 专业剪辑</p>
              <p className="text-[10px] text-muted-foreground">
                {ordered.length} 个片段 · {totalDuration.toFixed(1)} 秒 · 参数自动保存到时间线节点
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition hover:bg-white/10 hover:text-foreground"
            aria-label="关闭专业剪辑"
          >
            <X className="size-4" />
          </button>
        </header>

        <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[minmax(0,1fr)_300px]">
          <section className="flex min-h-0 flex-col border-b border-white/8 lg:border-b-0 lg:border-r">
            <div className="flex min-h-0 flex-1 items-center justify-center bg-[oklch(0.09_0.008_280)] p-4">
              {selected && clipUrl(selected) ? (
                <video
                  ref={videoRef}
                  key={selected.id}
                  src={clipUrl(selected)}
                  controls
                  playsInline
                  className="max-h-full max-w-full rounded-lg bg-black object-contain shadow-2xl"
                  onLoadedMetadata={(event) => {
                    const duration = event.currentTarget.duration;
                    if (Number.isFinite(duration) && duration > 0) {
                      setMediaDurations((current) => ({
                        ...current,
                        [selected.id]: duration,
                      }));
                    }
                    if (selectedEdit) {
                      event.currentTarget.currentTime = selectedEdit.trim_start_sec;
                    }
                  }}
                />
              ) : (
                <div className="flex flex-col items-center gap-2 text-muted-foreground">
                  <Play className="size-8 opacity-40" />
                  <p className="text-xs">连接并生成视频后可在这里预览剪辑</p>
                </div>
              )}
            </div>

            <div className="shrink-0 border-t border-white/8 bg-black/20 p-3">
              <div className="mb-2 flex items-center justify-between">
                <span className="text-[10px] font-medium text-foreground/80">主视频轨道</span>
                <span className="text-[9px] tabular-nums text-muted-foreground">
                  {totalDuration.toFixed(1)}s
                </span>
              </div>
              <div className="flex h-14 gap-1 overflow-hidden rounded-lg bg-black/35 p-1">
                {ordered.map((clip, index) => {
                  const duration = durations[index] || 0.1;
                  return (
                    <button
                      key={clip.id}
                      type="button"
                      onClick={() => setSelectedId(clip.id)}
                      className={`relative min-w-16 overflow-hidden rounded-md border px-2 text-left transition ${
                        clip.id === selected?.id
                          ? "border-primary/70 bg-primary/16"
                          : "border-white/8 bg-white/6 hover:bg-white/10"
                      }`}
                      style={{ flexGrow: Math.max(1, duration) }}
                    >
                      <span className="block truncate text-[9px] text-foreground/90">
                        {index + 1}. {clip.title}
                      </span>
                      <span className="mt-1 block text-[8px] tabular-nums text-muted-foreground">
                        {duration.toFixed(1)}s
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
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
                ? "最终成片由隔离的 HyperFrames Worker 渲染"
                : "渲染服务未启用；运行时将回退 FFmpeg 快速成片"}
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1 text-[9px] text-muted-foreground">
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
              <label className="space-y-1 text-[9px] text-muted-foreground">
                质量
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

            <label className="mt-3 block space-y-1 text-[9px] text-muted-foreground">
              转场时长 · {(draft.transition_seconds || 0).toFixed(2)}s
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

            {selected && selectedEdit && (
              <div className="mt-4 border-t border-white/8 pt-3">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <p className="min-w-0 truncate text-[11px] font-medium">{selected.title}</p>
                  <div className="flex gap-1">
                    <button
                      type="button"
                      onClick={() => moveClip(selected.id, -1)}
                      className="flex size-6 items-center justify-center rounded-md bg-white/6 text-muted-foreground hover:bg-white/10"
                      aria-label="片段前移"
                    >
                      <ChevronUp className="size-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveClip(selected.id, 1)}
                      className="flex size-6 items-center justify-center rounded-md bg-white/6 text-muted-foreground hover:bg-white/10"
                      aria-label="片段后移"
                    >
                      <ChevronDown className="size-3" />
                    </button>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <label className="space-y-1 text-[9px] text-muted-foreground">
                    入点（秒）
                    <input
                      type="number"
                      min="0"
                      max={selectedEdit.trim_end_sec - 0.1}
                      step="0.1"
                      value={selectedEdit.trim_start_sec}
                      onChange={(event) =>
                        updateClip(selected.id, {
                          trim_start_sec: Number(event.target.value),
                        })
                      }
                      className="h-8 w-full rounded-lg border border-white/10 bg-black/25 px-2 text-[10px] outline-none focus:border-primary/50"
                    />
                  </label>
                  <label className="space-y-1 text-[9px] text-muted-foreground">
                    出点（秒）
                    <input
                      type="number"
                      min={selectedEdit.trim_start_sec + 0.1}
                      max={sourceDuration(selected, mediaDurations[selected.id])}
                      step="0.1"
                      value={selectedEdit.trim_end_sec}
                      onChange={(event) =>
                        updateClip(selected.id, {
                          trim_end_sec: Number(event.target.value),
                        })
                      }
                      className="h-8 w-full rounded-lg border border-white/10 bg-black/25 px-2 text-[10px] outline-none focus:border-primary/50"
                    />
                  </label>
                </div>
                <label className="mt-3 block space-y-1 text-[9px] text-muted-foreground">
                  原声 · {Math.round(selectedEdit.volume * 100)}%
                  <input
                    type="range"
                    min="0"
                    max="1"
                    step="0.05"
                    value={selectedEdit.volume}
                    onChange={(event) =>
                      updateClip(selected.id, { volume: Number(event.target.value) })
                    }
                    className="w-full accent-[oklch(0.86_0.04_95)]"
                  />
                </label>
                <label className="mt-3 block space-y-1 text-[9px] text-muted-foreground">
                  入场转场
                  <Select
                    value={selectedEdit.transition}
                    onChange={(value) =>
                      updateClip(selected.id, {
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

        <footer className="flex shrink-0 items-center justify-between border-t border-white/8 px-4 py-2.5">
          <p className="text-[9px] text-muted-foreground">
            保存后运行时间线节点即可渲染；服务不可用时按部署策略回退 FFmpeg。
          </p>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={onClose}>
              取消
            </Button>
            <Button
              size="sm"
              disabled={!ordered.length}
              onClick={() =>
                onSave({ ...draft, render_engine: "hyperframes" })
              }
            >
              <Save className="size-3.5" />
              保存剪辑
            </Button>
          </div>
        </footer>
      </div>
    </div>
  );
}
