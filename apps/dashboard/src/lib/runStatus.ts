export const RUN_STATUSES = [
  "pending",
  "running",
  "success",
  "failed",
  "skipped",
  "cancelled",
  "cached",
] as const

/** Canonical status for executable work. Canvas-node `idle` is pre-run UI state. */
export type RunStatus = (typeof RUN_STATUSES)[number]

const RUN_STATUS_SET = new Set<string>(RUN_STATUSES)

/** Read old in-memory/snapshot queue values without creating new `queued` writes. */
export function normalizeRunStatus(
  status: string | null | undefined,
  fallback: RunStatus = "pending",
): RunStatus {
  if (status === "queued") return "pending"
  return status && RUN_STATUS_SET.has(status) ? (status as RunStatus) : fallback
}
