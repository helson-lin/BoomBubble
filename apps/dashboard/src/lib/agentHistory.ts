import type {
  AgentEventSummary,
  AgentRunHistory,
  AgentSessionMessage,
  TaskStatus,
} from "@/lib/api";

export type AgentHistoryToolStatus = TaskStatus | "planned";

export type AgentHistoryMessage =
  | { role: "user" | "assistant"; text: string; streaming?: boolean }
  | {
      role: "tool";
      label: string;
      status: AgentHistoryToolStatus;
      text: string;
      details?: string;
    }
  | {
      role: "trace";
      id: string;
      label: string;
      status: AgentHistoryToolStatus;
      text: string;
      details?: string;
      kind?: "thinking" | "tool";
    };

export type RecoverableAgentPrompt = {
  message: AgentSessionMessage;
  pendingApproval: NonNullable<AgentSessionMessage["pending_approval"]> | null;
  questionOptions: string[];
};

/**
 * Restore a durable approval from its source message even when a later
 * assistant message records a failed/retried turn. Ordinary clarification
 * options remain tied to the latest assistant response.
 */
export function findRecoverableAgentPrompt(
  messages: AgentSessionMessage[],
): RecoverableAgentPrompt | null {
  const assistants = [...messages]
    .filter((message) => message.role === "assistant")
    .sort((left, right) => right.sequence - left.sequence);
  const approvalMessage = assistants.find(
    (message) => message.pending_approval?.id,
  );
  if (approvalMessage?.pending_approval) {
    return {
      message: approvalMessage,
      pendingApproval: approvalMessage.pending_approval,
      questionOptions: approvalMessage.question_options || [],
    };
  }
  const latestAssistant = assistants[0];
  const questionOptions = latestAssistant?.question_options || [];
  if (!latestAssistant || questionOptions.length === 0) return null;
  return {
    message: latestAssistant,
    pendingApproval: null,
    questionOptions,
  };
}

function eventStatus(event: AgentEventSummary): AgentHistoryToolStatus {
  if (event.event_type === "tool.call") return "running";
  const rawStatus = String(event.output.status || "").toLowerCase();
  if (
    event.output.ok === false ||
    rawStatus === "failed" ||
    rawStatus === "cancelled" ||
    rawStatus === "canceled"
  )
    return "failed";
  if (event.output.skipped === true || rawStatus === "skipped") return "skipped";
  return "success";
}

function eventMessage(run: AgentRunHistory, event: AgentEventSummary) {
  const thinkingLabels: Record<string, string> = {
    observe: "观察上下文",
    decide: "思考下一步",
    completion_guard: "完成检查",
    visual_input: "检查视觉输入",
    style: "检查风格设置",
  };
  return {
    role: "trace" as const,
    id: `${run.id}:${event.sequence}`,
    label:
      event.event_type === "trace"
        ? thinkingLabels[String(event.output.stage || "")] || "Agent 思考"
        : event.tool_name || event.event_type,
    status: eventStatus(event),
    kind: event.event_type === "trace" ? ("thinking" as const) : ("tool" as const),
    text:
      String(
        event.output.summary ||
          event.output.message ||
          event.output.error ||
          event.output.status ||
          "",
      ) || event.event_type,
    details: JSON.stringify(
      { input: event.input, output: event.output },
      null,
      2,
    ),
  };
}

const ACTIVE_RUN_STATUSES = new Set(["running", "waiting_task", "resume_pending"]);

/**
 * Persisted Agent events do not expose their live stream call id. Pair each
 * result with the oldest unmatched call to the same tool so history restores
 * the single status row users saw while the turn was streaming.
 */
function buildRunEventMessages(run: AgentRunHistory): AgentHistoryMessage[] {
  const result: AgentHistoryMessage[] = [];
  const pendingCalls = new Map<
    string,
    Array<{ index: number; event: AgentEventSummary }>
  >();

  for (const event of [...run.events].sort(
    (left, right) => left.sequence - right.sequence,
  )) {
    const message = eventMessage(run, event);
    if (event.event_type === "tool.call") {
      const toolName = event.tool_name || "";
      const calls = pendingCalls.get(toolName) || [];
      calls.push({ index: result.length, event });
      pendingCalls.set(toolName, calls);
      result.push(message);
      continue;
    }
    if (event.event_type === "tool.result") {
      const toolName = event.tool_name || "";
      const call = pendingCalls.get(toolName)?.shift();
      if (call) {
        const callMessage = result[call.index];
        result[call.index] = {
          ...message,
          id: callMessage.role === "trace" ? callMessage.id : message.id,
          details: JSON.stringify(
            { input: call.event.input, output: event.output },
            null,
            2,
          ),
        };
        continue;
      }
    }
    result.push(message);
  }

  if (!ACTIVE_RUN_STATUSES.has(run.status)) {
    for (const calls of pendingCalls.values()) {
      for (const call of calls) {
        const message = result[call.index];
        if (message?.role !== "trace" || message.status !== "running") continue;
        result[call.index] = {
          ...message,
          status: "skipped",
          text: "本轮已结束，未收到该调用的结果记录",
        };
      }
    }
  }

  return result;
}

/** Place persisted tool events inside the turn that produced them. */
export function buildAgentHistoryMessages(
  messages: AgentSessionMessage[],
  runs: AgentRunHistory[],
): AgentHistoryMessage[] {
  const afterTrigger = new Map<string, AgentHistoryMessage[]>();
  const beforeAssistant = new Map<string, AgentHistoryMessage[]>();
  const orphans: AgentHistoryMessage[] = [];

  for (const run of runs) {
    const events = buildRunEventMessages(run);
    if (run.trigger_message_id) afterTrigger.set(run.trigger_message_id, events);
    else if (run.assistant_message_id)
      beforeAssistant.set(run.assistant_message_id, events);
    else orphans.push(...events);
  }

  const result: AgentHistoryMessage[] = [];
  for (const message of [...messages].sort(
    (left, right) => left.sequence - right.sequence,
  )) {
    if (message.role === "assistant") {
      result.push(...(beforeAssistant.get(message.id) || []));
    }
    if (
      (message.role === "user" || message.role === "assistant") &&
      message.content.trim()
    ) {
      result.push({ role: message.role, text: message.content });
    }
    if (message.role === "user") {
      result.push(...(afterTrigger.get(message.id) || []));
    }
  }
  result.push(...orphans);
  return result;
}
