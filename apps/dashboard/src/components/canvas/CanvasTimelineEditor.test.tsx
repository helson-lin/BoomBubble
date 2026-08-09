import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import {
  clampTimelineZoom,
  hydrateTimelineSegments,
  mediaDuration,
  reorderTimelineClips,
  serializeTimelineConfig,
  splitTimelineSegment,
  timelinePixelDeltaToSeconds,
  timelinePixelsPerSecond,
  timelinePixelsToTime,
  timelineTimeToPixels,
  timelineZoomedPixelsPerSecond,
} from "@/lib/timelineEditorModel";

import { CanvasTimelineEditor } from "./CanvasTimelineEditor";

describe("CanvasTimelineEditor", () => {
  it("renders ordered multi-clip trim controls inside the canvas editor", () => {
    const html = renderToStaticMarkup(
      <CanvasTimelineEditor
        clips={[
          {
            id: "clip-a",
            title: "开场",
            url: "/api/v1/media/a.mp4",
            durationSec: 4,
          },
          {
            id: "clip-b",
            title: "产品特写",
            url: "/api/v1/media/b.mp4",
            durationSec: 6,
          },
        ]}
        operationConfig={{
          clip_order: ["clip-b", "clip-a"],
          clip_edits: {
            "clip-b": { trim_start_sec: 1, trim_end_sec: 4.5 },
          },
        }}
        onApply={vi.fn()}
        onApplyAndRun={vi.fn()}
      />,
    );

    expect(html).toContain('aria-label="画布视频剪辑台"');
    expect(html.indexOf("产品特写")).toBeLessThan(html.indexOf("开场"));
    expect(html).toContain('aria-label="调整片段入点"');
    expect(html).toContain('aria-label="调整片段出点"');
    expect(html).toContain('aria-label="时间线播放头"');
    expect(html).toContain("00:01");
    expect(html).toContain("滚轮平移时间轴");
    expect(html).toContain("本段/全片预览");
    expect(html).toContain('aria-label="切片工具"');
    expect(html).toContain('aria-label="在播放头切片"');
    expect(html).toContain('aria-label="选择工具"');
    expect(html).toContain('aria-label="时间轴缩放"');
    expect(html).toContain('aria-label="放大时间轴"');
    expect(html).toContain('aria-label="缩小时间轴"');
    expect(html).toContain('aria-label="切片选中片段"');
    expect(html).toContain('aria-label="删除当前片段"');
    expect(html).toContain("Delete / Backspace");
    expect(html).toContain("object-contain");
    expect(html).toContain('data-timeline-editor="true"');
    expect(html).toContain('aria-label="播放本段"');
    expect(html).toContain('aria-label="播放全片"');
    expect(html).toContain('aria-label="静音预览"');
    expect(html).toContain('aria-label="保存剪辑"');
    expect(html).toContain('aria-label="保存剪辑并合成"');
  });

  it("ignores a cleared media event target instead of reading duration from null", () => {
    expect(mediaDuration(null)).toBeNull();
    expect(mediaDuration({ duration: Number.NaN })).toBeNull();
    expect(mediaDuration({ duration: 5.25 })).toBe(5.25);
  });

  it("moves a dragged clip in either direction instead of reinserting it in place", () => {
    expect(reorderTimelineClips(["a", "b", "c"], "b", "c", "after")).toEqual([
      "a",
      "c",
      "b",
    ]);
    expect(reorderTimelineClips(["a", "b", "c"], "c", "a", "before")).toEqual([
      "c",
      "a",
      "b",
    ]);
    expect(reorderTimelineClips(["a", "b", "c"], "a", "c", "before")).toEqual([
      "b",
      "a",
      "c",
    ]);
  });

  it("uses one output-time scale for every clip and round-trips the playhead", () => {
    const pixelsPerSecond = timelinePixelsPerSecond(15);
    expect(timelineTimeToPixels(10, pixelsPerSecond)).toBe(
      timelineTimeToPixels(1, pixelsPerSecond) * 10,
    );
    expect(
      timelinePixelsToTime(
        timelineTimeToPixels(7.25, pixelsPerSecond),
        pixelsPerSecond,
        15,
      ),
    ).toBeCloseTo(7.25);
    expect(timelinePixelDeltaToSeconds(10, pixelsPerSecond)).toBeCloseTo(
      10 / pixelsPerSecond,
    );
  });

  it("explains how to start when no video is connected", () => {
    const html = renderToStaticMarkup(
      <CanvasTimelineEditor
        clips={[]}
        onApply={vi.fn()}
        onApplyAndRun={vi.fn()}
      />,
    );

    expect(html).toContain("连接一个或多个视频节点后");
  });

  it("splits a segment at a source-time cut and keeps both halves ordered", () => {
    const segments = hydrateTimelineSegments(
      [{ id: "clip-a" }],
      {
        timeline_segments: [
          {
            id: "seg-a",
            source_id: "clip-a",
            trim_start_sec: 0,
            trim_end_sec: 5,
          },
        ],
      },
    );
    const next = splitTimelineSegment(segments, "seg-a", 2, 5);
    expect(next).not.toBeNull();
    expect(next).toHaveLength(2);
    expect(next![0]).toMatchObject({
      id: "seg-a",
      source_id: "clip-a",
      trim_start_sec: 0,
      trim_end_sec: 2,
    });
    expect(next![1]).toMatchObject({
      source_id: "clip-a",
      trim_start_sec: 2,
      trim_end_sec: 5,
    });
    expect(next![1].id).not.toBe("seg-a");
  });

  it("refuses blade cuts that would leave a sub-minimum half", () => {
    const segments = [
      {
        id: "seg-a",
        source_id: "clip-a",
        trim_start_sec: 0,
        trim_end_sec: 1,
      },
    ];
    expect(splitTimelineSegment(segments, "seg-a", 0.05, 1)).toBeNull();
    expect(splitTimelineSegment(segments, "seg-a", 0.95, 1)).toBeNull();
  });

  it("serializes multi-cut segments for the timeline renderer", () => {
    const config = serializeTimelineConfig([
      {
        id: "seg-1",
        source_id: "clip-a",
        trim_start_sec: 0,
        trim_end_sec: 1.5,
      },
      {
        id: "seg-2",
        source_id: "clip-a",
        trim_start_sec: 2,
        trim_end_sec: 4,
      },
    ]);
    expect(config.timeline_segments).toHaveLength(2);
    expect(config.clip_order).toEqual(["clip-a"]);
    expect(config.clip_edits?.["clip-a"]).toMatchObject({
      trim_start_sec: 0,
      trim_end_sec: 1.5,
    });
  });

  it("scales pixels-per-second with zoom while clamping extremes", () => {
    const fit = timelinePixelsPerSecond(10);
    expect(timelineZoomedPixelsPerSecond(10, 1)).toBeCloseTo(fit);
    expect(timelineZoomedPixelsPerSecond(10, 2)).toBeCloseTo(fit * 2);
    expect(timelineZoomedPixelsPerSecond(10, 0.1)).toBeGreaterThanOrEqual(8);
    expect(clampTimelineZoom(99)).toBe(6);
    expect(clampTimelineZoom(0)).toBe(0.25);
  });
});
