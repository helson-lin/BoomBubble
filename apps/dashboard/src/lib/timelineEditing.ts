import type {
  FreeNodeOperationConfig,
  TimelineSegment,
} from "@/lib/freeCanvas"

export const MIN_TIMELINE_SEGMENT_SECONDS = 0.1

export type TimelineSource = {
  id: string
  durationSec?: number
}

export type TimelineLayoutItem = TimelineSegment & {
  timeline_start_sec: number
  timeline_end_sec: number
  duration_sec: number
}

function sourceDuration(source?: TimelineSource): number {
  return Math.max(
    MIN_TIMELINE_SEGMENT_SECONDS,
    Number(source?.durationSec) || 10,
  )
}

export function normalizeTimelineSegment(
  segment: TimelineSegment,
  source?: TimelineSource,
): TimelineSegment {
  const duration = sourceDuration(source)
  const start = Math.max(
    0,
    Math.min(
      duration - MIN_TIMELINE_SEGMENT_SECONDS,
      Number(segment.trim_start_sec) || 0,
    ),
  )
  const end = Math.max(
    start + MIN_TIMELINE_SEGMENT_SECONDS,
    Math.min(duration, Number(segment.trim_end_sec) || duration),
  )
  return {
    id: String(segment.id),
    source_node_id: String(segment.source_node_id),
    trim_start_sec: start,
    trim_end_sec: end,
    volume: Math.max(0, Math.min(1, Number(segment.volume ?? 1))),
    transition: segment.transition === "none" ? "none" : "crossfade",
  }
}

export function createTimelineSegments(
  sources: TimelineSource[],
  config?: FreeNodeOperationConfig,
): TimelineSegment[] {
  const sourceById = new Map(sources.map((source) => [source.id, source]))
  const persisted = (config?.timeline_segments || [])
    .filter(
      (segment) =>
        Boolean(segment?.id) && sourceById.has(String(segment?.source_node_id)),
    )
    .map((segment) =>
      normalizeTimelineSegment(segment, sourceById.get(segment.source_node_id)),
    )
  if (persisted.length) return persisted

  const order = [
    ...(config?.clip_order || []).filter((id) => sourceById.has(id)),
    ...sources
      .map((source) => source.id)
      .filter((id) => !(config?.clip_order || []).includes(id)),
  ]
  return order.map((sourceId, index) => {
    const source = sourceById.get(sourceId)
    const edit = config?.clip_edits?.[sourceId]
    return normalizeTimelineSegment(
      {
        id: `segment:${sourceId}:${index}`,
        source_node_id: sourceId,
        trim_start_sec: Number(edit?.trim_start_sec) || 0,
        trim_end_sec: Number(edit?.trim_end_sec) || sourceDuration(source),
        volume: Number(edit?.volume ?? 1),
        transition: edit?.transition === "none" ? "none" : "crossfade",
      },
      source,
    )
  })
}

export function layoutTimelineSegments(
  segments: TimelineSegment[],
): TimelineLayoutItem[] {
  let cursor = 0
  return segments.map((segment) => {
    const duration = Math.max(
      MIN_TIMELINE_SEGMENT_SECONDS,
      segment.trim_end_sec - segment.trim_start_sec,
    )
    const item = {
      ...segment,
      timeline_start_sec: cursor,
      timeline_end_sec: cursor + duration,
      duration_sec: duration,
    }
    cursor += duration
    return item
  })
}

export function splitTimelineSegment(
  segments: TimelineSegment[],
  segmentId: string,
  sourceTimeSec: number,
  nextId: string,
): { segments: TimelineSegment[]; selectedId: string; didSplit: boolean } {
  const index = segments.findIndex((segment) => segment.id === segmentId)
  if (index < 0) return { segments, selectedId: segmentId, didSplit: false }
  const current = segments[index]
  const splitAt = Number(sourceTimeSec)
  if (
    !Number.isFinite(splitAt) ||
    splitAt - current.trim_start_sec < MIN_TIMELINE_SEGMENT_SECONDS ||
    current.trim_end_sec - splitAt < MIN_TIMELINE_SEGMENT_SECONDS
  ) {
    return { segments, selectedId: segmentId, didSplit: false }
  }
  const left = { ...current, trim_end_sec: splitAt }
  const right: TimelineSegment = {
    ...current,
    id: nextId,
    trim_start_sec: splitAt,
    transition: "none",
  }
  return {
    segments: [...segments.slice(0, index), left, right, ...segments.slice(index + 1)],
    selectedId: right.id,
    didSplit: true,
  }
}

export function duplicateTimelineSegment(
  segments: TimelineSegment[],
  segmentId: string,
  nextId: string,
): TimelineSegment[] {
  const index = segments.findIndex((segment) => segment.id === segmentId)
  if (index < 0) return segments
  return [
    ...segments.slice(0, index + 1),
    { ...segments[index], id: nextId, transition: "none" },
    ...segments.slice(index + 1),
  ]
}

export function deleteTimelineSegment(
  segments: TimelineSegment[],
  segmentId: string,
): { segments: TimelineSegment[]; selectedId: string } {
  const index = segments.findIndex((segment) => segment.id === segmentId)
  if (index < 0) return { segments, selectedId: segmentId }
  const next = segments.filter((segment) => segment.id !== segmentId)
  return {
    segments: next,
    selectedId: next[Math.min(index, Math.max(0, next.length - 1))]?.id || "",
  }
}

export function moveTimelineSegment(
  segments: TimelineSegment[],
  segmentId: string,
  delta: number,
): TimelineSegment[] {
  const next = [...segments]
  const index = next.findIndex((segment) => segment.id === segmentId)
  const target = index + delta
  if (index < 0 || target < 0 || target >= next.length) return segments
  ;[next[index], next[target]] = [next[target], next[index]]
  return next
}

export function timelineSourceOrder(segments: TimelineSegment[]): string[] {
  return [...new Set(segments.map((segment) => segment.source_node_id))]
}
