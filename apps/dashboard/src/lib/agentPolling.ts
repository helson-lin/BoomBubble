import type { AgentRunStatus } from "@/lib/api";

/** Stop only on an authoritative inactive response; retry transient failures. */
export function nextAgentRunPollDelay(
  status: AgentRunStatus | null,
  visible: boolean,
): number | null {
  if (status?.active === false) return null;
  if (status === null) return visible ? 3000 : 8000;
  return visible ? 1500 : 5000;
}
