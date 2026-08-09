export function mediaDuration(media: Pick<HTMLMediaElement, "duration"> | null) {
  const duration = media?.duration;
  return Number.isFinite(duration) && Number(duration) > 0 ? Number(duration) : null;
}

/** Upstream video-like node fields used to build timeline editor clips. */
export type TimelineUpstreamSource = {
  id: string;
  kind: string;
  title: string;
  durationSec?: number;
  previewUrl?: string | null;
  remoteUrl?: string | null;
  outputUri?: string | null;
  variants?: Array<{
    id: string;
    previewUrl?: string | null;
    remoteUrl?: string | null;
    outputUri?: string | null;
  }>;
  selectedVariantId?: string | null;
};

export type TimelineEditorClipModel = {
  id: string;
  title: string;
  url: string | null;
  durationSec?: number;
};

const TIMELINE_SOURCE_KINDS = new Set([
  "video_asset",
  "gen_video",
  "timeline",
]);

/**
 * Build ordered timeline clips from wired upstream video nodes.
 * Honors clip_order when present; drops non-video kinds.
 */
export function buildTimelineEditorClips(
  upstream: TimelineUpstreamSource[],
  clipOrder: string[] | undefined,
  mediaUriUrl: (uri: string) => string,
): TimelineEditorClipModel[] {
  const videos = upstream.filter((item) => TIMELINE_SOURCE_KINDS.has(item.kind));
  const ordered = [
    ...(clipOrder || [])
      .map((id) => videos.find((item) => item.id === id))
      .filter((item): item is TimelineUpstreamSource => Boolean(item)),
    ...videos.filter((item) => !(clipOrder || []).includes(item.id)),
  ];
  return ordered.map((item) => {
    const selectedVariant = item.variants?.find(
      (variant) => variant.id === item.selectedVariantId,
    );
    return {
      id: item.id,
      title: item.title,
      durationSec: item.durationSec,
      url:
        selectedVariant?.previewUrl ||
        selectedVariant?.remoteUrl ||
        (selectedVariant?.outputUri
          ? mediaUriUrl(selectedVariant.outputUri)
          : null) ||
        item.previewUrl ||
        item.remoteUrl ||
        (item.outputUri ? mediaUriUrl(item.outputUri) : null),
    };
  });
}

export function reorderTimelineClips(
  order: string[],
  draggedId: string,
  targetId: string,
  placement: "before" | "after",
) {
  const sourceIndex = order.indexOf(draggedId);
  const targetIndex = order.indexOf(targetId);
  if (sourceIndex < 0 || targetIndex < 0 || sourceIndex === targetIndex) return order;
  const next = order.filter((id) => id !== draggedId);
  let insertionIndex = next.indexOf(targetId);
  if (placement === "after") insertionIndex += 1;
  next.splice(Math.max(0, insertionIndex), 0, draggedId);
  return next;
}

export function timelinePixelsPerSecond(outputDuration: number) {
  return Math.max(32, Math.min(120, 520 / Math.max(outputDuration, 0.2)));
}

export function timelineTimeToPixels(seconds: number, pixelsPerSecond: number) {
  return Math.max(0, seconds) * Math.max(0.001, pixelsPerSecond);
}

export function timelinePixelDeltaToSeconds(
  deltaPixels: number,
  pixelsPerSecond: number,
) {
  return deltaPixels / Math.max(0.001, pixelsPerSecond);
}

export function timelinePixelsToTime(
  pixels: number,
  pixelsPerSecond: number,
  outputDuration: number,
) {
  return Math.min(
    Math.max(0, outputDuration),
    Math.max(0, pixels) / Math.max(0.001, pixelsPerSecond),
  );
}
