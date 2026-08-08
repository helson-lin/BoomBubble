const DEFAULT_WIDTH = 1080;
const DEFAULT_HEIGHT = 1920;
const MAX_TRANSITION_SECONDS = 1.5;

function finiteNumber(value, fallback, min = 0, max = Number.MAX_SAFE_INTEGER) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return fallback;
  return Math.min(max, Math.max(min, parsed));
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function timestampSeconds(value) {
  const match = String(value).trim().match(/^(\d{2}):(\d{2}):(\d{2})[,.](\d{3})$/);
  if (!match) return null;
  return (
    Number(match[1]) * 3600 +
    Number(match[2]) * 60 +
    Number(match[3]) +
    Number(match[4]) / 1000
  );
}

export function parseSrt(source) {
  return String(source || "")
    .replaceAll("\r", "")
    .trim()
    .split(/\n\s*\n/)
    .flatMap((block) => {
      const lines = block.split("\n");
      const timingIndex = lines.findIndex((line) => line.includes("-->"));
      if (timingIndex < 0) return [];
      const [rawStart, rawEnd] = lines[timingIndex].split("-->").map((item) => item.trim());
      const start = timestampSeconds(rawStart);
      const end = timestampSeconds(rawEnd);
      const text = lines.slice(timingIndex + 1).join(" ").trim();
      if (start == null || end == null || end <= start || !text) return [];
      return [{ start, duration: end - start, text }];
    });
}

export function normalizeManifest(input) {
  const width = Math.round(finiteNumber(input?.width, DEFAULT_WIDTH, 320, 7680));
  const height = Math.round(finiteNumber(input?.height, DEFAULT_HEIGHT, 320, 7680));
  const transitionSeconds = finiteNumber(
    input?.transition_seconds,
    0.35,
    0,
    MAX_TRANSITION_SECONDS,
  );
  const clips = Array.isArray(input?.clips)
    ? input.clips.map((clip, index) => {
        const sourceDuration = finiteNumber(clip.duration_sec, 1, 0.05, 86400);
        const trimStart = finiteNumber(clip.trim_start_sec, 0, 0, Math.max(0, sourceDuration - 0.05));
        const trimEnd = finiteNumber(
          clip.trim_end_sec,
          sourceDuration,
          trimStart + 0.05,
          sourceDuration,
        );
        return {
          field: String(clip.field || `clip_${index}`),
          label: String(clip.label || `片段 ${index + 1}`),
          duration: trimEnd - trimStart,
          trimStart,
          volume: finiteNumber(clip.volume, 1, 0, 1),
          transition: index === 0 ? "none" : clip.transition === "none" ? "none" : "crossfade",
        };
      })
    : [];
  if (!clips.length) throw new Error("at least one clip is required");

  let cursor = 0;
  const positioned = clips.map((clip, index) => {
    const overlap =
      index > 0 && clip.transition === "crossfade"
        ? Math.min(transitionSeconds, clip.duration / 2, clips[index - 1].duration / 2)
        : 0;
    const start = Math.max(0, cursor - overlap);
    cursor = start + clip.duration;
    return { ...clip, start, overlap };
  });
  return {
    width,
    height,
    fps: [24, 30, 60].includes(Number(input?.fps)) ? Number(input.fps) : 30,
    quality: ["draft", "standard", "high"].includes(input?.quality)
      ? input.quality
      : "standard",
    clips: positioned,
    duration: cursor,
    bgmVolume: finiteNumber(input?.bgm_volume, 0.2, 0, 1),
    subtitleCues: Array.isArray(input?.subtitle_cues) ? input.subtitle_cues : [],
  };
}

export function buildCompositionHtml(rawManifest, assets) {
  const manifest = normalizeManifest(rawManifest);
  const videos = [];
  const audio = [];
  const tweens = [];

  manifest.clips.forEach((clip, index) => {
    const source = escapeHtml(assets.get(clip.field));
    if (!source) throw new Error(`missing uploaded field: ${clip.field}`);
    const id = `clip-${index + 1}`;
    videos.push(`<video id="${id}" data-start="${clip.start.toFixed(3)}" data-duration="${clip.duration.toFixed(3)}" data-media-start="${clip.trimStart.toFixed(3)}" data-track-index="${index % 2}" src="${source}" muted playsinline></video>`);
    const clipAudioSource = escapeHtml(assets.get(`${clip.field}:audio`));
    if (clipAudioSource) {
      audio.push(`<audio id="${id}-audio" data-start="${clip.start.toFixed(3)}" data-duration="${clip.duration.toFixed(3)}" data-media-start="${clip.trimStart.toFixed(3)}" data-track-index="${10 + index}" data-volume="${clip.volume.toFixed(3)}" src="${clipAudioSource}"></audio>`);
    }
    if (clip.overlap > 0) {
      tweens.push(`timeline.from("#${id}", { opacity: 0, duration: ${clip.overlap.toFixed(3)}, ease: "power1.inOut" }, ${clip.start.toFixed(3)});`);
    }
  });

  if (assets.get("voice")) {
    audio.push(`<audio id="voice" data-start="0" data-duration="${manifest.duration.toFixed(3)}" data-track-index="30" data-volume="1" src="${escapeHtml(assets.get("voice"))}"></audio>`);
  }
  if (assets.get("bgm")) {
    audio.push(`<audio id="bgm" data-start="0" data-duration="${manifest.duration.toFixed(3)}" data-track-index="31" data-volume="${manifest.bgmVolume.toFixed(3)}" src="${escapeHtml(assets.get("bgm"))}"></audio>`);
  }

  const subtitles = manifest.subtitleCues
    .map((cue, index) => {
      const start = finiteNumber(cue.start, 0, 0, manifest.duration);
      const duration = finiteNumber(cue.duration, 0.5, 0.05, manifest.duration - start);
      if (!cue.text || duration <= 0) return "";
      return `<div id="subtitle-${index + 1}" class="subtitle" data-start="${start.toFixed(3)}" data-duration="${duration.toFixed(3)}" data-track-index="${40 + index}">${escapeHtml(cue.text)}</div>`;
    })
    .join("\n");

  return `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <style>
    html, body { margin: 0; width: 100%; height: 100%; overflow: hidden; background: #111115; }
    [data-composition-id="boombuble-timeline"] { position: relative; width: 100%; height: 100%; overflow: hidden; background: #111115; font-family: "DM Sans", system-ui, sans-serif; }
    video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; background: #111115; }
    .subtitle { position: absolute; left: 8%; right: 8%; bottom: 7%; box-sizing: border-box; padding: 0.48em 0.7em; color: #f7f5ee; background: rgba(17,17,21,0.76); border: 1px solid rgba(255,255,255,0.14); border-radius: 0.45em; font-size: clamp(30px, 4.4vw, 72px); font-weight: 600; line-height: 1.28; letter-spacing: -0.01em; text-align: center; text-shadow: 0 2px 12px rgba(0,0,0,0.72); }
  </style>
</head>
<body>
  <div data-composition-id="boombuble-timeline" data-width="${manifest.width}" data-height="${manifest.height}" data-start="0" data-duration="${manifest.duration.toFixed(3)}" data-track-index="0">
    ${videos.join("\n    ")}
    ${audio.join("\n    ")}
    ${subtitles}
  </div>
  <script src="./gsap.min.js"></script>
  <script>
    window.__timelines = window.__timelines || {};
    const timeline = gsap.timeline({ paused: true });
    ${tweens.join("\n    ")}
    window.__timelines["boombuble-timeline"] = timeline;
  </script>
</body>
</html>`;
}
