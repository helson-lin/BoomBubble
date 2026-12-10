import { describe, expect, it } from "vitest";

import { nextAgentRunPollDelay } from "@/lib/agentPolling";

describe("nextAgentRunPollDelay", () => {
  it("retries a transient status failure", () => {
    expect(nextAgentRunPollDelay(null, true)).toBe(3000);
  });

  it("stops only after an authoritative inactive response", () => {
    expect(nextAgentRunPollDelay({ active: false }, true)).toBeNull();
    expect(nextAgentRunPollDelay({ active: true }, false)).toBe(5000);
  });
});
