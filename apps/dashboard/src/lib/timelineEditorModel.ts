import { browserMediaUrl } from "@/lib/api"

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
  mediaKind?: "video" | "audio";
};

export type TimelineSegmentModel = {
  id: string;
  source_id: string;
  trim_start_sec?: number;
  trim_end_sec?: number;
};

export type TimelineClipEditModel = {
  trim_start_sec?: number;
  trim_end_sec?: number;
};

export type TimelineOperationConfigModel = {
  timeline_segments?: TimelineSegmentModel[];
  clip_order?: string[];
  clip_edits?: Record<string, TimelineClipEditModel>;
  excluded_clip_ids?: string[];
  audio_segments?: TimelineAudioSegmentModel[];
  overlay_segments?: TimelineOverlaySegmentModel[];
};

export type TimelineAudioSegmentModel = {
  id: string;
  source_id: string;
  start_time_sec?: number;
  trim_start_sec?: number;
  trim_end_sec?: number;
  volume?: number;
  fade_in_sec?: number;
  fade_out_sec?: number;
};

const TIMELINE_SOURCE_KINDS = new Set([
  "video_asset",
  "gen_video",
  "timeline",
]);

export const MIN_CLIP_SECONDS = 0.2;

/**
 * Build ordered timeline source clips from wired upstream video nodes.
 * Honors clip_order when present; drops non-video kinds.
 */
export function buildTimelineEditorClips(
  upstream: TimelineUpstreamSource[],
  clipOrder: string[] | undefined,
): TimelineEditorClipModel[] {
  // A source can temporarily appear more than once while canvas edges are
  // being reconciled. The asset list represents source media, not timeline
  // segment instances, so duplicate edges must not create duplicate assets.
  const seen = new Set<string>();
  const videos = upstream.filter((item) => {
    if (!TIMELINE_SOURCE_KINDS.has(item.kind) || seen.has(item.id)) return false;
    seen.add(item.id);
    return true;
  });
  const uniqueClipOrder = [...new Set(clipOrder || [])];
  const ordered = [
    ...uniqueClipOrder
      .map((id) => videos.find((item) => item.id === id))
      .filter((item): item is TimelineUpstreamSource => Boolean(item)),
    ...videos.filter((item) => !uniqueClipOrder.includes(item.id)),
  ];
  return ordered.map((item) => {
    const selectedVariant = item.variants?.find(
      (variant) => variant.id === item.selectedVariantId,
    );
    return {
      id: item.id,
      title: item.title,
      durationSec: item.durationSec,
      url: [
        selectedVariant?.previewUrl,
        selectedVariant?.remoteUrl,
        selectedVariant?.outputUri,
        item.previewUrl,
        item.remoteUrl,
        item.outputUri,
      ].reduce<string | null>((resolved, candidate) => {
        if (resolved || !candidate) return resolved
        return browserMediaUrl(candidate)
      }, null),
    };
  });
}

/** Build TTS/BGM assets wired to the timeline's audio inputs. */
export function buildTimelineEditorAudioClips(
  upstream: TimelineUpstreamSource[],
): TimelineEditorClipModel[] {
  return upstream
    .filter((item) => item.kind === "tts" || item.kind === "bgm")
    .map((item) => ({
      id: item.id,
      title: item.title,
      durationSec: item.durationSec,
      mediaKind: "audio",
      url: [item.previewUrl, item.remoteUrl, item.outputUri].reduce<string | null>(
        (resolved, candidate) => resolved || (candidate ? browserMediaUrl(candidate) : null),
        null,
      ),
    }));
}

export function hydrateTimelineAudioSegments(
  sources: Array<{ id: string; durationSec?: number }>,
  config?: TimelineOperationConfigModel | null,
): TimelineAudioSegmentModel[] {
  const sourceIds = new Set(sources.map((source) => source.id));
  const existing = Array.isArray(config?.audio_segments) ? config.audio_segments : [];
  const hydrated = existing
    .filter((segment) => segment && sourceIds.has(String(segment.source_id)))
    .map((segment) => ({
      id: String(segment.id || newTimelineSegmentId("audio")),
      source_id: String(segment.source_id),
      start_time_sec: Math.max(0, Number(segment.start_time_sec || 0)),
      trim_start_sec: segment.trim_start_sec === undefined ? undefined : Number(segment.trim_start_sec),
      trim_end_sec: segment.trim_end_sec === undefined ? undefined : Number(segment.trim_end_sec),
      volume: Math.min(2, Math.max(0, Number(segment.volume ?? 1))),
      fade_in_sec: Math.max(0, Number(segment.fade_in_sec || 0)),
      fade_out_sec: Math.max(0, Number(segment.fade_out_sec || 0)),
    }));
  const present = new Set(hydrated.map((segment) => segment.source_id));
  for (const source of sources) {
    if (present.has(source.id)) continue;
    hydrated.push({
      id: `audio:${source.id}`,
      source_id: source.id,
      start_time_sec: 0,
      trim_start_sec: 0,
      trim_end_sec: source.durationSec,
      volume: 1,
      fade_in_sec: 0,
      fade_out_sec: 0,
    });
    present.add(source.id);
  }
  return hydrated;
}

export function serializeTimelineAudioConfig(
  segments: TimelineAudioSegmentModel[],
  base?: TimelineOperationConfigModel | null,
): TimelineOperationConfigModel {
  return {
    ...base,
    audio_segments: segments.map((segment) => ({ ...segment })),
  };
}

/** Overlay video track segment (track 2+), positioned on the output timeline. */
export type TimelineOverlaySegmentModel = {
  id: string;
  source_id: string;
  /** 1 = main track; overlay tracks start at 2. */
  track: number;
  start_time_sec: number;
  trim_start_sec?: number;
  trim_end_sec?: number;
  volume?: number;
};

export function hydrateTimelineOverlaySegments(
  sources: Array<{ id: string }>,
  config?: TimelineOperationConfigModel | null,
): TimelineOverlaySegmentModel[] {
  const sourceIds = new Set(sources.map((item) => item.id));
  const raw = Array.isArray(config?.overlay_segments)
    ? config!.overlay_segments!
    : [];
  return raw
    .filter((segment) => segment && sourceIds.has(String(segment.source_id)))
    .map((segment) => ({
      id: String(segment.id || newTimelineSegmentId("overlay")),
      source_id: String(segment.source_id),
      track: Math.max(2, Number(segment.track || 2)),
      start_time_sec: Math.max(0, Number(segment.start_time_sec || 0)),
      trim_start_sec:
        segment.trim_start_sec === undefined
          ? undefined
          : Number(segment.trim_start_sec),
      trim_end_sec:
        segment.trim_end_sec === undefined
          ? undefined
          : Number(segment.trim_end_sec),
      volume: Math.min(2, Math.max(0, Number(segment.volume ?? 1))),
    }));
}

export function serializeTimelineOverlayConfig(
  segments: TimelineOverlaySegmentModel[],
  base?: TimelineOperationConfigModel | null,
): TimelineOperationConfigModel {
  return {
    ...base,
    overlay_segments: segments.map((segment) => ({ ...segment })),
  };
}

export function newTimelineSegmentId(prefix = "seg") {
  return `${prefix}_${Math.random().toString(36).slice(2, 9)}`;
}

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

export function normalizeSegmentEdit(
  edit: TimelineClipEditModel | undefined,
  sourceDuration: number,
) {
  const safeDuration = Math.max(sourceDuration, MIN_CLIP_SECONDS);
  const start = clamp(
    Number(edit?.trim_start_sec || 0),
    0,
    Math.max(0, safeDuration - MIN_CLIP_SECONDS),
  );
  const end = clamp(
    Number(edit?.trim_end_sec ?? safeDuration),
    Math.min(safeDuration, start + MIN_CLIP_SECONDS),
    safeDuration,
  );
  return { start, end };
}

/**
 * Build durable timeline segments from config + available sources.
 * Prefers `timeline_segments`; falls back to legacy clip_order/clip_edits.
 * Appends a full-length segment for newly wired sources not yet present.
 */
export function hydrateTimelineSegments(
  sources: Array<{ id: string }>,
  config?: TimelineOperationConfigModel | null,
): TimelineSegmentModel[] {
  const sourceIds = new Set(sources.map((item) => item.id));
  const excluded = new Set(config?.excluded_clip_ids || []);
  const rawSegments = config?.timeline_segments;

  if (Array.isArray(rawSegments) && rawSegments.length > 0) {
    const kept: TimelineSegmentModel[] = rawSegments
      .filter(
        (segment) =>
          segment &&
          sourceIds.has(String(segment.source_id)) &&
          !excluded.has(String(segment.source_id)),
      )
      .map((segment) => ({
        id: String(segment.id || newTimelineSegmentId()),
        source_id: String(segment.source_id),
        trim_start_sec:
          segment.trim_start_sec === undefined
            ? undefined
            : Number(segment.trim_start_sec),
        trim_end_sec:
          segment.trim_end_sec === undefined
            ? undefined
            : Number(segment.trim_end_sec),
      }));
    const presentSources = new Set(kept.map((segment) => segment.source_id));
    for (const source of sources) {
      if (excluded.has(source.id) || presentSources.has(source.id)) continue;
      // Stable id so reconnecting the same source does not churn identity.
      kept.push({ id: `src:${source.id}`, source_id: source.id });
      presentSources.add(source.id);
    }
    return kept;
  }

  // Legacy: one segment per source in clip_order (or natural source order).
  const requested = config?.clip_order || [];
  const order = [
    ...requested.filter((id) => sourceIds.has(id) && !excluded.has(id)),
    ...sources
      .map((item) => item.id)
      .filter((id) => !requested.includes(id) && !excluded.has(id)),
  ];
  const edits = config?.clip_edits || {};
  return order.map((sourceId) => {
    const edit = edits[sourceId];
    return {
      id: `src:${sourceId}`,
      source_id: sourceId,
      trim_start_sec: edit?.trim_start_sec,
      trim_end_sec: edit?.trim_end_sec,
    };
  });
}

/**
 * Split a segment at a source-time cut point (blade tool / playhead cut).
 * Returns null when the cut would leave either side shorter than min duration.
 */
export function splitTimelineSegment(
  segments: TimelineSegmentModel[],
  segmentId: string,
  cutSourceTime: number,
  sourceDuration: number,
  minSeconds = MIN_CLIP_SECONDS,
): TimelineSegmentModel[] | null {
  const index = segments.findIndex((segment) => segment.id === segmentId);
  if (index < 0) return null;
  const segment = segments[index];
  const { start, end } = normalizeSegmentEdit(segment, sourceDuration);
  const cut = clamp(cutSourceTime, start, end);
  if (cut - start < minSeconds || end - cut < minSeconds) return null;

  const left: TimelineSegmentModel = {
    ...segment,
    trim_start_sec: start,
    trim_end_sec: cut,
  };
  const right: TimelineSegmentModel = {
    id: newTimelineSegmentId(),
    source_id: segment.source_id,
    trim_start_sec: cut,
    trim_end_sec: end,
  };
  const next = [...segments];
  next.splice(index, 1, left, right);
  return next;
}

/**
 * Duplicate a segment right after itself (same source and trims, new id).
 * Returns null when the segment does not exist.
 */
export function duplicateTimelineSegment(
  segments: TimelineSegmentModel[],
  segmentId: string,
): { next: TimelineSegmentModel[]; newId: string } | null {
  const index = segments.findIndex((segment) => segment.id === segmentId);
  if (index < 0) return null;
  const copy: TimelineSegmentModel = {
    ...segments[index],
    id: newTimelineSegmentId("dup"),
  };
  const next = [...segments];
  next.splice(index + 1, 0, copy);
  return { next, newId: copy.id };
}

/** Serialize segments into operationConfig fields (segments + legacy mirrors). */
export function serializeTimelineConfig(
  segments: TimelineSegmentModel[],
  base?: TimelineOperationConfigModel | null,
): TimelineOperationConfigModel {
  const clip_order: string[] = [];
  const clip_edits: Record<string, TimelineClipEditModel> = {};
  for (const segment of segments) {
    if (!clip_order.includes(segment.source_id)) {
      clip_order.push(segment.source_id);
    }
    // Legacy mirror keeps the first segment's trim for that source.
    if (!clip_edits[segment.source_id]) {
      clip_edits[segment.source_id] = {
        trim_start_sec: segment.trim_start_sec,
        trim_end_sec: segment.trim_end_sec,
      };
    }
  }
  return {
    ...base,
    timeline_segments: segments.map((segment) => ({
      id: segment.id,
      source_id: segment.source_id,
      trim_start_sec: segment.trim_start_sec,
      trim_end_sec: segment.trim_end_sec,
    })),
    clip_order,
    clip_edits,
    // Segment-level delete no longer excludes whole sources permanently.
    excluded_clip_ids: [],
  };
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

/** Fit scale: keep a typical track width ~520px at zoom=1. */
export function timelinePixelsPerSecond(outputDuration: number) {
  return Math.max(32, Math.min(120, 520 / Math.max(outputDuration, 0.2)));
}

export const TIMELINE_ZOOM_MIN = 0.25;
export const TIMELINE_ZOOM_MAX = 6;
export const TIMELINE_ZOOM_STEP = 0.25;

export function clampTimelineZoom(zoom: number) {
  const safe = Number.isFinite(zoom) ? zoom : 1;
  return Math.min(TIMELINE_ZOOM_MAX, Math.max(TIMELINE_ZOOM_MIN, safe));
}

/** Effective px/s after user zoom (zoom=1 is the auto-fit scale). */
export function timelineZoomedPixelsPerSecond(
  outputDuration: number,
  zoom: number,
) {
  const fit = timelinePixelsPerSecond(outputDuration);
  // Allow finer scrubbing when zoomed in; still cap extremes.
  return Math.max(8, Math.min(480, fit * clampTimelineZoom(zoom)));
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
