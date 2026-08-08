import test from "node:test";
import assert from "node:assert/strict";

import { buildCompositionHtml, normalizeManifest, parseSrt } from "../src/composition.js";

test("normalizes trims and overlaps deterministic clip timing", () => {
  const manifest = normalizeManifest({
    transition_seconds: 0.5,
    clips: [
      { field: "clip_0", duration_sec: 5, trim_start_sec: 1, trim_end_sec: 4 },
      { field: "clip_1", duration_sec: 4, transition: "crossfade" },
    ],
  });
  assert.equal(manifest.clips[0].duration, 3);
  assert.equal(manifest.clips[1].start, 2.5);
  assert.equal(manifest.duration, 6.5);
});

test("generates HyperFrames composition with separate video and audio tracks", () => {
  const html = buildCompositionHtml(
    {
      width: 1080,
      height: 1920,
      clips: [
        { field: "clip_0", duration_sec: 3 },
        { field: "clip_1", duration_sec: 4, transition: "crossfade" },
      ],
      subtitle_cues: [{ start: 0, duration: 1.2, text: "第一句字幕" }],
    },
    new Map([
      ["clip_0", "./clip_0.mp4"],
      ["clip_0:audio", "./clip_0-audio.m4a"],
      ["clip_1", "./clip_1.mp4"],
      ["bgm", "./bgm.mp3"],
    ]),
  );
  assert.match(html, /data-composition-id="boombuble-timeline"/);
  assert.match(html, /<video[^>]+muted playsinline/);
  assert.match(html, /<audio[^>]+clip-1-audio/);
  assert.doesNotMatch(html, /<audio[^>]+clip-2-audio/);
  assert.match(html, /window\.__timelines\["boombuble-timeline"\]/);
  assert.match(html, /第一句字幕/);
  assert.doesNotMatch(html, /Math\.random|Date\.now/);
});

test("parses SRT cues", () => {
  assert.deepEqual(
    parseSrt("1\n00:00:01,000 --> 00:00:03,500\n你好，世界\n"),
    [{ start: 1, duration: 2.5, text: "你好，世界" }],
  );
});
