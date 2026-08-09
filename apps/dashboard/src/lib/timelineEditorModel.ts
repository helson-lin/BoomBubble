export function mediaDuration(media: Pick<HTMLMediaElement, "duration"> | null) {
  const duration = media?.duration;
  return Number.isFinite(duration) && Number(duration) > 0 ? Number(duration) : null;
}

export function reorderTimelineClips(
  order: string[],
  draggedId: string,
  targetId: string,
  placement: "before" | "after",
) {
  const sourceIndex = order.indexOf(draggedId);
  const targetIndex = order.indexOf(targetId);
  if (sourceIndex < 0 || targetIndex < 0 || sourceIndex === targetIndex) return order;
  const next = order.filter((id) => id !== draggedId);
  let insertionIndex = next.indexOf(targetId);
  if (placement === "after") insertionIndex += 1;
  next.splice(Math.max(0, insertionIndex), 0, draggedId);
  return next;
}

export function timelinePixelsPerSecond(outputDuration: number) {
  return Math.max(32, Math.min(120, 520 / Math.max(outputDuration, 0.2)));
}

export function timelineTimeToPixels(seconds: number, pixelsPerSecond: number) {
  return Math.max(0, seconds) * Math.max(0.001, pixelsPerSecond);
}

export function timelinePixelDeltaToSeconds(
  deltaPixels: number,
  pixelsPerSecond: number,
) {
  return deltaPixels / Math.max(0.001, pixelsPerSecond);
}

export function timelinePixelsToTime(
  pixels: number,
  pixelsPerSecond: number,
  outputDuration: number,
) {
  return Math.min(
    Math.max(0, outputDuration),
    Math.max(0, pixels) / Math.max(0.001, pixelsPerSecond),
  );
}
