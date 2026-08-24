import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import {
  AudioLines,
  Bot,
  CheckCircle2,
  Clapperboard,
  ClipboardList,
  FileText,
  Film,
  GitBranch,
  Image as ImageIcon,
  Maximize2,
  Package,
  Pause,
  Play,
  Plus,
  X,
  Upload,
} from "lucide-react";

import { DotMatrixLoader } from "@/components/ui/dot-matrix-loader";
import { InlineTitle } from "@/components/ui/inline-title";
import {
  MediaLoadFallback,
  imageLoadPhaseFromElement,
  videoLoadPhaseFromElement,
} from "@/components/ui/media-player";
import {
  FREE_TEXT_NODE_DEFAULT_H,
  clampTextNodeHeight,
  clampTextNodeWidth,
  freeNodeHeight,
  freeNodeWidth,
  isDocumentNodeKind,
  isMediaAssetNode,
  type FreeNode,
} from "@/lib/freeCanvas";
import { browserMediaUrl } from "@/lib/api";
import { cn } from "@/lib/utils";


/** Agent task node icons — maps workflow_plan task ids to lucide glyphs. */
const TASK_ICONS: Record<string, typeof Bot> = {
  generate_script: ClipboardList,
  compliance_review: CheckCircle2,
  validate_product: Package,
  qa_check: CheckCircle2,
};

function isNodeControlTarget(target: EventTarget | null) {
  return (
    target instanceof HTMLElement &&
    Boolean(
      target.closest(
        "button, input, textarea, select, a, [contenteditable='true'], [data-no-drag], [data-port]",
      ),
    )
  );
}

function nodeEmptyState(kind: FreeNode["kind"]): {
  Icon: typeof ImageIcon;
  idle: string;
  running: string;
  failed: string;
} {
  if (kind === "image_asset") {
    return {
      Icon: ImageIcon,
      idle: "等待载入图片",
      running: "图片导入中…",
      failed: "图片载入失败",
    };
  }
  if (kind === "video_asset") {
    return {
      Icon: Film,
      idle: "等待载入视频",
      running: "视频导入中…",
      failed: "视频载入失败",
    };
  }
  if (kind === "gen_video") {
    return {
      Icon: Film,
      idle: "等待画面",
      running: "生成中…",
      failed: "生成失败",
    };
  }
  if (kind === "tts") {
    return {
      Icon: AudioLines,
      idle: "等待配音文案",
      running: "配音生成中…",
      failed: "配音生成失败",
    };
  }
  if (kind === "subtitle") {
    return {
      Icon: FileText,
      idle: "等待生成字幕",
      running: "字幕生成中…",
      failed: "字幕生成失败",
    };
  }
  if (kind === "bgm") {
    return {
      Icon: AudioLines,
      idle: "等待添加 BGM",
      running: "BGM 处理中…",
      failed: "BGM 处理失败",
    };
  }
  if (kind === "timeline") {
    return {
      Icon: Clapperboard,
      idle: "等待合成视频",
      running: "成片合成中…",
      failed: "成片合成失败",
    };
  }
  if (kind === "media_qa") {
    return {
      Icon: CheckCircle2,
      idle: "等待质检视频",
      running: "媒体质检中…",
      failed: "媒体质检失败",
    };
  }
  if (kind === "variant_experiment") {
    return {
      Icon: GitBranch,
      idle: "等待绑定变体",
      running: "实验计算中…",
      failed: "变体实验失败",
    };
  }
  if (kind === "publish_video") {
    return {
      Icon: Film,
      idle: "等待发布交付",
      running: "交付打包中…",
      failed: "发布交付失败",
    };
  }
  if (["remove_background", "outpaint", "upscale", "inpaint"].includes(kind)) {
    return {
      Icon: ImageIcon,
      idle: "等待处理图片",
      running: "图片处理中…",
      failed: "图片处理失败",
    };
  }
  return {
    Icon: ImageIcon,
    idle: "等待画面",
    running: "生成中…",
    failed: "生成失败",
  };
}

/** Compact node video: first frame stays literal, no blur or fade overlay. */
function NodeVideoPreview({
  src,
  onDuration,
}: {
  src: string;
  onDuration: (duration: number) => void;
}) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");

  useLayoutEffect(() => {
    const cached = videoLoadPhaseFromElement(videoRef.current);
    setPhase(cached ?? "loading");
  }, [src]);

  return (
    <div className="relative size-full">
      {phase === "error" && (
        <MediaLoadFallback kind="video" label="视频预览不可用" />
      )}
      <video
        ref={videoRef}
        src={src}
        className="size-full object-contain"
        muted
        loop
        playsInline
        preload="auto"
        onLoadedData={() => setPhase("ready")}
        onCanPlay={() => setPhase("ready")}
        onError={() => setPhase("error")}
        onLoadedMetadata={(event) => {
          if (event.currentTarget.readyState >= 2) setPhase("ready");
          onDuration(event.currentTarget.duration);
        }}
      />
    </div>
  );
}

const NODE_IMAGE_PREVIEW_RETRY_DELAYS_MS = [250, 750] as const;

/** Keep a newly-created artifact alive through a short API/storage race. */
export const NODE_IMAGE_PREVIEW_MAX_RETRIES =
  NODE_IMAGE_PREVIEW_RETRY_DELAYS_MS.length;

export function nextImagePreviewRetryAttempt(attempt: number): number | null {
  const current = Number.isFinite(attempt)
    ? Math.max(0, Math.floor(attempt))
    : 0;
  return current >= NODE_IMAGE_PREVIEW_MAX_RETRIES ? null : current + 1;
}

/**
 * Make a failed artifact request fetch a fresh response without changing the
 * durable preview URL stored in the graph. Relative API URLs stay relative so
 * the Vite proxy and authenticated browser session remain in use.
 */
export function imagePreviewRetryUrl(src: string, attempt: number): string {
  if (attempt <= 0 || /^(?:blob:|data:)/i.test(src) || !src.trim()) {
    return src;
  }
  const hashIndex = src.indexOf("#");
  const beforeHash = hashIndex === -1 ? src : src.slice(0, hashIndex);
  const hash = hashIndex === -1 ? "" : src.slice(hashIndex);
  const separator = beforeHash.includes("?") ? "&" : "?";
  return `${beforeHash}${separator}preview_retry=${attempt}${hash}`;
}

type NodeImagePreviewLoad = {
  src: string;
  attempt: number;
  phase: "loading" | "ready" | "error";
};

/** Canvas images stay visually literal and fully visible inside the node. */
function NodeImagePreview({ src }: { src: string }) {
  const imgRef = useRef<HTMLImageElement | null>(null);
  const retryTimerRef = useRef<number | null>(null);
  const [load, setLoad] = useState<NodeImagePreviewLoad>(() => ({
    src,
    attempt: 0,
    phase: "loading",
  }));
  // During the render where src changes, use a fresh logical load immediately
  // instead of briefly showing the previous image's error state.
  const activeLoad: NodeImagePreviewLoad =
    load.src === src ? load : { src, attempt: 0, phase: "loading" };
  const requestSrc = imagePreviewRetryUrl(src, activeLoad.attempt);
  const loadRef = useRef(activeLoad);
  loadRef.current = activeLoad;
  const clearRetryTimer = useCallback(() => {
    if (retryTimerRef.current === null) return;
    window.clearTimeout(retryTimerRef.current);
    retryTimerRef.current = null;
  }, []);

  const scheduleRetry = useCallback(() => {
    clearRetryTimer();
    const current = loadRef.current;
    if (current.src !== src) return;
    const nextAttempt = nextImagePreviewRetryAttempt(current.attempt);
    if (nextAttempt === null) {
      setLoad((previous) =>
        previous.src === src ? { ...previous, phase: "error" } : previous,
      );
      return;
    }
    setLoad((previous) =>
      previous.src === src ? { ...previous, phase: "loading" } : previous,
    );
    const delay =
      NODE_IMAGE_PREVIEW_RETRY_DELAYS_MS[current.attempt] ||
      NODE_IMAGE_PREVIEW_RETRY_DELAYS_MS.at(-1) ||
      750;
    retryTimerRef.current = window.setTimeout(() => {
      retryTimerRef.current = null;
      setLoad((previous) =>
        previous.src === src && previous.attempt === current.attempt
          ? { src, attempt: nextAttempt, phase: "loading" }
          : previous,
      );
    }, delay);
  }, [clearRetryTimer, src]);

  useEffect(() => {
    clearRetryTimer();
    setLoad((previous) =>
      previous.src === src ? previous : { src, attempt: 0, phase: "loading" },
    );
    return clearRetryTimer;
  }, [clearRetryTimer, src]);

  useLayoutEffect(() => {
    const cachedPhase = imageLoadPhaseFromElement(imgRef.current);
    if (cachedPhase === "ready") {
      clearRetryTimer();
      setLoad((previous) =>
        previous.src === src ? { ...previous, phase: "ready" } : previous,
      );
    } else if (cachedPhase === "error") {
      scheduleRetry();
    }
  }, [clearRetryTimer, requestSrc, scheduleRetry, src]);

  if (activeLoad.phase === "error") {
    return <MediaLoadFallback label="图片预览不可用" />;
  }

  return (
    <img
      ref={imgRef}
      src={requestSrc}
      alt=""
      loading="eager"
      draggable={false}
      data-canvas-node-image="true"
      data-ready={activeLoad.phase === "ready" ? "true" : "false"}
      className="block size-full object-contain"
      onLoad={() => {
        clearRetryTimer();
        setLoad((previous) =>
          previous.src === src ? { ...previous, phase: "ready" } : previous,
        );
      }}
      onError={scheduleRetry}
    />
  );
}

const TTS_WAVEFORM_BARS = 88;

function ttsWaveformScale(seed: string, index: number) {
  const unit = seed.charCodeAt(index % Math.max(seed.length, 1)) || 17;
  return 0.14 + ((unit * (index + 3)) % 86) / 100;
}

function formatClock(seconds: number | null) {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) {
    return "00:00";
  }
  const total = Math.floor(seconds);
  const minutes = Math.floor(total / 60);
  return `${String(minutes).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

function parseProgressPercent(message?: string | null) {
  const match = String(message || "").match(/(\d{1,3})\s*%/);
  if (!match) return null;
  return Math.max(0, Math.min(100, Number(match[1])));
}

function TtsProgressPlate({ message }: { message?: string | null }) {
  const parsed = parseProgressPercent(message);
  const [fallback, setFallback] = useState(8);

  useEffect(() => {
    if (parsed != null) return;
    setFallback(8);
    const started = Date.now();
    const timer = window.setInterval(() => {
      const t = (Date.now() - started) / 16000;
      setFallback(Math.round(8 + 74 * (1 - Math.exp(-t * 2.1))));
    }, 180);
    return () => window.clearInterval(timer);
  }, [parsed]);

  const percent = parsed ?? fallback;

  return (
    <div
      className="relative size-full overflow-hidden bg-card"
      role="status"
      aria-label={`配音生成中 ${percent}%`}
    >
      <span className="absolute inset-0 flex items-center justify-center text-[22px] font-medium tabular-nums tracking-tight text-foreground">
        {percent}%
      </span>
      <span className="tts-progress-wave pointer-events-none absolute inset-x-0 bottom-0 h-[42%] text-primary/15">
        <svg
          viewBox="0 0 400 80"
          preserveAspectRatio="none"
          className="absolute inset-0 size-full"
          aria-hidden
        >
          <path
            d="M0 48 C 50 18 80 70 130 42 C 180 16 210 68 260 40 C 310 14 340 62 400 36 V 80 H 0 Z"
            fill="currentColor"
          />
        </svg>
      </span>
    </div>
  );
}

function TtsEmptyPlate({ onUpload }: { onUpload?: (file: File) => void }) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  return (
    <div className="node-empty-surface flex size-full flex-col items-center justify-center gap-2.5 text-muted-foreground">
      <AudioLines className="size-7 opacity-45" strokeWidth={1.4} />
      <span className="text-[11px] leading-[1.3]">尝试上传或生成音频</span>
      {onUpload && (
        <>
          <input
            ref={inputRef}
            type="file"
            accept="audio/mpeg,audio/wav,audio/mp4,.mp3,.wav,.m4a"
            className="sr-only"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) onUpload(file);
              event.target.value = "";
            }}
          />
          <button
            type="button"
            data-no-drag
            aria-label="上传音频"
            className="flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-[11px] font-medium leading-none text-primary-foreground transition hover:bg-primary/90 active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 focus-visible:ring-offset-2 focus-visible:ring-offset-background"
            onClick={(event) => {
              event.stopPropagation();
              inputRef.current?.click();
            }}
            onPointerDown={(event) => event.stopPropagation()}
          >
            <Upload className="size-3.5" strokeWidth={2} />
            上传音频
          </button>
        </>
      )}
    </div>
  );
}

function TtsFailurePlate({ message }: { message?: string | null }) {
  return (
    <div
      className="node-empty-surface flex size-full flex-col items-center justify-center gap-1.5 text-destructive"
      role="alert"
      aria-label="配音生成失败"
    >
      <X className="size-6 opacity-80" strokeWidth={1.7} />
      <span className="text-[11px] font-medium leading-[1.3]">配音生成失败</span>
      {message && (
        <span className="max-w-[88%] truncate text-[10px] leading-[1.3] text-destructive/75">
          {message}
        </span>
      )}
    </div>
  );
}

/** Dark audio plate: centered waveform, playhead, clock, corner play. */
function VoiceWavePlayer({ src }: { src: string }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const seekTrackRef = useRef<HTMLElement | null>(null);
  const playheadRef = useRef<HTMLSpanElement | null>(null);
  const draggingRef = useRef(false);
  const animationFrameRef = useRef<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState<number | null>(null);
  const [currentTime, setCurrentTime] = useState(0);
  const played =
    duration && duration > 0 ? Math.min(1, currentTime / duration) : 0;

  useEffect(() => {
    const el = audioRef.current;
    if (!el) return;
    const onEnded = () => {
      setPlaying(false);
      setCurrentTime(el.duration || 0);
    };
    el.addEventListener("ended", onEnded);
    return () => el.removeEventListener("ended", onEnded);
  }, []);

  useEffect(() => {
    if (!playing) {
      if (animationFrameRef.current != null) {
        cancelAnimationFrame(animationFrameRef.current);
        animationFrameRef.current = null;
      }
      return;
    }
    const updateFrame = () => {
      const el = audioRef.current;
      if (el && !draggingRef.current && playheadRef.current && el.duration) {
        playheadRef.current.style.left = `${Math.min(1, el.currentTime / el.duration) * 100}%`;
      }
      animationFrameRef.current = requestAnimationFrame(updateFrame);
    };
    animationFrameRef.current = requestAnimationFrame(updateFrame);
    return () => {
      if (animationFrameRef.current != null) {
        cancelAnimationFrame(animationFrameRef.current);
        animationFrameRef.current = null;
      }
    };
  }, [playing]);

  function toggle() {
    const el = audioRef.current;
    if (!el) return;
    if (playing) {
      el.pause();
      setPlaying(false);
      return;
    }
    void el.play().catch(() => setPlaying(false));
    setPlaying(true);
  }

  function seekAtClientX(clientX: number) {
    const el = audioRef.current;
    const track = seekTrackRef.current;
    if (!el || !track || !Number.isFinite(el.duration) || el.duration <= 0) return;
    const rect = track.getBoundingClientRect();
    const ratio = Math.min(
      1,
      Math.max(0, (clientX - rect.left) / Math.max(rect.width, 1)),
    );
    const nextTime = ratio * el.duration;
    el.currentTime = nextTime;
    setCurrentTime(nextTime);
  }

  function seek(event: React.PointerEvent<HTMLElement>) {
    draggingRef.current = true;
    event.currentTarget.setPointerCapture?.(event.pointerId);
    seekAtClientX(event.clientX);
  }

  function moveSeek(event: React.PointerEvent<HTMLElement>) {
    if (draggingRef.current) seekAtClientX(event.clientX);
  }

  function endSeek(event: React.PointerEvent<HTMLElement>) {
    draggingRef.current = false;
    if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  }

  function handleSeekKeyDown(event: React.KeyboardEvent<HTMLElement>) {
    const el = audioRef.current;
    if (!el || !Number.isFinite(el.duration) || el.duration <= 0) return;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      const direction = event.key === "ArrowRight" ? 1 : -1;
      const step = event.shiftKey ? 10 : 5;
      const nextTime = Math.min(
        el.duration,
        Math.max(0, el.currentTime + direction * step),
      );
      el.currentTime = nextTime;
      setCurrentTime(nextTime);
    }
  }

  return (
    <div className="relative size-full overflow-hidden rounded-lg bg-card p-2.5">
      <audio
        ref={audioRef}
        src={src}
        preload="metadata"
        onLoadedMetadata={(event) => {
          setDuration(event.currentTarget.duration);
          setCurrentTime(event.currentTarget.currentTime);
        }}
        onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)}
        onEnded={() => setPlaying(false)}
      />
      <div
        data-no-drag
        className="absolute inset-x-3 top-2.5 bottom-9 z-[1] flex items-center rounded-md bg-foreground/[0.035]"
      >
        <span
          ref={seekTrackRef}
          role="slider"
          tabIndex={0}
          aria-label="调整配音播放位置"
          aria-valuemin={0}
          aria-valuemax={duration ?? 0}
          aria-valuenow={currentTime}
          aria-valuetext={`${formatClock(currentTime)} / ${formatClock(duration)}`}
          data-no-drag
          className="relative flex h-[72%] w-full cursor-pointer items-center gap-px"
          onPointerDown={(event) => {
            event.stopPropagation();
            seek(event);
          }}
          onPointerMove={moveSeek}
          onPointerUp={endSeek}
          onPointerCancel={endSeek}
          onKeyDown={handleSeekKeyDown}
        >
          {Array.from({ length: TTS_WAVEFORM_BARS }, (_, index) => {
            const scale = ttsWaveformScale(src, index);
            const past = index / TTS_WAVEFORM_BARS <= played;
            return (
              <span
                key={index}
                className={`tts-wave-bar min-w-0 flex-1 rounded-full ${past ? "bg-primary/85" : "bg-foreground/15"}`}
                style={{
                  height: `${Math.round(scale * 92)}%`,
                  opacity: past ? 0.92 : 0.72,
                }}
              />
            );
          })}
          <span
            ref={playheadRef}
            className="pointer-events-none absolute top-0 bottom-0 w-px bg-primary"
            style={{ left: `${played * 100}%` }}
          />
        </span>
      </div>
      <div className="absolute inset-x-3 bottom-1.5 z-[2] flex items-center justify-between">
        <time
          dateTime={`PT${Math.floor(currentTime)}S`}
          className="text-[10px] tabular-nums tracking-tight text-muted-foreground"
        >
          {formatClock(currentTime)} / {formatClock(duration)}
        </time>
        <button
          type="button"
          data-no-drag
          aria-label={playing ? "暂停配音" : "播放配音"}
          onClick={(event) => {
            event.stopPropagation();
            toggle();
          }}
          onPointerDown={(event) => event.stopPropagation()}
          className="flex size-7 items-center justify-center rounded-md text-foreground transition hover:bg-foreground/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
        >
          {playing ? (
            <Pause className="size-3.5 fill-current" />
          ) : (
            <Play className="size-3.5 translate-x-px fill-current" />
          )}
        </button>
      </div>
    </div>
  );
}

/** Compact free-node card: config lives in the FreeNodeInspector popover below.
 *  Timeline nodes are an exception: the filmstrip editor is the card body. */
export function FreeNodeCard({
  node,
  readOnly = false,
  selected,
  marqueeSelected,
  wireHighlight,
  onSelect,
  onDragStart,
  onDelete,
  onWireStart,
  onMeasure,
  onPreview,
  onRename,
  onContentChange,
  onUploadAudio,
  onResize,
  timelineClipCount,
  onOpenTimelineEditor,
}: {
  node: FreeNode;
  readOnly?: boolean;
  selected: boolean;
  /** Captured by the canvas marquee (batch selection) — outer outline marker. */
  marqueeSelected?: boolean;
  /** Live wire-drag target feedback from another node's output port. */
  wireHighlight?: "valid" | "invalid" | null;
  onSelect: () => void;
  onDragStart: (e: React.PointerEvent) => void;
  onDelete: () => void;
  /** Drag from the right output port to wire this node as upstream. */
  onWireStart?: (e: React.PointerEvent, id: string) => void;
  /** Report rendered height so the inspector can anchor below the card. */
  onMeasure?: (height: number) => void;
  /** Open a full-screen preview of the node's media. */
  onPreview?: () => void;
  /** Persist a custom node title (e.g. role / card name). */
  onRename: (title: string) => void;
  /** Persist direct edits to a text node's content. */
  onContentChange?: (content: string) => void;
  /** Upload a local audio file into this TTS node. */
  onUploadAudio?: (file: File) => void;
  /** Persist user-resized card metrics (text nodes). */
  onResize?: (size: { width: number; height: number }) => void;
  /** Number of wired clips, shown in the compact canvas entry card. */
  timelineClipCount?: number;
  onOpenTimelineEditor?: () => void;
}) {
  const cardRef = useRef<HTMLDivElement>(null);
  const [videoMetadata, setVideoMetadata] = useState<{
    src: string;
    duration: number;
  } | null>(null);
  const [retainedPreview, setRetainedPreview] = useState<{
    nodeId: string;
    url: string;
    kind: FreeNode["previewKind"];
  } | null>(() =>
    node.previewUrl
      ? { nodeId: node.id, url: node.previewUrl, kind: node.previewKind }
      : null,
  );
  const [liveSize, setLiveSize] = useState<{
    width: number;
    height: number;
  } | null>(null);
  const [editingText, setEditingText] = useState(false);
  const [textDraft, setTextDraft] = useState("");
  const resizeSession = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    originW: number;
    originH: number;
  } | null>(null);

  useEffect(() => {
    const el = cardRef.current;
    if (!el || !onMeasure) return;
    const ro = new ResizeObserver(() => onMeasure(el.offsetHeight));
    ro.observe(el);
    onMeasure(el.offsetHeight);
    return () => ro.disconnect();
  }, [onMeasure, node.width, node.height, liveSize?.width, liveSize?.height]);

  useEffect(() => {
    // Drop ephemeral drag size once the graph has absorbed the commit.
    setLiveSize(null);
  }, [node.width, node.height]);

  useEffect(() => {
    if (!editingText) return;
    setTextDraft(node.content ?? node.prompt ?? "");
  }, [editingText, node.content, node.prompt]);

  const commitTextEdit = useCallback(() => {
    if (!editingText) return;
    setEditingText(false);
    onContentChange?.(textDraft);
  }, [editingText, onContentChange, textDraft]);

  useEffect(() => {
    if (node.previewUrl) {
      setRetainedPreview({
        nodeId: node.id,
        url: node.previewUrl,
        kind: node.previewKind,
      });
      return;
    }
    if (node.status !== "success") setRetainedPreview(null);
  }, [node.id, node.previewKind, node.previewUrl, node.status]);

  const rawPreviewUrl =
    node.previewUrl ||
    (node.status === "success" && retainedPreview?.nodeId === node.id
      ? retainedPreview.url
      : null);
  // Keep the render boundary safe even when a live node patch bypasses graph
  // hydration and still contains a durable s3:// storage reference.
  const previewUrl = browserMediaUrl(rawPreviewUrl);
  const previewKind =
    node.previewKind ||
    (retainedPreview?.nodeId === node.id ? retainedPreview.kind : null);

  const icon =
    node.kind === "gen_image" || node.kind === "image_asset" ? (
      <ImageIcon className="size-3" />
    ) : node.kind === "gen_video" ||
      node.kind === "video_asset" ||
      node.kind === "publish_video" ? (
      <Film className="size-3" />
    ) : node.kind === "tts" || node.kind === "bgm" ? (
      <AudioLines className="size-3" />
    ) : node.kind === "text" || node.kind === "subtitle" ? (
      <FileText className="size-3" />
    ) : node.kind === "media_qa" ? (
      <CheckCircle2 className="size-3" />
    ) : node.kind === "variant_experiment" ? (
      <GitBranch className="size-3" />
    ) : node.kind === "timeline" ? (
      <Clapperboard className="size-3" />
    ) : ["remove_background", "outpaint", "upscale", "inpaint"].includes(
        node.kind,
      ) ? (
      <ImageIcon className="size-3" />
    ) : node.taskName ? (
      (() => {
        const TaskIcon =
          TASK_ICONS[node.taskName] ||
          TASK_ICONS[node.taskName.split(".")[0]] ||
          Bot;
        return <TaskIcon className="size-3" />;
      })()
    ) : (
      <Bot className="size-3" />
    );
  const isTask = node.kind === "task";
  const isTimeline = node.kind === "timeline";
  const isText = node.kind === "text";
  const isTts = node.kind === "tts";
  const isDocument = isDocumentNodeKind(node.kind);
  const isAsset = isMediaAssetNode(node.kind);
  const cardWidth = liveSize?.width ?? freeNodeWidth(node);
  const cardHeight = isText
    ? (liveSize?.height ?? freeNodeHeight(node))
    : isTts
      ? freeNodeHeight(node)
    : undefined;
  const actualVideoDuration =
    videoMetadata && videoMetadata.src === previewUrl
      ? videoMetadata.duration
      : null;
  const videoDurationLabel =
    actualVideoDuration === null
      ? null
      : actualVideoDuration < 60
        ? `${Number(actualVideoDuration.toFixed(1))}s`
        : `${Math.floor(actualVideoDuration / 60)}:${String(
            Math.round(actualVideoDuration) % 60,
          ).padStart(2, "0")}`;
  const emptyState = nodeEmptyState(node.kind);
  const EmptyStateIcon = emptyState.Icon;
  const hasAudioPreview =
    Boolean(previewUrl) && previewKind === "audio" && isTts;
  const ttsDarkPlate = isTts && (hasAudioPreview || node.status === "running");
  const isMediaFrame =
    !isTask &&
    !isTimeline &&
    !isText &&
    !isDocument &&
    node.kind !== "bgm" &&
    node.kind !== "subtitle" &&
    (node.kind !== "tts" || ttsDarkPlate);
  const hasMediaPreview =
    Boolean(previewUrl) && !isTimeline && (previewKind !== "audio" || hasAudioPreview);
  const overlayChrome = hasMediaPreview || ttsDarkPlate;
  const imagePreviewHasDedicatedHeader =
    Boolean(previewUrl) && previewKind === "image";
  const headerOverMedia = overlayChrome && !imagePreviewHasDedicatedHeader;
  const runState =
    node.status === "running" ||
    node.status === "success" ||
    node.status === "failed"
      ? node.status
      : undefined;
  const showSuccessMark =
    node.status === "success" &&
    Boolean(previewUrl || isTask || (isDocument && node.content));

  return (
    <div
      ref={cardRef}
      data-free-node={node.id}
      role="group"
      tabIndex={0}
      aria-label={
        isAsset
          ? `${node.title}素材节点，可连接到下游`
          : isTimeline
            ? `${node.title}节点，点击选择并配置`
            : `${node.title}节点，按 Enter 打开配置`
      }
      className={cn(
        // Outer shell stays overflow-visible so connection ports can sit outside
        // the plate. The border + media clip live on the inner plate below —
        // otherwise full-bleed previews square off the rounded border.
        "group/node absolute overflow-visible transition duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50",
        isMediaFrame && !isTts && "aspect-[3/4]",
        !isMediaFrame && !isTask && !isTimeline && !isText && !isTts && "aspect-[3/4]",
        isTimeline && "min-h-0",
        isText && "min-h-0",
        selected && "z-10",
        marqueeSelected && !selected && "z-10",
        wireHighlight === "valid" && "z-20",
        wireHighlight === "invalid" && "z-20",
      )}
      style={{
        left: node.x,
        top: node.y,
        width: cardWidth,
        ...(cardHeight != null ? { height: cardHeight } : null),
      }}
      onClick={(e) => {
        e.stopPropagation();
        onSelect();
      }}
      onKeyDown={(event) => {
        if (event.target !== event.currentTarget) return;
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        event.stopPropagation();
        onSelect();
      }}
    >
      {/* Connection anchors stay quiet until the node is active. */}
      {!readOnly && !isAsset && (
        <div
          data-port="in"
          className="pointer-events-none absolute left-0 top-1/2 z-30 flex size-6 -translate-x-1/2 -translate-y-1/2 items-center justify-center"
          aria-hidden
        >
          <span
            className={cn(
              "flex size-2.5 items-center justify-center rounded-full border border-border bg-card text-muted-foreground shadow-sm transition-all duration-150 group-hover/node:size-6",
              selected && "size-6 border-primary/60 text-primary",
            )}
          >
            <Plus
              className={cn(
                "size-3 opacity-0 transition-opacity group-hover/node:opacity-100",
                selected && "opacity-100",
              )}
              strokeWidth={1.8}
            />
          </span>
        </div>
      )}
      {!readOnly && (onWireStart || isTask) && (
        <button
          type="button"
          data-port="out"
          title={onWireStart ? "拖出连线" : "打开节点配置"}
          aria-label={onWireStart ? "从该节点拖出连线" : "打开节点配置"}
          className="group/port absolute right-0 top-1/2 z-30 flex size-6 translate-x-1/2 -translate-y-1/2 cursor-crosshair items-center justify-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50"
          onPointerDown={(e) => {
            e.stopPropagation();
            e.preventDefault();
            if (onWireStart) onWireStart(e, node.id);
            else onSelect();
          }}
        >
          <span
            className={cn(
              "flex size-2.5 items-center justify-center rounded-full border border-border bg-card text-muted-foreground shadow-sm transition-all duration-150 group-hover/node:size-6 group-hover/node:border-primary/70 group-hover/node:text-primary group-hover/port:bg-primary group-hover/port:text-primary-foreground",
              selected && "size-6 border-primary/70 text-primary",
            )}
          >
            <Plus
              className={cn(
                "size-3 opacity-0 transition-opacity group-hover/node:opacity-100 group-hover/port:opacity-100",
                selected && "opacity-100",
              )}
              strokeWidth={1.8}
            />
          </span>
        </button>
      )}

      {/*
        Inner plate owns border + overflow clip. Media previews fill this box and
        must be clipped to rounded corners so they never square-off the border.
      */}
      <div
        data-selected={selected ? "true" : "false"}
        data-run={runState}
        className={cn(
          "glass-node relative flex size-full min-h-0 flex-col overflow-hidden rounded-xl",
          isMediaFrame && "glass-node-media",
          isTimeline && "rounded-md",
          // Running/failed borders are owned by .glass-node[data-run=*].
          // Success stays neutral and is communicated by the check mark.
          selected
            ? "border border-primary/60"
            : "border border-border hover:border-primary/35",
          marqueeSelected &&
            !selected &&
            "outline-2 outline-offset-2 outline-primary/70",
          wireHighlight === "valid" &&
            "border-primary/70 ring-2 ring-primary/40",
          wireHighlight === "invalid" &&
            "border-destructive/70 ring-2 ring-destructive/40",
        )}
      >
        {/* Images keep chrome outside the artwork; video/TTS use an overlay. */}
        <div
          className={cn(
            "flex shrink-0 cursor-grab items-center gap-1.5 active:cursor-grabbing",
            ttsDarkPlate
              ? "absolute inset-x-0 top-0 z-20 px-2.5 py-2 text-foreground"
              : headerOverMedia
              ? "media-title-chrome absolute inset-x-0 top-0 z-20 px-2.5 py-2"
              : "px-2.5 pb-1.5 pt-2",
          )}
          onPointerDown={(e) => {
            if (isNodeControlTarget(e.target)) return;
            e.stopPropagation();
            onDragStart(e);
          }}
        >
          <span
            className={cn(
              "flex size-4 shrink-0 items-center justify-center",
              ttsDarkPlate
                ? "text-primary"
                : headerOverMedia
                  ? "opacity-95"
                  : "text-primary/85",
            )}
          >
            {icon}
          </span>
          <span className="min-w-0 flex-1">
            <span
              className={cn(
                "block truncate text-[11px] font-medium tracking-tight",
              )}
            >
              {readOnly ? (
                node.title
              ) : (
                <InlineTitle value={node.title} onRename={onRename} />
              )}
            </span>
            {isTask && node.subtitle && (
              <span
                className={cn(
                  "block truncate text-[10px]",
                  headerOverMedia
                    ? "text-[color:var(--chrome-on-media-muted)]"
                    : "text-[color:var(--node-muted-foreground)]",
                )}
              >
                {node.subtitle}
              </span>
            )}
          </span>
          {!readOnly && (
            <button
              type="button"
              data-no-drag
              title="删除节点"
              aria-label="删除节点"
              className={cn(
                "flex size-5 shrink-0 items-center justify-center rounded-md opacity-0 transition focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 group-hover/node:opacity-100",
                isTts
                  ? "text-muted-foreground hover:bg-foreground/10 hover:text-destructive"
                  : headerOverMedia
                    ? "text-white/70 hover:bg-black/25 hover:text-white hover:opacity-100"
                    : "text-muted-foreground hover:bg-[var(--hover-fill)] hover:text-destructive",
                selected && "opacity-100",
              )}
              onClick={(e) => {
                e.stopPropagation();
                onDelete();
              }}
              onPointerDown={(e) => e.stopPropagation()}
            >
              <X className="size-3" />
            </button>
          )}
        </div>

        {/* Body — media fills the plate; chrome stays thin */}
        <div
          className={cn(
            "min-h-0 flex-1",
            isTimeline
              ? "px-2 pb-2 pt-0.5"
              : overlayChrome || (editingText && isText)
                ? // Full-bleed; plate overflow-hidden keeps corners under the border
                  "min-h-0 overflow-hidden p-0"
                : "px-1.5 pb-1.5 pt-0.5",
          )}
          onPointerDown={(e) => {
            if (isNodeControlTarget(e.target)) return;
            e.stopPropagation();
            if (!readOnly) onDragStart(e);
          }}
        >
          {isTimeline ? (
            <div
              className="relative"
              onPointerDown={(e) => {
                // Keep trim/playhead interactions off the canvas marquee / pan path.
                e.stopPropagation();
                onSelect();
              }}
              onClick={(e) => {
                e.stopPropagation();
                onSelect();
              }}
              onWheel={(e) => {
                // Timeline owns horizontal pan/zoom; never bubble to canvas pan.
                e.stopPropagation();
              }}
            >
              {node.status === "running" && (
                <div className="absolute inset-0 z-20 flex flex-col items-center justify-center gap-2 rounded-xl bg-[var(--scrim)] backdrop-blur-[2px]">
                  <DotMatrixLoader
                    size={5}
                    className="text-[color:var(--warning)]"
                  />
                  <span className="text-[11px] text-foreground">
                    {emptyState.running}
                  </span>
                </div>
              )}
              {node.status === "failed" && node.message && (
                <p className="mb-2 rounded-md border border-destructive/35 bg-destructive/10 px-2 py-1 text-[10px] text-destructive">
                  {node.message}
                </p>
              )}
              <div className="flex min-h-40 flex-col items-center justify-center gap-2 rounded-lg bg-muted/40 px-4 text-center">
                <Film className="size-8 text-primary/75" />
                <p className="text-sm font-semibold">剪辑成片</p>
                <p className="text-[11px] text-muted-foreground">
                  {timelineClipCount ? `${timelineClipCount} 个视频片段已连接` : "连接视频片段后开始剪辑"}
                </p>
                <button
                  type="button"
                  data-no-drag
                  onClick={(event) => {
                    event.stopPropagation();
                    onOpenTimelineEditor?.();
                  }}
                  className="mt-2 rounded-full bg-primary px-3.5 py-1.5 text-[11px] font-medium text-primary-foreground transition hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50"
                >
                  打开剪辑
                </button>
              </div>
            </div>
          ) : isTask && !previewUrl ? (
            /* Agent task node without media: status message body */
            <div
              className={cn(
                "node-empty-surface flex size-full flex-col items-center justify-center gap-1.5 rounded-lg text-center",
                node.status === "failed"
                  ? "text-destructive"
                  : node.status === "success"
                    ? "text-[color:var(--success)]"
                    : "text-[color:var(--node-muted-foreground)]",
              )}
            >
              {node.status === "running" ? (
                <DotMatrixLoader
                  size={4}
                  className="text-[color:var(--warning)]"
                />
              ) : node.status === "success" ? (
                <CheckCircle2 className="size-4" />
              ) : node.status === "failed" ? (
                <X className="size-4" />
              ) : (
                <Bot className="size-4 opacity-35" />
              )}
              <span className="line-clamp-2 px-2 text-[11px] leading-snug">
                {node.message ||
                  (node.status === "running"
                    ? "执行中…"
                    : node.status === "success"
                      ? "已完成"
                      : node.status === "failed"
                        ? "执行失败"
                        : "等待执行")}
              </span>
            </div>
          ) : isDocument ? (
            <div className="node-empty-surface flex size-full min-h-0 flex-col overflow-hidden rounded-lg p-2.5">
              <div className="mb-1.5 flex items-center gap-1.5 text-[10px] text-[color:var(--node-muted-foreground)]">
                {node.status === "running" ? (
                  <DotMatrixLoader
                    size={3}
                    className="text-[color:var(--warning)]"
                  />
                ) : showSuccessMark ? (
                  <CheckCircle2 className="size-3 text-[color:var(--success)]" />
                ) : (
                  <EmptyStateIcon className="size-3 opacity-50" />
                )}
                <span>
                  {node.status === "running"
                    ? emptyState.running
                    : node.status === "failed"
                      ? emptyState.failed
                      : showSuccessMark
                        ? "结构化产物已就绪"
                        : emptyState.idle}
                </span>
              </div>
              <p className="line-clamp-[9] whitespace-pre-wrap text-[11px] leading-relaxed text-[color:var(--node-foreground)]">
                {node.content || node.message || "连接上游并运行节点"}
              </p>
            </div>
          ) : isTts && node.status === "running" ? (
            <TtsProgressPlate message={node.message} />
          ) : isTts && node.status === "failed" ? (
            <TtsFailurePlate message={node.message} />
          ) : previewUrl ? (
            previewKind === "audio" ? (
              <VoiceWavePlayer src={previewUrl} />
            ) : (
              <div
                className="group media-void relative block size-full overflow-hidden"
                onPointerDown={(e) => {
                  if (isNodeControlTarget(e.target)) return;
                  e.stopPropagation();
                  onDragStart(e);
                }}
              >
                {previewKind === "video" ? (
                  <NodeVideoPreview
                    src={previewUrl}
                    onDuration={(duration) => {
                      if (!Number.isFinite(duration) || duration <= 0) {
                        setVideoMetadata(null);
                        return;
                      }
                      setVideoMetadata({
                        src: previewUrl,
                        duration,
                      });
                    }}
                  />
                ) : (
                  <NodeImagePreview src={previewUrl} />
                )}
                {onPreview ? (
                  <button
                    type="button"
                    data-node-preview
                    data-no-drag
                    title="查看大图"
                    aria-label="查看大图"
                    className="absolute left-1/2 top-1/2 z-[2] flex size-8 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-[var(--scrim)] opacity-0 backdrop-blur-sm transition group-hover:opacity-100 focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50"
                    onClick={(e) => {
                      e.stopPropagation();
                      onPreview();
                    }}
                    onPointerDown={(e) => e.stopPropagation()}
                  >
                    <Maximize2 className="size-4 chrome-on-media" />
                  </button>
                ) : null}
                {showSuccessMark && (
                  <span
                    className="node-success-badge pointer-events-none absolute bottom-2 left-2 z-[3] flex size-5 items-center justify-center rounded-full border border-white/15 bg-[var(--scrim)] text-[color:var(--success)] backdrop-blur-sm"
                    title="已完成"
                  >
                    <CheckCircle2 className="size-3" strokeWidth={2.2} />
                  </span>
                )}
                {previewKind === "video" && videoDurationLabel && (
                  <time
                    dateTime={`PT${actualVideoDuration}S`}
                    title={`实际时长 ${videoDurationLabel}`}
                    className="pointer-events-none absolute bottom-2 right-2 z-[3] rounded-md bg-[var(--scrim)] px-1.5 py-0.5 text-[9px] tabular-nums chrome-on-media backdrop-blur-sm"
                  >
                    {videoDurationLabel}
                  </time>
                )}
              </div>
            )
          ) : node.kind === "text" ||
            (node.kind === "subtitle" && Boolean(node.content)) ? (
            /* Text and completed subtitle nodes render their readable content. */
            <div
              className={cn(
                "node-empty-surface relative size-full min-h-0 overflow-hidden",
                editingText && isText
                  ? "rounded-none border border-primary/50 ring-1 ring-primary/15"
                  : "flex items-start justify-start rounded-lg p-2.5",
              )}
              onDoubleClick={(event) => {
                if (readOnly || !isText || !onContentChange) return;
                event.preventDefault();
                event.stopPropagation();
                setTextDraft(node.content ?? node.prompt ?? "");
                setEditingText(true);
              }}
              title={isText && !readOnly ? "双击编辑文本" : undefined}
            >
              {editingText && isText ? (
                <textarea
                  data-no-drag
                  autoFocus
                  value={textDraft}
                  onChange={(event) => setTextDraft(event.target.value)}
                  onBlur={commitTextEdit}
                  onKeyDown={(event) => {
                    if (event.key === "Escape") {
                      event.preventDefault();
                      setEditingText(false);
                      return;
                    }
                    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                      event.preventDefault();
                      commitTextEdit();
                    }
                  }}
                  className="absolute inset-0 size-full resize-none border-0 bg-transparent p-2.5 text-[11px] leading-relaxed text-foreground outline-none"
                  aria-label="编辑文本节点内容"
                  onWheel={(event) => event.stopPropagation()}
                />
              ) : (
                <p
                  className={cn(
                    "w-full whitespace-pre-wrap text-[11px] leading-relaxed text-[color:var(--node-foreground)]",
                    isText
                      ? "max-h-full overflow-y-auto overscroll-contain"
                      : "line-clamp-6 overflow-hidden",
                  )}
                  onWheel={(event) => event.stopPropagation()}
                >
                  {(node.content ?? node.prompt) ||
                    (node.kind === "subtitle" ? "等待生成字幕" : "双击输入文本")}
                </p>
              )}
            </div>
          ) : (node.kind === "gen_image" ||
            node.kind === "gen_video" ||
            ["remove_background", "outpaint", "upscale", "inpaint"].includes(
              node.kind,
            )) &&
            (node.status === "running" || node.status === "failed") ? (
            <div className="node-empty-surface size-full" aria-hidden />
          ) : node.kind === "tts" ? (
            <TtsEmptyPlate onUpload={onUploadAudio} />
          ) : (
            <div
              className={cn(
                "node-empty-surface flex size-full flex-col items-center justify-center gap-2",
                node.status === "failed"
                  ? "text-destructive"
                  : "text-muted-foreground",
              )}
            >
              {node.status === "running" ? (
                <DotMatrixLoader
                  size={5}
                  className="text-[color:var(--warning)]"
                />
              ) : (
                <EmptyStateIcon
                  className="size-6 opacity-30"
                  strokeWidth={1.5}
                />
              )}
              <span className="text-[10px] tracking-wide">
                {node.status === "running"
                  ? emptyState.running
                  : node.status === "failed"
                    ? emptyState.failed
                    : emptyState.idle}
              </span>
            </div>
          )}
        </div>

        {isText && onResize && (
          <button
            type="button"
            data-no-drag
            title="拖动调整文本节点大小"
            aria-label="拖动调整文本节点大小"
            className={cn(
              "absolute bottom-0 right-0 z-40 size-8 cursor-nwse-resize bg-transparent text-muted-foreground/70 transition",
              "hover:text-foreground",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50",
              selected
                ? "opacity-100"
                : "opacity-0 group-hover/node:opacity-100",
            )}
            onPointerDown={(event) => {
              if (event.button !== 0) return;
              event.stopPropagation();
              event.preventDefault();
              const originW = cardWidth;
              const originH = cardHeight ?? FREE_TEXT_NODE_DEFAULT_H;
              resizeSession.current = {
                pointerId: event.pointerId,
                startX: event.clientX,
                startY: event.clientY,
                originW,
                originH,
              };
              event.currentTarget.setPointerCapture(event.pointerId);
            }}
            onPointerMove={(event) => {
              const session = resizeSession.current;
              if (!session || session.pointerId !== event.pointerId) return;
              event.stopPropagation();
              const nextW = clampTextNodeWidth(
                session.originW + (event.clientX - session.startX),
              );
              const nextH = clampTextNodeHeight(
                session.originH + (event.clientY - session.startY),
              );
              setLiveSize({ width: nextW, height: nextH });
            }}
            onPointerUp={(event) => {
              const session = resizeSession.current;
              if (!session || session.pointerId !== event.pointerId) return;
              event.stopPropagation();
              resizeSession.current = null;
              try {
                event.currentTarget.releasePointerCapture(event.pointerId);
              } catch {
                /* already released */
              }
              const nextW = clampTextNodeWidth(
                session.originW + (event.clientX - session.startX),
              );
              const nextH = clampTextNodeHeight(
                session.originH + (event.clientY - session.startY),
              );
              setLiveSize({ width: nextW, height: nextH });
              onResize({ width: nextW, height: nextH });
            }}
            onPointerCancel={(event) => {
              if (resizeSession.current?.pointerId === event.pointerId) {
                resizeSession.current = null;
                setLiveSize(null);
              }
            }}
          >
            <span
              aria-hidden
              className="pointer-events-none absolute bottom-2 right-2 size-[7px] rounded-br-[1px] border-b-[1.5px] border-r-[1.5px] border-current"
            />
          </button>
        )}
      </div>
    </div>
  );
}
