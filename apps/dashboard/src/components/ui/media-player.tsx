import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  type ReactNode,
  type VideoHTMLAttributes,
} from "react";
import { createPortal } from "react-dom";
import { Film, X } from "lucide-react";

import { cn } from "@/lib/utils";

export type MediaPlayerHandle = {
  video: HTMLVideoElement | null;
  play: () => Promise<void>;
  pause: () => void;
  seek: (timeSec: number) => void;
};

export type MediaPlayerProps = {
  src?: string | null;
  /** Fixed frame — prevents the native video "tiny then jump" resize. */
  aspectRatio?: "16/9" | "9/16" | "1/1" | "4/3" | "auto";
  fit?: "contain" | "cover";
  controls?: boolean;
  autoPlay?: boolean;
  muted?: boolean;
  loop?: boolean;
  playsInline?: boolean;
  preload?: "none" | "metadata" | "auto";
  /** Outer frame classes (sizing, radius, ring). */
  className?: string;
  /** Inner <video> classes. */
  mediaClassName?: string;
  empty?: ReactNode;
  poster?: string;
  onError?: () => void;
  onLoadedMetadata?: VideoHTMLAttributes<HTMLVideoElement>["onLoadedMetadata"];
  onTimeUpdate?: VideoHTMLAttributes<HTMLVideoElement>["onTimeUpdate"];
  onPlay?: VideoHTMLAttributes<HTMLVideoElement>["onPlay"];
  onPause?: VideoHTMLAttributes<HTMLVideoElement>["onPause"];
  onClick?: VideoHTMLAttributes<HTMLVideoElement>["onClick"];
  "aria-label"?: string;
};

const ASPECT_CLASS: Record<
  Exclude<NonNullable<MediaPlayerProps["aspectRatio"]>, "auto">,
  string
> = {
  "16/9": "aspect-video",
  "9/16": "aspect-[9/16]",
  "1/1": "aspect-square",
  "4/3": "aspect-[4/3]",
};

/**
 * Shared video surface used across canvas, lightbox, assets, and timeline.
 *
 * Always paints a fixed frame first, then fills it with object-fit so native
 * metadata load never causes a sudden size jump.
 */
export const MediaPlayer = forwardRef<MediaPlayerHandle, MediaPlayerProps>(
  function MediaPlayer(
    {
      src,
      aspectRatio = "16/9",
      fit = "contain",
      controls = false,
      autoPlay = false,
      muted = false,
      loop = false,
      playsInline = true,
      preload = "metadata",
      className,
      mediaClassName,
      empty,
      poster,
      onError,
      onLoadedMetadata,
      onTimeUpdate,
      onPlay,
      onPause,
      onClick,
      "aria-label": ariaLabel,
    },
    ref,
  ) {
    const videoRef = useRef<HTMLVideoElement>(null);

    useImperativeHandle(
      ref,
      () => ({
        get video() {
          return videoRef.current;
        },
        play: async () => {
          const video = videoRef.current;
          if (!video) return;
          await video.play();
        },
        pause: () => {
          videoRef.current?.pause();
        },
        seek: (timeSec: number) => {
          const video = videoRef.current;
          if (!video || !Number.isFinite(timeSec)) return;
          video.currentTime = Math.max(0, timeSec);
        },
      }),
      [],
    );

    // Keep muted in sync when the prop flips (browsers ignore attribute updates
    // after the element is live).
    useEffect(() => {
      const video = videoRef.current;
      if (video) video.muted = muted;
    }, [muted, src]);

    const aspectClass =
      aspectRatio === "auto" ? null : ASPECT_CLASS[aspectRatio];

    return (
      <div
        data-media-player
        className={cn(
          "relative w-full overflow-hidden bg-black",
          aspectClass,
          // When aspect is auto (lightbox max-box), still reserve space via min size.
          aspectRatio === "auto" && "min-h-[12rem]",
          className,
        )}
        aria-label={ariaLabel}
      >
        {src ? (
          <video
            ref={videoRef}
            src={src}
            controls={controls}
            autoPlay={autoPlay}
            muted={muted}
            loop={loop}
            playsInline={playsInline}
            preload={preload}
            poster={poster}
            className={cn(
              // Absolute fill inside the fixed frame — no intrinsic size flash.
              "absolute inset-0 size-full",
              fit === "cover" ? "object-cover" : "object-contain",
              mediaClassName,
            )}
            onError={onError}
            onLoadedMetadata={onLoadedMetadata}
            onTimeUpdate={onTimeUpdate}
            onPlay={onPlay}
            onPause={onPause}
            onClick={onClick}
          />
        ) : (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-muted-foreground">
            {empty ?? (
              <>
                <Film className="size-6 opacity-50" aria-hidden />
                <span className="text-[11px]">暂无视频</span>
              </>
            )}
          </div>
        )}
      </div>
    );
  },
);

export type MediaLightboxProps = {
  url: string;
  kind: "video" | "image";
  title?: string;
  onClose: () => void;
  /** Optional toolbar trailing actions (download, open project, …). */
  actions?: ReactNode;
};

/**
 * Full-screen media preview. Video always sits in a stable 16:9 stage so it
 * never pops from a tiny native size to full resolution.
 */
export function MediaLightbox({
  url,
  kind,
  title,
  onClose,
  actions,
}: MediaLightboxProps) {
  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey, true);
    };
  }, [onClose]);

  const node = (
    <div
      className="fixed inset-0 z-[200] flex flex-col bg-black/90 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label={title || (kind === "video" ? "视频预览" : "图片预览")}
    >
      <button
        type="button"
        className="absolute inset-0 cursor-default"
        aria-label="关闭预览"
        onClick={onClose}
      />
      <div className="relative z-10 flex shrink-0 items-center justify-between gap-3 px-4 py-3">
        <p className="min-w-0 truncate text-sm text-white/90">{title}</p>
        <div className="flex shrink-0 items-center gap-2">
          {actions}
          <span className="hidden text-[11px] text-white/40 sm:inline">
            Esc 或点击空白关闭
          </span>
          <button
            type="button"
            className="flex size-9 items-center justify-center rounded-full bg-white/10 text-white transition hover:bg-white/20"
            onClick={(event) => {
              event.stopPropagation();
              onClose();
            }}
            aria-label="关闭"
          >
            <X className="size-4" />
          </button>
        </div>
      </div>
      <div
        className="relative z-10 flex min-h-0 flex-1 items-center justify-center p-4"
        onClick={(event) => event.stopPropagation()}
      >
        {kind === "video" ? (
          <MediaPlayer
            src={url}
            aspectRatio="16/9"
            fit="contain"
            controls
            autoPlay
            muted={false}
            preload="auto"
            className="pointer-events-auto w-full max-w-5xl rounded-lg shadow-2xl ring-1 ring-white/10"
            aria-label={title || "视频预览"}
          />
        ) : (
          <img
            src={url}
            alt={title || ""}
            className="pointer-events-auto max-h-[calc(100vh-7rem)] max-w-full rounded-lg object-contain shadow-2xl"
            draggable={false}
          />
        )}
      </div>
    </div>
  );

  if (typeof document === "undefined") return node;
  return createPortal(node, document.body);
}
