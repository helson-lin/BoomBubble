import { describe, expect, it } from "vitest";

import { buildTimelineEditorClips } from "./timelineEditorModel";

describe("buildTimelineEditorClips", () => {
  it("deduplicates repeated source edges and clip order entries", () => {
    const source = {
      id: "video-a",
      kind: "video_asset",
      title: "视频 A",
      previewUrl: "/video-a.mp4",
    };

    expect(
      buildTimelineEditorClips([source, source], ["video-a", "video-a"]),
    ).toEqual([
      {
        id: "video-a",
        title: "视频 A",
        url: "/video-a.mp4",
        durationSec: undefined,
      },
    ]);
  });
});
