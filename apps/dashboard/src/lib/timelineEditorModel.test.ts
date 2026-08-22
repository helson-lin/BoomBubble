import { describe, expect, it } from "vitest";

import {
  buildTimelineEditorAudioClips,
  buildTimelineEditorClips,
  hydrateTimelineAudioSegments,
  serializeTimelineAudioConfig,
} from "./timelineEditorModel";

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

describe("timeline audio segments", () => {
  it("builds audio assets from wired TTS nodes", () => {
    expect(
      buildTimelineEditorAudioClips([
        { id: "voice", kind: "tts", title: "旁白", previewUrl: "/voice.mp3" },
        { id: "video", kind: "gen_video", title: "视频", previewUrl: "/video.mp4" },
      ]),
    ).toEqual([
      {
        id: "voice",
        title: "旁白",
        durationSec: undefined,
        mediaKind: "audio",
        url: "/voice.mp3",
      },
    ]);
  });

  it("hydrates and serializes non-destructive audio edits", () => {
    const segments = hydrateTimelineAudioSegments(
      [{ id: "voice", durationSec: 8 }],
      {
        audio_segments: [{
          id: "audio-1",
          source_id: "voice",
          start_time_sec: 1.5,
          trim_start_sec: 0.2,
          trim_end_sec: 4.2,
          volume: 0.8,
        }],
      },
    );
    expect(serializeTimelineAudioConfig(segments)).toEqual({
      audio_segments: [{
        id: "audio-1",
        source_id: "voice",
        start_time_sec: 1.5,
        trim_start_sec: 0.2,
        trim_end_sec: 4.2,
        volume: 0.8,
        fade_in_sec: 0,
        fade_out_sec: 0,
      }],
    });
  });
});
