import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
  type ImgHTMLAttributes,
  type MouseEvent,
  type ReactNode,
  type VideoHTMLAttributes,
} from "react";
import { createPortal } from "react-dom";
import { Download, Film, ImageOff, Loader2, X } from "lucide-react";

import { cn } from "@/lib/utils";

/** Strip path-unsafe characters for a local download filename. */
export function safeDownloadBasename(value: string | undefined | null): string {
  const cleaned = String(value || "")
    .replace(/[\\/:*?"<>|]+/g, "-")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned || "media";
}

/**
 * Guess a download filename from kind + optional title/url.
 * Prefer an explicit title, then the URL path basename, then a kind default.
 */
export function mediaDownloadFilename(
  kind: "video" | "image",
  opts?: { title?: string | null; url?: string | null },
): string {
  const defaultExt = kind === "video" ? "mp4" : "png";
  const fromTitle = String(opts?.title || "").trim();
  if (fromTitle) {
    const hasExt = /\.[a-z0-9]{2,5}$/i.test(fromTitle);
    return safeDownloadBasename(hasExt ? fromTitle : `${fromTitle}.${defaultExt}`);
  }
  const raw = String(opts?.url || "").split("?")[0] || "";
  const base = raw.split("/").pop() || "";
  if (base && /\.[a-z0-9]{2,5}$/i.test(base) && !base.includes("%")) {
    return safeDownloadBasename(decodeURIComponent(base));
  }
  return kind === "video" ? "video.mp4" : "image.png";
}

/**
 * Prefer same-origin API download mode so the backend streams with
 * Content-Disposition: attachment (no CDN 302 that opens a media tab).
 */
export function mediaDownloadRequestUrl(
  url: string,
  filename: string,
): string {
  const raw = String(url || "").trim();
  if (!raw || raw.startsWith("blob:") || raw.startsWith("data:")) {
    return raw;
  }
  try {
    const origin =
      typeof window !== "undefined" && window.location?.origin
        ? window.location.origin
        : "http://localhost";
    const resolved = new URL(raw, origin);
    const sameOrigin =
      typeof window === "undefined" ||
      !window.location?.origin ||
      resolved.origin === window.location.origin;
    const isApi = resolved.pathname.startsWith("/api/");
    if (sameOrigin && isApi) {
      resolved.searchParams.set("download", "1");
      if (filename) {
        resolved.searchParams.set("filename", filename);
      }
      // Keep relative form so Vite proxy / cookie auth stay on this host.
      return `${resolved.pathname}${resolved.search}${resolved.hash}`;
    }
    // Absolute cross-origin URLs stay as-is; caller still blob-downloads them.
    return resolved.origin === origin && raw.startsWith("/")
      ? `${resolved.pathname}${resolved.search}${resolved.hash}`
      : resolved.href;
  } catch {
    return raw;
  }
}

function triggerBlobDownload(blob: Blob, filename: string): void {
  const objectUrl = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = filename || "download";
    // Never open a browsing context — download attribute + blob URL only.
    anchor.target = "_self";
    anchor.rel = "noopener";
    anchor.style.display = "none";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  } finally {
    // Delay revoke so the browser can start the download stream.
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 2_000);
  }
}

/**
 * Download image/video to the local disk via a blob URL.
 * Never opens a new tab to the media address.
 */
export async function downloadMediaFile(
  url: string,
  filename: string,
): Promise<void> {
  if (!url) throw new Error("empty media url");
  const safeName = filename || "download.bin";

  if (url.startsWith("blob:") || url.startsWith("data:")) {
    const response = await fetch(url);
    if (!response.ok) {
      throw new Error(`download failed: HTTP ${response.status}`);
    }
    triggerBlobDownload(await response.blob(), safeName);
    return;
  }

  const requestUrl = mediaDownloadRequestUrl(url, safeName);
  const sameOrigin =
    requestUrl.startsWith("/") ||
    requestUrl.startsWith(window.location.origin);

  const response = await fetch(requestUrl, {
    credentials: sameOrigin ? "include" : "omit",
    mode: "cors",
    // Follow same-origin redirects only after download=1 is applied; backend
    // should stream attachment bytes and not 302 for download mode.
    redirect: "follow",
  });
  if (!response.ok) {
    throw new Error(`download failed: HTTP ${response.status}`);
  }
  // If a CDN still 302'd and returned HTML/playable media in-tab paths, force
  // a downloadable blob type for video when the server omitted disposition.
  const blob = await response.blob();
  triggerBlobDownload(blob, safeName);
}

export type MediaPlayerHandle = {
  video: HTMLVideoElement | null;
  play: () => Promise<void>;
  pause: () => void;
  seek: (timeSec: number) => void;
};

export type MediaLoadPhase = "loading" | "ready" | "error";

/**
 * If the image element already finished (browser cache / instant decode),
 * return the terminal phase; otherwise null so the caller keeps "loading".
 * Cached images often never re-fire `load` after a React effect resets state.
 */
export function imageLoadPhaseFromElement(
  img: Pick<HTMLImageElement, "complete" | "naturalWidth"> | null | undefined,
): MediaLoadPhase | null {
  if (!img || !img.complete) return null;
  return img.naturalWidth > 0 ? "ready" : "error";
}

/** Video has a first frame (HAVE_CURRENT_DATA+) or a hard error. */
export function videoLoadPhaseFromElement(
  video:
    | Pick<HTMLVideoElement, "readyState" | "error">
    | null
    | undefined,
): MediaLoadPhase | null {
  if (!video) return null;
  if (video.error) return "error";
  // HAVE_CURRENT_DATA = 2 — enough for a first painted frame.
  if (video.readyState >= 2) return "ready";
  return null;
}

/** Quiet studio exposure while image/video bytes decode. */
export function MediaLoadOverlay({
  visible,
  label = "加载中",
}: {
  visible: boolean;
  /** Screen-reader only; no visible caption. */
  label?: string;
}) {
  return (
    <div
      className="media-load-overlay"
      data-visible={visible ? "true" : "false"}
      aria-hidden={!visible}
      role={visible ? "status" : undefined}
      aria-label={visible ? label : undefined}
    >
      <span className="media-load-grid" />
      <span className="media-load-sheen" />
    </div>
  );
}

/** A visible terminal state for media that cannot be decoded or fetched. */
export function MediaLoadFallback({
  kind = "image",
  label,
}: {
  kind?: "image" | "video";
  label?: string;
}) {
  return (
    <div className="absolute inset-0 z-[2] flex flex-col items-center justify-center gap-1.5 bg-[var(--media-void)] px-2 text-center text-muted-foreground">
      {kind === "video" ? (
        <Film className="size-5 opacity-55" aria-hidden />
      ) : (
        <ImageOff className="size-5 opacity-55" aria-hidden />
      )}
      <span className="text-[10px]">{label || "预览不可用"}</span>
    </div>
  );
}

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
  onPhaseChange?: (phase: MediaLoadPhase) => void;
  onLoadedMetadata?: VideoHTMLAttributes<HTMLVideoElement>["onLoadedMetadata"];
  onTimeUpdate?: VideoHTMLAttributes<HTMLVideoElement>["onTimeUpdate"];
  onPlay?: VideoHTMLAttributes<HTMLVideoElement>["onPlay"];
  onPause?: VideoHTMLAttributes<HTMLVideoElement>["onPause"];
  onClick?: VideoHTMLAttributes<HTMLVideoElement>["onClick"];
  "aria-label"?: string;
};

export type MediaImageProps = {
  src: string;
  alt?: string;
  fit?: "contain" | "cover";
  className?: string;
  mediaClassName?: string;
  loading?: "lazy" | "eager";
  draggable?: boolean;
  onError?: () => void;
  onLoad?: ImgHTMLAttributes<HTMLImageElement>["onLoad"];
  onClick?: ImgHTMLAttributes<HTMLImageElement>["onClick"];
  onPhaseChange?: (phase: MediaLoadPhase) => void;
};

/**
 * Image surface with studio exposure while decoding — used by lightbox,
 * canvas thumbs, and asset cards.
 */
export function MediaImage({
  src,
  alt = "",
  fit = "contain",
  className,
  mediaClassName,
  loading = "lazy",
  draggable = false,
  onError,
  onLoad,
  onClick,
  onPhaseChange,
}: MediaImageProps) {
  const imgRef = useRef<HTMLImageElement | null>(null);
  const [phase, setPhase] = useState<MediaLoadPhase>("loading");
  const phaseChangeRef = useRef(onPhaseChange);
  phaseChangeRef.current = onPhaseChange;

  const markPhase = useCallback((next: MediaLoadPhase) => {
    setPhase((current) => {
      if (current === next) return current;
      phaseChangeRef.current?.(next);
      return next;
    });
  }, []);

  // After src commit: if the browser already has pixels (cache), mark ready
  // immediately. Unconditionally forcing "loading" here leaves the overlay
  // stuck because a completed image will not fire `load` again.
  useLayoutEffect(() => {
    const cached = imageLoadPhaseFromElement(imgRef.current);
    const next = cached ?? "loading";
    setPhase(next);
    phaseChangeRef.current?.(next);
  }, [src]);

  return (
    <div className={cn("media-load-frame relative size-full", className)}>
      <MediaLoadOverlay
        visible={phase === "loading"}
        label="图片加载中"
      />
      {phase === "error" && <MediaLoadFallback label="图片预览不可用" />}
      <img
        ref={imgRef}
        src={src}
        alt={alt}
        loading={loading}
        draggable={draggable}
        className={cn(
          "media-load-media block size-full",
          fit === "cover" ? "object-cover" : "object-contain",
          mediaClassName,
        )}
        data-ready={phase === "ready" ? "true" : "false"}
        onLoad={(event) => {
          markPhase("ready");
          onLoad?.(event);
        }}
        onError={() => {
          markPhase("error");
          onError?.();
        }}
        onClick={onClick}
      />
    </div>
  );
}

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
    const [phase, setPhase] = useState<MediaLoadPhase>(src ? "loading" : "ready");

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

    useLayoutEffect(() => {
      if (!src) {
        setPhase("ready");
        return;
      }
      const cached = videoLoadPhaseFromElement(videoRef.current);
      setPhase(cached ?? "loading");
    }, [src]);

    const aspectClass =
      aspectRatio === "auto" ? null : ASPECT_CLASS[aspectRatio];

    return (
      <div
        data-media-player
        className={cn(
          "media-load-frame relative w-full overflow-hidden",
          src ? "media-void" : "bg-muted",
          aspectClass,
          // When aspect is auto (lightbox max-box), still reserve space via min size.
          aspectRatio === "auto" && "min-h-[12rem]",
          className,
        )}
        aria-label={ariaLabel}
      >
        {src ? (
          <>
            <MediaLoadOverlay
              visible={phase === "loading"}
              label="视频加载中"
            />
            {phase === "error" && (
              <MediaLoadFallback kind="video" label="视频预览不可用" />
            )}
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
                "media-load-media absolute inset-0 size-full",
                fit === "cover" ? "object-cover" : "object-contain",
                mediaClassName,
              )}
              data-ready={phase === "ready" ? "true" : "false"}
              onError={() => {
                setPhase("error");
                onError?.();
              }}
              onLoadedData={() => setPhase("ready")}
              onCanPlay={() => setPhase("ready")}
              onLoadedMetadata={(event) => {
                // Metadata alone is enough for a first frame in many browsers.
                if (event.currentTarget.readyState >= 2) {
                  setPhase("ready");
                }
                onLoadedMetadata?.(event);
              }}
              onTimeUpdate={onTimeUpdate}
              onPlay={onPlay}
              onPause={onPause}
              onClick={onClick}
            />
          </>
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
  /** Show the built-in download control. Default true. */
  showDownload?: boolean;
  /** Override the download filename; otherwise derived from title/url/kind. */
  downloadFilename?: string;
  /** Optional toolbar trailing actions (open project, …). Rendered before download. */
  actions?: ReactNode;
};

/**
 * Full-screen media preview. Video always sits in a stable 16:9 stage so it
 * never pops from a tiny native size to full resolution. Image and video both
 * expose a download action by default.
 */
export function MediaLightbox({
  url,
  kind,
  title,
  onClose,
  showDownload = true,
  downloadFilename,
  actions,
}: MediaLightboxProps) {
  const [downloading, setDownloading] = useState(false);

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

  const handleDownload = useCallback(
    async (event: MouseEvent) => {
      event.stopPropagation();
      if (!url || downloading) return;
      setDownloading(true);
      try {
        await downloadMediaFile(
          url,
          downloadFilename || mediaDownloadFilename(kind, { title, url }),
        );
      } finally {
        setDownloading(false);
      }
    },
    [url, downloading, downloadFilename, kind, title],
  );

  const node = (
    <div
      className="fixed inset-0 z-[200] flex flex-col bg-[var(--scrim-heavy)] backdrop-blur-sm"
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
        <p className="chrome-on-media min-w-0 truncate text-sm">{title}</p>
        <div className="flex shrink-0 items-center gap-2">
          {actions}
          {showDownload && url ? (
            <button
              type="button"
              className="inline-flex h-9 items-center gap-1.5 rounded-full bg-[var(--hover-fill)] px-3 text-[11px] font-medium text-foreground transition hover:bg-primary/15 disabled:opacity-50"
              onClick={(event) => void handleDownload(event)}
              disabled={downloading}
              aria-label={kind === "video" ? "下载视频" : "下载图片"}
              title={kind === "video" ? "下载视频" : "下载图片"}
            >
              {downloading ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden />
              ) : (
                <Download className="size-3.5" aria-hidden />
              )}
              下载
            </button>
          ) : null}
          <button
            type="button"
            className="chrome-on-media flex size-9 items-center justify-center rounded-full bg-[var(--hover-fill)] transition hover:bg-primary/15"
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
          <MediaImage
            src={url}
            alt={title || ""}
            fit="contain"
            loading="eager"
            className="pointer-events-auto max-h-[calc(100vh-7rem)] max-w-full rounded-lg shadow-2xl"
            mediaClassName="max-h-[calc(100vh-7rem)] max-w-full"
          />
        )}
      </div>
    </div>
  );

  if (typeof document === "undefined") return node;
  return createPortal(node, document.body);
}
