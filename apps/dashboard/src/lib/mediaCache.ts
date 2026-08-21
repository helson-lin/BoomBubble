const MEDIA_CACHE_NAME = "boombuble-media-v1";

/** URLs that are already local references and never need caching. */
function isLocalUrl(url: string): boolean {
  return (
    url.startsWith("blob:") ||
    url.startsWith("data:") ||
    url.startsWith("file:")
  );
}

function cacheStorage(): CacheStorage | null {
  try {
    return typeof caches !== "undefined" ? caches : null;
  } catch {
    return null;
  }
}

/**
 * Resolve a media URL into a blob: URL backed by the browser Cache API.
 *
 * The first fetch downloads the full bytes once and stores them in the
 * persistent cache; afterwards the blob URL is rebuilt from local storage, so
 * timeline scrubbing / filmstrips / preview never re-stream the online asset.
 * Returns null when caching is unavailable — callers fall back to the
 * original URL and stream as before.
 */
export async function resolveCachedMediaUrl(
  url: string,
  fetchImpl: typeof fetch = fetch,
): Promise<string | null> {
  const raw = String(url || "").trim();
  if (!raw || isLocalUrl(raw)) return null;
  const storage = cacheStorage();
  if (!storage) return null;
  try {
    const cache = await storage.open(MEDIA_CACHE_NAME);
    let response = await cache.match(raw);
    if (!response) {
      const fetched = await fetchImpl(raw, { credentials: "include" });
      if (!fetched.ok) return null;
      await cache.put(raw, fetched.clone());
      response = fetched;
    }
    const blob = await response.blob();
    return blob.size > 0 ? URL.createObjectURL(blob) : null;
  } catch {
    return null;
  }
}
