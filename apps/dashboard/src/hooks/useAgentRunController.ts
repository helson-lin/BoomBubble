import {
  useCallback,
  useEffect,
  useReducer,
  useRef,
  useState,
} from "react";

import {
  getAgentRunStatus,
  type AgentRunHistory,
  type AgentRunStatus,
  type AgentStreamEvent,
} from "@/lib/api";
import { nextAgentRunPollDelay } from "@/lib/agentPolling";
import type { AgentExecutionContinuation } from "@/lib/agentPresentation";

export type AgentRunUsage = {
  input_tokens: number;
  output_tokens: number;
  media_task_count?: number;
  media_output_count?: number;
  media_estimated_cost_cny?: number | null;
  media_settled_cost_cny?: number | null;
  media_cost_unknown?: boolean;
  llm_estimated_cost_cny?: number | null;
  llm_cost_unknown?: boolean;
};

export type AgentRunControllerState = {
  projectId: string;
  displayStatus: string | null;
  usage: AgentRunUsage | null;
  failureStage: string | null;
  slotActive: boolean;
  runStatus: string | null;
  transportDisconnected: boolean;
  executionContinuation: AgentExecutionContinuation | null;
  releaseBusy: boolean;
  localStreamActive: boolean;
  settledRevision: number;
};

type AgentRunAction =
  | { type: "project.selected"; projectId: string }
  | {
      type: "poll.resolved";
      projectId: string;
      selectedSessionId: string | null;
      status: AgentRunStatus;
    }
  | { type: "poll.failed"; projectId: string }
  | { type: "stream.started"; projectId: string }
  | { type: "stream.event"; projectId: string; event: AgentStreamEvent }
  | {
      type: "stream.transport_failed";
      projectId: string;
      stopped: boolean;
      conflict: boolean;
    }
  | { type: "stream.finished"; projectId: string }
  | {
      type: "history.restored";
      projectId: string;
      run: AgentRunHistory | null;
    }
  | { type: "view.cleared"; projectId: string }
  | { type: "display.changed"; projectId: string; status: string | null }
  | {
      type: "continuation.changed";
      projectId: string;
      continuation: AgentExecutionContinuation | null;
    }
  | { type: "release.started"; projectId: string }
  | {
      type: "release.completed";
      projectId: string;
      released: number;
    }
  | { type: "release.finished"; projectId: string };

type ScopedAgentRunAction = Exclude<
  AgentRunAction,
  { type: "project.selected" }
>;
type ProjectAction = ScopedAgentRunAction extends infer Action
  ? Action extends { projectId: string }
    ? Omit<Action, "projectId">
    : never
  : never;

export function createAgentRunControllerState(
  projectId = "",
): AgentRunControllerState {
  return {
    projectId,
    displayStatus: null,
    usage: null,
    failureStage: null,
    slotActive: false,
    runStatus: null,
    transportDisconnected: false,
    executionContinuation: null,
    releaseBusy: false,
    localStreamActive: false,
    settledRevision: 0,
  };
}

function statusUsage(status: AgentRunStatus): AgentRunUsage | null {
  const hasUsage =
    status.input_tokens != null ||
    status.output_tokens != null ||
    status.media_estimated_cost_cny != null ||
    status.media_settled_cost_cny != null ||
    Boolean(status.media_cost_unknown) ||
    status.llm_estimated_cost_cny != null ||
    Boolean(status.llm_cost_unknown);
  if (!hasUsage) return null;
  return {
    input_tokens: Number(status.input_tokens || 0),
    output_tokens: Number(status.output_tokens || 0),
    media_task_count: Number(status.media_task_count || 0),
    media_output_count: Number(status.media_output_count || 0),
    media_estimated_cost_cny: status.media_estimated_cost_cny,
    media_settled_cost_cny: status.media_settled_cost_cny,
    media_cost_unknown: Boolean(status.media_cost_unknown),
    llm_estimated_cost_cny: status.llm_estimated_cost_cny,
    llm_cost_unknown: Boolean(status.llm_cost_unknown),
  };
}

function historyUsage(run: AgentRunHistory): AgentRunUsage {
  return {
    input_tokens: Number(run.input_tokens || 0),
    output_tokens: Number(run.output_tokens || 0),
    media_task_count: Number(run.media_task_count || 0),
    media_output_count: Number(run.media_output_count || 0),
    media_estimated_cost_cny: run.media_estimated_cost_cny,
    media_settled_cost_cny: run.media_settled_cost_cny,
    media_cost_unknown: run.media_cost_unknown,
    llm_estimated_cost_cny: run.llm_estimated_cost_cny,
    llm_cost_unknown: run.llm_cost_unknown,
  };
}

function lifecycleDisplayStatus(status: string | null | undefined) {
  if (status === "waiting_task") {
    return "媒体任务正在后台生成，完成后 Agent 会自动继续";
  }
  if (status === "resume_pending") {
    return "媒体任务已完成，Agent 正在恢复本轮目标";
  }
  if (status === "running") return "Agent 正在处理…";
  if (status === "waiting_user") return "Agent 等待你确认";
  if (status === "limit_reached") return "Agent 已暂停，可继续执行";
  if (status === "completed") return "Agent 已完成本轮处理";
  if (status === "failed") return "Agent 本轮失败";
  if (status === "cancelled") return "Agent 本轮已取消";
  return null;
}

function streamDoneStatus(event: AgentStreamEvent) {
  if (
    event.run_status === "waiting_task" ||
    (event.status === "waiting" && event.wait_reason === "task")
  ) {
    return "媒体任务正在后台生成，完成后 Agent 会自动继续";
  }
  if (event.status === "waiting") return "Agent 等待你确认";
  if (event.status === "limit") return "Agent 已暂停，可继续执行";
  if (event.status === "failed") return "Agent 本轮失败";
  return "Agent 已完成本轮处理";
}

function streamUsage(event: AgentStreamEvent): AgentRunUsage | null {
  if (!event.usage) return null;
  return {
    input_tokens: Number(event.usage.input_tokens || 0),
    output_tokens: Number(event.usage.output_tokens || 0),
    media_task_count: Number(event.media_budget?.task_count || 0),
    media_output_count: Number(
      event.media_budget?.outputs_started ||
        event.media_budget?.runs_started ||
        0,
    ),
    media_estimated_cost_cny: event.media_budget?.known_cost_cny ?? null,
    media_cost_unknown: Boolean(event.media_budget?.has_unknown_cost),
    llm_cost_unknown:
      Number(event.usage.input_tokens || 0) +
        Number(event.usage.output_tokens || 0) >
      0,
  };
}

function isActiveRunStatus(status: string | null | undefined) {
  return ["running", "waiting_task", "resume_pending"].includes(status || "");
}

export function agentRunControllerReducer(
  state: AgentRunControllerState,
  action: AgentRunAction,
): AgentRunControllerState {
  if (action.type === "project.selected") {
    if (action.projectId === state.projectId) return state;
    return createAgentRunControllerState(action.projectId);
  }
  if (action.projectId !== state.projectId) return state;

  if (action.type === "poll.resolved") {
    const matchesSelectedSession =
      !action.selectedSessionId ||
      action.status.conversation_id === action.selectedSessionId;
    const nextActive = Boolean(action.status.active);
    const settled = state.slotActive && !nextActive;
    if (!matchesSelectedSession) {
      return {
        ...state,
        slotActive: nextActive,
        transportDisconnected: false,
        settledRevision: state.settledRevision + (settled ? 1 : 0),
      };
    }
    return {
      ...state,
      slotActive: nextActive,
      runStatus: action.status.status || null,
      transportDisconnected: false,
      usage: statusUsage(action.status) ?? state.usage,
      failureStage: action.status.failure_stage || null,
      displayStatus:
        lifecycleDisplayStatus(action.status.status) ?? state.displayStatus,
      settledRevision: state.settledRevision + (settled ? 1 : 0),
    };
  }
  if (action.type === "poll.failed") return state;
  if (action.type === "stream.started") {
    return {
      ...state,
      displayStatus: "Agent 正在观察项目上下文…",
      usage: null,
      failureStage: null,
      slotActive: true,
      runStatus: "running",
      transportDisconnected: false,
      executionContinuation: null,
      localStreamActive: true,
    };
  }
  if (action.type === "stream.event") {
    const event = action.event;
    if (event.type === "session") {
      return {
        ...state,
        displayStatus: "Agent 已连接，正在读取项目上下文…",
        transportDisconnected: false,
      };
    }
    if (event.type === "heartbeat") {
      return {
        ...state,
        displayStatus: event.summary || "模型仍在生成回复…",
      };
    }
    if (event.type === "trace") {
      return {
        ...state,
        displayStatus: event.summary || "Agent 正在处理…",
      };
    }
    if (event.type === "question") {
      return {
        ...state,
        displayStatus:
          event.question_kind === "approval" || event.approval
            ? "Agent 等待审批"
            : "Agent 等待你补充信息",
      };
    }
    if (event.type === "message.done") {
      return { ...state, displayStatus: "Agent 已完成本轮处理" };
    }
    if (event.type === "done") {
      const runStatus = event.run_status || event.status || null;
      const nextActive = isActiveRunStatus(runStatus);
      // Foreground streams load their session explicitly after the request.
      // settledRevision is reserved for a background transition discovered
      // by polling, avoiding two competing history reloads.
      const settled = state.slotActive && !nextActive && !state.localStreamActive;
      return {
        ...state,
        displayStatus: streamDoneStatus(event),
        usage: streamUsage(event) ?? state.usage,
        failureStage: event.failure_stage || null,
        slotActive: nextActive,
        runStatus,
        localStreamActive: false,
        settledRevision: state.settledRevision + (settled ? 1 : 0),
      };
    }
    if (event.type === "error") {
      const conflict = event.code === "agent_run_conflict";
      return {
        ...state,
        usage: streamUsage(event) ?? state.usage,
        failureStage: event.failure_stage || state.failureStage,
        slotActive: conflict || state.slotActive,
        runStatus: conflict ? "running" : state.runStatus,
      };
    }
    return state;
  }
  if (action.type === "stream.transport_failed") {
    return {
      ...state,
      displayStatus: action.stopped
        ? "已停止本轮 Agent；已入队的媒体任务需在任务面板单独取消"
        : null,
      slotActive: action.conflict || state.slotActive,
      runStatus: action.conflict ? "running" : state.runStatus,
      transportDisconnected: !action.stopped && !action.conflict,
      localStreamActive: false,
    };
  }
  if (action.type === "stream.finished") {
    return { ...state, localStreamActive: false };
  }
  if (action.type === "history.restored") {
    return action.run
      ? {
          ...state,
          runStatus: action.run.status || null,
          usage: historyUsage(action.run),
          failureStage: action.run.failure_stage || null,
        }
      : {
          ...state,
          runStatus: null,
          usage: null,
          failureStage: null,
        };
  }
  if (action.type === "view.cleared") {
    return {
      ...state,
      displayStatus: null,
      usage: null,
      failureStage: null,
      runStatus: null,
      executionContinuation: null,
    };
  }
  if (action.type === "display.changed") {
    return { ...state, displayStatus: action.status };
  }
  if (action.type === "continuation.changed") {
    return { ...state, executionContinuation: action.continuation };
  }
  if (action.type === "release.started") {
    return { ...state, releaseBusy: true };
  }
  if (action.type === "release.completed") {
    return {
      ...state,
      displayStatus:
        action.released > 0
          ? "已释放卡住的 Agent 占用，可以重新发送"
          : "当前没有占用中的 Agent 轮次",
      slotActive: false,
      runStatus: null,
      transportDisconnected: false,
      settledRevision:
        state.settledRevision + (state.slotActive ? 1 : 0),
    };
  }
  if (action.type === "release.finished") {
    return { ...state, releaseBusy: false };
  }
  return state;
}

type StatusRefreshOptions = {
  projectId: string;
  currentProjectId: () => string;
  selectedSessionId: () => string | null;
  fetchStatus: (projectId: string) => Promise<AgentRunStatus>;
  dispatch: (action: AgentRunAction) => void;
};

export async function refreshFencedAgentRunStatus({
  projectId,
  currentProjectId,
  selectedSessionId,
  fetchStatus,
  dispatch,
}: StatusRefreshOptions): Promise<AgentRunStatus | null> {
  if (!projectId) return null;
  try {
    const status = await fetchStatus(projectId);
    if (projectId === currentProjectId()) {
      dispatch({
        type: "poll.resolved",
        projectId,
        selectedSessionId: selectedSessionId(),
        status,
      });
    }
    return status;
  } catch {
    if (projectId === currentProjectId()) {
      dispatch({ type: "poll.failed", projectId });
    }
    return null;
  }
}

type UseAgentRunControllerOptions = {
  projectId: string;
  selectedSessionId: string | null;
  pollingEnabled: boolean;
  fetchStatus?: (projectId: string) => Promise<AgentRunStatus>;
};

export function useAgentRunController({
  projectId,
  selectedSessionId,
  pollingEnabled,
  fetchStatus = getAgentRunStatus,
}: UseAgentRunControllerOptions) {
  const [state, dispatch] = useReducer(
    agentRunControllerReducer,
    projectId,
    createAgentRunControllerState,
  );
  const [pollRevision, setPollRevision] = useState(0);
  const projectIdRef = useRef(projectId);
  const selectedSessionIdRef = useRef(selectedSessionId);
  selectedSessionIdRef.current = selectedSessionId;

  useEffect(() => {
    projectIdRef.current = projectId;
    dispatch({ type: "project.selected", projectId });
    setPollRevision((value) => value + 1);
  }, [projectId]);

  const selectProject = useCallback((nextProjectId: string) => {
    projectIdRef.current = nextProjectId;
    dispatch({ type: "project.selected", projectId: nextProjectId });
    setPollRevision((value) => value + 1);
  }, []);

  const refresh = useCallback(
    (targetProjectId?: string | null) =>
      refreshFencedAgentRunStatus({
        projectId: targetProjectId || projectIdRef.current,
        currentProjectId: () => projectIdRef.current,
        selectedSessionId: () => selectedSessionIdRef.current,
        fetchStatus,
        dispatch,
      }),
    [fetchStatus],
  );

  const restartPolling = useCallback(() => {
    setPollRevision((value) => value + 1);
  }, []);

  useEffect(() => {
    if (!pollingEnabled || !projectId) return;
    let cancelled = false;
    let timer: number | undefined;
    const poll = async () => {
      const status = await refresh(projectId);
      if (cancelled || projectId !== projectIdRef.current) return;
      const delay = nextAgentRunPollDelay(
        status,
        document.visibilityState !== "hidden",
      );
      if (delay === null) return;
      timer = window.setTimeout(poll, delay);
    };
    timer = window.setTimeout(poll, 1200);
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [pollRevision, pollingEnabled, projectId, refresh]);

  const projectAction = useCallback(
    (action: ProjectAction) => {
      dispatch({ ...action, projectId: projectIdRef.current } as AgentRunAction);
    },
    [],
  );

  const beginStream = useCallback(() => {
    projectAction({ type: "stream.started" });
    restartPolling();
  }, [projectAction, restartPolling]);
  const applyStreamEvent = useCallback(
    (event: AgentStreamEvent) =>
      projectAction({ type: "stream.event", event }),
    [projectAction],
  );
  const markTransportFailure = useCallback(
    (stopped: boolean, conflict: boolean) =>
      projectAction({ type: "stream.transport_failed", stopped, conflict }),
    [projectAction],
  );
  const finishStream = useCallback(
    () => projectAction({ type: "stream.finished" }),
    [projectAction],
  );
  const restoreHistoryRun = useCallback(
    (run: AgentRunHistory | null) =>
      projectAction({ type: "history.restored", run }),
    [projectAction],
  );
  const clearView = useCallback(
    () => projectAction({ type: "view.cleared" }),
    [projectAction],
  );
  const setDisplayStatus = useCallback(
    (status: string | null) =>
      projectAction({ type: "display.changed", status }),
    [projectAction],
  );
  const setExecutionContinuation = useCallback(
    (continuation: AgentExecutionContinuation | null) =>
      projectAction({ type: "continuation.changed", continuation }),
    [projectAction],
  );
  const beginRelease = useCallback(
    () => projectAction({ type: "release.started" }),
    [projectAction],
  );
  const completeRelease = useCallback(
    (released: number) =>
      projectAction({ type: "release.completed", released }),
    [projectAction],
  );
  const finishRelease = useCallback(
    () => projectAction({ type: "release.finished" }),
    [projectAction],
  );

  return {
    state,
    refresh,
    selectProject,
    restartPolling,
    beginStream,
    applyStreamEvent,
    markTransportFailure,
    finishStream,
    restoreHistoryRun,
    clearView,
    setDisplayStatus,
    setExecutionContinuation,
    beginRelease,
    completeRelease,
    finishRelease,
  };
}
