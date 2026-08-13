import { describe, expect, it, vi } from "vitest";

import {
  agentRunControllerReducer,
  createAgentRunControllerState,
  refreshFencedAgentRunStatus,
} from "@/hooks/useAgentRunController";
import { nextAgentRunPollDelay } from "@/lib/agentPolling";

describe("AgentRun controller", () => {
  it("resets every project-scoped lifecycle field when switching projects", () => {
    const active = agentRunControllerReducer(
      createAgentRunControllerState("project-a"),
      { type: "stream.started", projectId: "project-a" },
    );
    const switched = agentRunControllerReducer(active, {
      type: "project.selected",
      projectId: "project-b",
    });

    expect(switched).toEqual(createAgentRunControllerState("project-b"));
  });

  it("ignores a delayed status response from the previous project", async () => {
    let resolveStatus: ((value: { active: boolean; status: string }) => void) | undefined;
    const fetchStatus = vi.fn(
      () =>
        new Promise<{ active: boolean; status: string }>((resolve) => {
          resolveStatus = resolve;
        }),
    );
    const actions: unknown[] = [];
    let currentProjectId = "project-a";
    const pending = refreshFencedAgentRunStatus({
      projectId: "project-a",
      currentProjectId: () => currentProjectId,
      selectedSessionId: () => null,
      fetchStatus,
      dispatch: (action) => actions.push(action),
    });

    currentProjectId = "project-b";
    resolveStatus?.({ active: true, status: "waiting_task" });
    await pending;

    expect(actions).toEqual([]);
  });

  it("keeps polling after a transient status failure", async () => {
    const actions: unknown[] = [];
    const status = await refreshFencedAgentRunStatus({
      projectId: "project-a",
      currentProjectId: () => "project-a",
      selectedSessionId: () => null,
      fetchStatus: vi.fn().mockRejectedValue(new Error("temporary outage")),
      dispatch: (action) => actions.push(action),
    });

    expect(status).toBeNull();
    expect(actions).toEqual([
      { type: "poll.failed", projectId: "project-a" },
    ]);
    expect(nextAgentRunPollDelay(status, true)).toBe(3000);
  });

  it("updates only the active slot when another session owns the run", () => {
    const state = agentRunControllerReducer(
      createAgentRunControllerState("project-a"),
      {
        type: "poll.resolved",
        projectId: "project-a",
        selectedSessionId: "session-selected",
        status: {
          active: true,
          conversation_id: "session-other",
          status: "waiting_task",
          input_tokens: 12,
        },
      },
    );

    expect(state.slotActive).toBe(true);
    expect(state.runStatus).toBeNull();
    expect(state.usage).toBeNull();
    expect(state.displayStatus).toBeNull();
  });

  it("tracks a background run settling exactly once", () => {
    const active = agentRunControllerReducer(
      createAgentRunControllerState("project-a"),
      {
        type: "poll.resolved",
        projectId: "project-a",
        selectedSessionId: null,
        status: { active: true, status: "resume_pending" },
      },
    );
    const settled = agentRunControllerReducer(active, {
      type: "poll.resolved",
      projectId: "project-a",
      selectedSessionId: null,
      status: { active: false, status: "completed" },
    });
    const repeated = agentRunControllerReducer(settled, {
      type: "poll.resolved",
      projectId: "project-a",
      selectedSessionId: null,
      status: { active: false, status: "completed" },
    });

    expect(settled.settledRevision).toBe(1);
    expect(repeated.settledRevision).toBe(1);
  });
});
