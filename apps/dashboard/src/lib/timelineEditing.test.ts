import { describe, expect, it } from "vitest"

import {
  createTimelineSegments,
  deleteTimelineSegment,
  duplicateTimelineSegment,
  layoutTimelineSegments,
  moveTimelineSegment,
  splitTimelineSegment,
  timelineSourceOrder,
} from "@/lib/timelineEditing"

const sources = [
  { id: "clip-a", durationSec: 8 },
  { id: "clip-b", durationSec: 5 },
]

describe("timeline editing", () => {
  it("migrates legacy order and edits into durable segments", () => {
    const segments = createTimelineSegments(sources, {
      clip_order: ["clip-b", "clip-a"],
      clip_edits: { "clip-b": { trim_start_sec: 1, trim_end_sec: 4 } },
    })

    expect(segments.map((segment) => segment.source_node_id)).toEqual([
      "clip-b",
      "clip-a",
    ])
    expect(segments[0]).toMatchObject({ trim_start_sec: 1, trim_end_sec: 4 })
  })

  it("splits at source playhead and keeps both ranges contiguous", () => {
    const [segment] = createTimelineSegments([sources[0]])
    const result = splitTimelineSegment([segment], segment.id, 3.25, "right")

    expect(result.didSplit).toBe(true)
    expect(result.selectedId).toBe("right")
    expect(result.segments).toEqual([
      { ...segment, trim_end_sec: 3.25 },
      { ...segment, id: "right", trim_start_sec: 3.25, transition: "none" },
    ])
    expect(layoutTimelineSegments(result.segments).at(-1)?.timeline_end_sec).toBe(8)
  })

  it("rejects edge splits shorter than the minimum segment", () => {
    const [segment] = createTimelineSegments([sources[0]])
    expect(splitTimelineSegment([segment], segment.id, 0.05, "right").didSplit).toBe(
      false,
    )
  })

  it("duplicates, moves, deletes, and preserves unique source order", () => {
    const segments = createTimelineSegments(sources)
    const duplicated = duplicateTimelineSegment(segments, segments[0].id, "copy")
    const moved = moveTimelineSegment(duplicated, "copy", 1)
    const deleted = deleteTimelineSegment(moved, segments[0].id)

    expect(deleted.segments.map((segment) => segment.id)).toEqual([
      segments[1].id,
      "copy",
    ])
    expect(timelineSourceOrder(deleted.segments)).toEqual(["clip-b", "clip-a"])
  })
})
