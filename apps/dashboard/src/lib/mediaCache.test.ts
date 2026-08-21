import { afterEach, describe, expect, it, vi } from "vitest";

import { resolveCachedMediaUrl } from "./mediaCache";

const originalCaches = globalThis.caches;
const originalCreateObjectURL = URL.createObjectURL;

afterEach(() => {
  if (originalCaches === undefined) {
    // @ts-expect-error test cleanup for injected global
    delete globalThis.caches;
  } else {
    globalThis.caches = originalCaches;
  }
  URL.createObjectURL = originalCreateObjectURL;
  vi.restoreAllMocks();
});

describe("resolveCachedMediaUrl", () => {
  it("passes local blob/data URLs through untouched", async () => {
    expect(await resolveCachedMediaUrl("blob:abc")).toBeNull();
    expect(await resolveCachedMediaUrl("data:video/mp4;base64,AAAA")).toBeNull();
    expect(await resolveCachedMediaUrl("")).toBeNull();
  });

  it("returns null when the Cache API is unavailable", async () => {
    // @ts-expect-error injecting a missing global
    delete globalThis.caches;
    expect(
      await resolveCachedMediaUrl("/api/v1/media?uri=jobs/a.mp4"),
    ).toBeNull();
  });

  it("downloads once, caches the bytes, and returns a blob URL", async () => {
    const store = new Map<string, Response>();
    const response = new Response(new Blob(["video-bytes"]), { status: 200 });
    const fetchImpl = vi.fn(async () => response.clone());
    globalThis.caches = {
      open: vi.fn(async () => ({
        match: async (request: RequestInfo) => store.get(String(request)) ?? null,
        put: async (request: RequestInfo, res: Response) => {
          store.set(String(request), res.clone());
        },
      })),
    } as unknown as CacheStorage;
    URL.createObjectURL = vi.fn(() => "blob:cached");

    const url = "/api/v1/media?uri=jobs/a.mp4";
    expect(await resolveCachedMediaUrl(url, fetchImpl as unknown as typeof fetch)).toBe("blob:cached");
    expect(URL.createObjectURL).toHaveBeenCalled();

    // Second call is served from the cache without another fetch.
    expect(await resolveCachedMediaUrl(url, fetchImpl as unknown as typeof fetch)).toBe("blob:cached");
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("returns null when the download fails instead of throwing", async () => {
    globalThis.caches = {
      open: vi.fn(async () => ({
        match: async () => null,
        put: async () => undefined,
      })),
    } as unknown as CacheStorage;
    const failing = vi.fn(async () => new Response("nope", { status: 404 }));
    expect(
      await resolveCachedMediaUrl("/api/v1/media?uri=jobs/x.mp4", failing as unknown as typeof fetch),
    ).toBeNull();
  });
});
