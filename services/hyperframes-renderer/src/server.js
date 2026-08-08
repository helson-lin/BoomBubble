import { serve } from "@hono/node-server";
import { createRenderJob, executeRenderJob } from "@hyperframes/producer";
import { Hono } from "hono";
import { spawn } from "node:child_process";
import { timingSafeEqual } from "node:crypto";
import { mkdir, mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { basename, dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { buildCompositionHtml, normalizeManifest, parseSrt } from "./composition.js";

const moduleDir = dirname(fileURLToPath(import.meta.url));

function safeMessage(error) {
  return error instanceof Error ? error.message.slice(0, 600) : "render failed";
}

function authorized(header, token) {
  const expected = Buffer.from(`Bearer ${token}`);
  const actual = Buffer.from(header || "");
  return actual.length === expected.length && timingSafeEqual(actual, expected);
}

async function saveUpload(file, destination) {
  await mkdir(dirname(destination), { recursive: true });
  await writeFile(destination, Buffer.from(await file.arrayBuffer()));
}

export async function extractAudioTrack(inputPath, outputPath) {
  return new Promise((resolve) => {
    const child = spawn(
      process.env.FFMPEG_PATH || "ffmpeg",
      [
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        inputPath,
        "-vn",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        outputPath,
      ],
      { stdio: "ignore" },
    );
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      resolve(value);
    };
    child.once("error", () => finish(false));
    child.once("close", async (code) => {
      if (code !== 0) return finish(false);
      try {
        finish((await stat(outputPath)).size > 0);
      } catch {
        finish(false);
      }
    });
  });
}

export function createApp(options = {}) {
  const token = String(options.token ?? process.env.HYPERFRAMES_RENDER_TOKEN ?? "");
  if (token.length < 24) {
    throw new Error("HYPERFRAMES_RENDER_TOKEN must contain at least 24 characters");
  }
  const maxUploadMb = Math.max(
    1,
    Math.min(2048, Number(options.maxUploadMb ?? process.env.HYPERFRAMES_MAX_UPLOAD_MB ?? 512)),
  );
  const app = new Hono();

  app.get("/health", (c) =>
    c.json({ ok: true, service: "boombuble-hyperframes-renderer", version: "0.1.0" }),
  );

  app.post("/v1/render", async (c) => {
    if (!authorized(c.req.header("authorization"), token)) {
      return c.json({ error: "unauthorized" }, 401);
    }
    const declaredBytes = Number(c.req.header("content-length") || 0);
    if (!Number.isFinite(declaredBytes) || declaredBytes <= 0) {
      return c.json({ error: "content-length is required" }, 411);
    }
    if (declaredBytes > maxUploadMb * 1024 * 1024) {
      return c.json({ error: `render payload exceeds ${maxUploadMb} MB` }, 413);
    }

    const requestId = crypto.randomUUID();
    const directory = await mkdtemp(join(tmpdir(), "boombuble-hyperframes-"));
    try {
      const body = await c.req.parseBody({ all: true });
      const rawManifest = JSON.parse(String(body.manifest || "{}"));
      const manifest = normalizeManifest(rawManifest);
      const assets = new Map();

      for (const clip of manifest.clips) {
        const upload = body[clip.field];
        if (!(upload instanceof File)) {
          return c.json({ error: `missing media field: ${clip.field}` }, 422);
        }
        const suffix = basename(upload.name).match(/\.[a-z0-9]{1,8}$/i)?.[0] || ".mp4";
        const filename = `${clip.field}${suffix}`;
        const videoPath = join(directory, filename);
        await saveUpload(upload, videoPath);
        assets.set(clip.field, `./${filename}`);
        const audioFilename = `${clip.field}-audio.m4a`;
        const extractAudio = options.extractAudioTrack ?? extractAudioTrack;
        if (await extractAudio(videoPath, join(directory, audioFilename))) {
          assets.set(`${clip.field}:audio`, `./${audioFilename}`);
        }
      }

      for (const field of ["voice", "bgm"]) {
        const upload = body[field];
        if (!(upload instanceof File)) continue;
        const suffix = basename(upload.name).match(/\.[a-z0-9]{1,8}$/i)?.[0] || ".mp3";
        const filename = `${field}${suffix}`;
        await saveUpload(upload, join(directory, filename));
        assets.set(field, `./${filename}`);
      }
      const subtitle = body.subtitle;
      if (subtitle instanceof File) {
        rawManifest.subtitle_cues = parseSrt(await subtitle.text());
      }

      const html = buildCompositionHtml(rawManifest, assets);
      await writeFile(join(directory, "index.html"), html, "utf8");
      await writeFile(
        join(directory, "gsap.min.js"),
        await readFile(join(moduleDir, "../node_modules/gsap/dist/gsap.min.js")),
      );

      const outputPath = join(directory, "render.mp4");
      const job = createRenderJob({
        fps: manifest.fps,
        quality: manifest.quality,
        format: "mp4",
        workers: Math.max(1, Math.min(8, Number(process.env.HYPERFRAMES_WORKERS || 1))),
        strictness: "best-effort",
      });
      await executeRenderJob(job, directory, outputPath, (currentJob, message) => {
        options.onProgress?.({ requestId, progress: currentJob.progress, message });
      });
      const output = await readFile(outputPath);
      return c.body(output, 200, {
        "content-type": "video/mp4",
        "content-length": String(output.length),
        "x-hyperframes-request-id": requestId,
        "x-hyperframes-duration": manifest.duration.toFixed(3),
      });
    } catch (error) {
      options.onError?.({ requestId, error });
      return c.json({ error: safeMessage(error), request_id: requestId }, 500);
    } finally {
      await rm(directory, { recursive: true, force: true });
    }
  });
  return app;
}

export function start() {
  const port = Number(process.env.PORT || 8788);
  const hostname = process.env.HOST || "127.0.0.1";
  const app = createApp();
  return serve({ fetch: app.fetch, port, hostname }, () => {
    console.log(`BoomBuble HyperFrames renderer listening on ${hostname}:${port}`);
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  start();
}
