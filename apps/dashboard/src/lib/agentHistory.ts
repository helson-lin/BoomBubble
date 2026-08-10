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
    }
  | {
      role: "trace";
      id: string;
      label: string;
      status: AgentHistoryToolStatus;
      text: string;
      details?: string;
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
  return {
    role: "trace" as const,
    id: `${run.id}:${event.sequence}`,
    label: event.tool_name || event.event_type,
    status: eventStatus(event),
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

/** Place persisted tool events inside the turn that produced them. */
export function buildAgentHistoryMessages(
  messages: AgentSessionMessage[],
  runs: AgentRunHistory[],
): AgentHistoryMessage[] {
  const afterTrigger = new Map<string, AgentHistoryMessage[]>();
  const beforeAssistant = new Map<string, AgentHistoryMessage[]>();
  const orphans: AgentHistoryMessage[] = [];

  for (const run of runs) {
    const events = [...run.events]
      .sort((left, right) => left.sequence - right.sequence)
      .map((event) => eventMessage(run, event));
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
