import type { AgentExecutionMode, AgentStreamEvent } from "@/lib/api";

export function agentQuestionOptions(
  question: string | null | undefined,
  options: string[] | null | undefined,
): string[] {
  const normalized = (options || []).map((item) => item.trim()).filter(Boolean);
  if (normalized.length >= 2) return normalized.slice(0, 4);
  const text = String(question || "");
  const fallback = /拆解|拆分|剧本/.test(text)
    ? ["按角色、场景和道具拆解", "按镜头顺序拆解", "由 Agent 推荐"]
    : /风格|画风|视觉/.test(text)
      ? ["写实摄影", "电影概念风", "由 Agent 推荐"]
      : /比例|画幅|尺寸/.test(text)
        ? ["竖屏 9:16", "横屏 16:9", "由 Agent 推荐"]
        : ["由 Agent 推荐", "使用常见默认值"];
  return [
    ...normalized,
    ...fallback.filter((item) => !normalized.includes(item)),
  ].slice(0, 4);
}

export type AgentLifecyclePresentation = {
  key: string;
  label: string;
  detail: string;
  tone: "neutral" | "active" | "warning" | "danger" | "success";
};

const ACTIVE_STATUSES = new Set(["running", "waiting_task", "resume_pending"]);

const LIFECYCLE: Record<string, AgentLifecyclePresentation> = {
  running: {
    key: "running",
    label: "进行中",
    detail: "Agent 正在处理本轮目标",
    tone: "active",
  },
  waiting_task: {
    key: "waiting_task",
    label: "后台生成",
    detail: "媒体任务完成后 Agent 会自动继续",
    tone: "active",
  },
  resume_pending: {
    key: "resume_pending",
    label: "恢复中",
    detail: "媒体任务已完成，Agent 正在恢复原目标",
    tone: "active",
  },
  waiting_user: {
    key: "waiting_user",
    label: "等待确认",
    detail: "Agent 需要你的确认或补充信息",
    tone: "warning",
  },
  limit_reached: {
    key: "limit_reached",
    label: "已暂停",
    detail: "本轮达到限制，可由你决定是否继续",
    tone: "warning",
  },
  failed: {
    key: "failed",
    label: "失败",
    detail: "Agent 本轮失败，可查看原因后重试",
    tone: "danger",
  },
  completed: {
    key: "completed",
    label: "完成",
    detail: "Agent 已完成本轮目标",
    tone: "success",
  },
  cancelled: {
    key: "cancelled",
    label: "已停止",
    detail: "Agent 本轮已停止",
    tone: "neutral",
  },
  superseded: {
    key: "superseded",
    label: "已替换",
    detail: "该轮次已由后续请求替换",
    tone: "neutral",
  },
};

export function agentLifecyclePresentation(
  status: string | null | undefined,
  active: boolean,
  transportDisconnected = false,
): AgentLifecyclePresentation | null {
  const normalized = String(status || "").trim().toLowerCase();
  if (
    transportDisconnected &&
    (active || !normalized || ACTIVE_STATUSES.has(normalized))
  ) {
    return {
      key: "transport_disconnected",
      label: "连接中断",
      detail: "SSE 已断开，后台状态仍在确认；这不代表目标已完成",
      tone: "warning",
    };
  }
  if (LIFECYCLE[normalized]) return LIFECYCLE[normalized];
  if (active) return LIFECYCLE.running;
  return null;
}

export type AgentExecutionContinuation = {
  goal: string;
  impact: string;
};

export function executionContinuationForEvent(
  event: AgentStreamEvent,
  mode: AgentExecutionMode,
  goal: string,
): AgentExecutionContinuation | null {
  if (
    mode === "execute" ||
    event.type !== "tool.result" ||
    event.status !== "failed" ||
    event.output?.error !== "agent_execution_mode_forbidden"
  ) {
    return null;
  }
  return {
    goal: goal.trim(),
    impact: "可新增、修改或连接目标相关节点，并启动可能产生费用的任务",
  };
}

export function initialAgentPanelOpen(
  storedPreference: string | null,
  viewportWidth: number,
): boolean {
  if (storedPreference === "0") return false;
  if (storedPreference === "1") return true;
  return viewportWidth >= 768;
}

export const AGENT_PANEL_OPEN_STORAGE_KEY = "boombuble.composer.dock";
