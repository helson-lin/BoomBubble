import { useEffect, useMemo, useRef, useState } from "react";
import {
  Bot,
  ArrowUp,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  Eye,
  Expand,
  FileText,
  GraduationCap,
  GripHorizontal,
  History,
  Loader2,
  ListChecks,
  Minimize2,
  MessageSquarePlus,
  Minus,
  Pencil,
  Plus,
  ShieldAlert,
  Square,
  Settings2,
  WandSparkles,
  X,
  XCircle,
} from "lucide-react";

import { AutoTextarea } from "@/components/ui/auto-textarea";
import {
  AgentToolGroup,
  AgentToolChip,
  AgentThinking,
  AgentThinkingTrace,
  StreamingAgentMessage,
} from "@/components/ui/agent-stream";
import { MarkdownText } from "@/components/ui/markdown";
import { ReferenceStack } from "@/components/ui/reference-stack";
import { Select } from "@/components/ui/select";
import { SkillIcon } from "@/components/ui/skill-icon";
import { mediaUriUrl } from "@/lib/api";
import type {
  AgentAttachment,
  AgentApprovalRequest,
  AgentApprovalResponse,
  AgentExecutionMode,
  AgentLlmSelection,
  AgentRunHistory,
  AgentSessionMessage,
  AgentSessionSummary,
  AgentStreamEvent,
  CreativeSkillBindingSummary,
  CreativeSkillSummary,
  LlmChannelItem,
  TaskStatus,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  buildAgentHistoryMessages,
  type AgentHistoryMessage,
} from "@/lib/agentHistory";
import {
  AGENT_PANEL_OPEN_STORAGE_KEY,
  agentQuestionOptions as getAgentQuestionOptions,
  agentLifecyclePresentation,
  initialAgentPanelOpen,
  type AgentExecutionContinuation,
} from "@/lib/agentPresentation";

/** One capability the Agent selected/executed, merged with its task status. */
export type AgentToolCall = {
  task_name: string;
  label: string;
  status: TaskStatus | "planned";
  reason?: string;
  message?: string | null;
  error?: string | null;
};

export type ChatMsg = AgentHistoryMessage;

export type AgentStreamEnvelope = {
  sequence: number;
  event: AgentStreamEvent;
};

export type AgentComposerSendOptions = {
  executionMode: AgentExecutionMode;
  approval?: AgentApprovalResponse;
};

function applyAgentStreamEvent(
  messages: ChatMsg[],
  envelope: AgentStreamEnvelope,
): ChatMsg[] {
  const event = envelope.event;
  if (event.type === "message.start") {
    return [...messages, { role: "assistant", text: "", streaming: true }];
  }
  if (event.type === "message.delta") {
    const next = [...messages];
    const last = next.at(-1);
    if (last?.role === "assistant" && last.streaming) {
      next[next.length - 1] = {
        ...last,
        text: last.text + (event.delta || ""),
      };
    } else {
      next.push({
        role: "assistant",
        text: event.delta || "",
        streaming: true,
      });
    }
    return next;
  }
  if (event.type === "message.done") {
    const next = [...messages];
    const last = next.at(-1);
    if (last?.role === "assistant" && last.streaming) {
      next[next.length - 1] = {
        role: "assistant",
        text: event.message || last.text,
      };
    }
    return next;
  }
  if (event.type === "trace") {
    const labels: Record<string, string> = {
      observe: "观察上下文",
      decide: "思考下一步",
      completion_guard: "完成检查",
      visual_input: "检查视觉输入",
      style: "检查风格设置",
    };
    return [
      ...messages,
      {
        role: "trace",
        id: event.id || `thinking-${envelope.sequence}`,
        label: labels[event.stage || ""] || "Agent 思考",
        status: event.status === "failed" ? "failed" : "success",
        kind: "thinking",
        text: event.summary || event.message || "正在分析下一步。",
        details: event.output
          ? JSON.stringify(event.output, null, 2)
          : undefined,
      },
    ];
  }
  if (event.type === "tool.call") {
    return [
      ...messages,
      {
        role: "trace",
        id: event.id || `trace-${envelope.sequence}`,
        label: event.label || event.name || "调用能力",
        status: "running",
        kind: "tool",
        text: event.summary || "",
        details: event.arguments
          ? JSON.stringify(event.arguments, null, 2)
          : undefined,
      },
    ];
  }
  if (event.type === "tool.result") {
    const id = event.id || `trace-${envelope.sequence}`;
    const existing = messages.findIndex(
      (message) => message.role === "trace" && message.id === id,
    );
    const trace: ChatMsg = {
      role: "trace",
      id,
      label: event.label || event.name || "能力结果",
      status: event.status === "failed" ? "failed" : "success",
      kind: "tool",
      text: event.summary || "调用完成",
      details: event.output ? JSON.stringify(event.output, null, 2) : undefined,
    };
    if (existing < 0) return [...messages, trace];
    const next = [...messages];
    next[existing] = trace;
    return next;
  }
  return messages;
}

export type ComposerForm = {
  product_id: string;
  product_name: string;
  price: string;
  category: string;
  selling_points: string;
  pain_points: string;
  target_audience: string;
  images: string;
  attachments: AgentAttachment[];
  platform: string;
  style: string;
  template_id: string;
  hook_type: string;
  image_model: string;
  video_model: string;
  duration_sec: string;
  variant_count: string;
  tts_enabled: boolean;
  cta: string;
  discount_text: string;
};

const DOCK_SIDE_KEY = "boombuble.composer.dock-side";
const DOCK_Y_KEY = "boombuble.composer.dock-y";
type DockSide = "left" | "right";
const LEGACY_DEFAULT_DOCK_Y = 76;

const EMPTY_AGENT_STARTERS = [
  {
    id: "polish",
    label: "优化创作提示",
    draft: "帮我把当前创作想法整理成更清晰、可执行的提示词。",
  },
  {
    id: "review",
    label: "分析当前画布",
    draft: "帮我分析当前画布，整理已有内容并建议下一步。",
  },
] as const;

const EXECUTION_MODE_OPTIONS = [
  {
    value: "analyze",
    label: "仅分析",
    description: "只读取画布并给出分析、诊断或建议",
    Icon: Eye,
  },
  {
    value: "draft",
    label: "起草内容",
    description: "可交付完整脚本、提示词或方案，不修改画布",
    Icon: Pencil,
  },
  {
    value: "execute",
    label: "完全访问权限",
    description: "可在本轮目标范围内修改画布并运行节点",
    Icon: ShieldAlert,
  },
] as const;

function formatSessionTime(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

const FAILURE_STAGE_LABELS: Record<string, string> = {
  "decide.timeout": "模型决策超时",
  "decide.empty": "模型返回空内容",
  "decide.parse": "模型输出解析失败",
  "decide.http": "模型服务请求失败",
  "decide.error": "模型决策失败",
  "cancel.user": "用户停止",
  "release.manual": "手动释放占用",
  "runtime.error": "运行时错误",
};

function failureStageLabel(stage: string | null | undefined) {
  if (!stage) return null;
  if (FAILURE_STAGE_LABELS[stage]) return FAILURE_STAGE_LABELS[stage];
  if (stage.startsWith("tool.")) return `工具失败 · ${stage.slice(5)}`;
  return stage;
}

export function ComposerBar({
  form,
  readOnly = false,
  accessPending = false,
  onChange,
  onSend,
  onStop,
  onReleaseStuckAgent,
  agentSlotActive = false,
  agentRunStatus = null,
  agentTransportDisconnected = false,
  agentReleaseBusy = false,
  agentUsage = null,
  agentFailureStage = null,
  onUpload,
  busy,
  uploading,
  error,
  agentStatus,
  agentReply,
  agentQuestions = [],
  agentQuestionOptions = [],
  pendingApproval = null,
  executionMode = "analyze",
  onExecutionModeChange,
  executionContinuation = null,
  onContinueExecution,
  open: controlledOpen,
  onOpenChange,
  sessions = [],
  activeSessionId,
  sessionsLoading = false,
  historyMessages = [],
  historyRuns = [],
  historyVersion = 0,
  onSelectSession,
  onNewSession,
  llmChannels = [],
  llmSelection,
  onLlmSelectionChange,
  streamEvents = [],
  toolCalls = [],
  skillBinding = null,
  skillOptions = [],
  skillLoading = false,
  skillBusy = false,
  skillProjectReady = true,
  onPrepareSkillMenu,
  onSelectSkill,
  onClearSkill,
}: {
  form: ComposerForm;
  readOnly?: boolean;
  accessPending?: boolean;
  onChange: <K extends keyof ComposerForm>(
    key: K,
    value: ComposerForm[K],
  ) => void;
  onSend: (message: string, options: AgentComposerSendOptions) => void;
  onStop?: () => void;
  /** Force-release server-side Agent occupancy when no local stream is active. */
  onReleaseStuckAgent?: () => void;
  agentSlotActive?: boolean;
  agentRunStatus?: string | null;
  agentTransportDisconnected?: boolean;
  agentReleaseBusy?: boolean;
  agentUsage?: {
    input_tokens: number;
    output_tokens: number;
    media_task_count?: number;
    media_output_count?: number;
    media_estimated_cost_cny?: number | null;
    media_settled_cost_cny?: number | null;
    media_cost_unknown?: boolean;
    llm_estimated_cost_cny?: number | null;
    llm_cost_unknown?: boolean;
  } | null;
  agentFailureStage?: string | null;
  onUpload: (files: FileList) => void;
  busy: boolean;
  uploading: boolean;
  error: string | null;
  agentStatus?: string | null;
  agentReply?: string | null;
  agentQuestions?: string[];
  agentQuestionOptions?: string[];
  pendingApproval?: AgentApprovalRequest | null;
  executionMode?: AgentExecutionMode;
  onExecutionModeChange?: (mode: AgentExecutionMode) => void;
  executionContinuation?: AgentExecutionContinuation | null;
  onContinueExecution?: () => void;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  sessions?: AgentSessionSummary[];
  activeSessionId?: string | null;
  sessionsLoading?: boolean;
  historyMessages?: AgentSessionMessage[];
  historyRuns?: AgentRunHistory[];
  historyVersion?: number;
  onSelectSession?: (sessionId: string) => void;
  onNewSession?: () => void;
  llmChannels?: LlmChannelItem[];
  llmSelection?: AgentLlmSelection | null;
  onLlmSelectionChange?: (selection: AgentLlmSelection) => void;
  streamEvents?: AgentStreamEnvelope[];
  toolCalls?: AgentToolCall[];
  /** Session-bound Creative Skill (fixed published version). */
  skillBinding?: CreativeSkillBindingSummary | null;
  skillOptions?: CreativeSkillSummary[];
  skillLoading?: boolean;
  skillBusy?: boolean;
  /** False when the project has no job yet (e.g. empty /projects/new). */
  skillProjectReady?: boolean;
  /** Refresh published skills and ensure a session exists before binding. */
  onPrepareSkillMenu?: () => void;
  onSelectSkill?: (skillId: string) => void;
  onClearSkill?: () => void;
}) {
  const [uncontrolledOpen, setUncontrolledOpen] = useState(() => {
    try {
      return initialAgentPanelOpen(
        localStorage.getItem(AGENT_PANEL_OPEN_STORAGE_KEY),
        typeof window === "undefined" ? 1024 : window.innerWidth,
      );
    } catch {
      return typeof window === "undefined" || window.innerWidth >= 768;
    }
  });
  const open = controlledOpen ?? uncontrolledOpen;
  const setOpen = (nextOpen: boolean) => {
    if (controlledOpen === undefined) setUncontrolledOpen(nextOpen);
    onOpenChange?.(nextOpen);
  };
  const [compactViewport, setCompactViewport] = useState(
    () => typeof window !== "undefined" && window.innerWidth < 768,
  );
  const [expanded, setExpanded] = useState(false);
  const [toolCallsExpanded, setToolCallsExpanded] = useState(true);
  const [dockSide, setDockSide] = useState<DockSide>(() => {
    try {
      return localStorage.getItem(DOCK_SIDE_KEY) === "left" ? "left" : "right";
    } catch {
      return "right";
    }
  });
  // A null y means the user has not manually positioned the panel yet. Keep
  // this as a bottom offset so the default remains anchored to the viewport
  // when the panel height changes. Once dragged, dockY becomes an explicit
  // top coordinate and the user's position is retained.
  const [dockY, setDockY] = useState<number | null>(() => {
    try {
      const stored = localStorage.getItem(DOCK_Y_KEY);
      if (!stored) return null;
      const value = Number(stored);
      // 76px was the previous hard-coded default, not a deliberate user
      // position. Migrate it to the new bottom-right default.
      return Number.isFinite(value) && value !== LEGACY_DEFAULT_DOCK_Y
        ? value
        : null;
    } catch {
      return null;
    }
  });
  const [dragPosition, setDragPosition] = useState<{
    x: number;
    y: number;
  } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [previewUri, setPreviewUri] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [copiedMessageKey, setCopiedMessageKey] = useState<string | null>(null);
  const [sessionMenuOpen, setSessionMenuOpen] = useState(false);
  const [startersVisible, setStartersVisible] = useState(true);
  const [skillMenuOpen, setSkillMenuOpen] = useState(false);
  const [moreMenuOpen, setMoreMenuOpen] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const answerRef = useRef<HTMLTextAreaElement>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const toolEventSeenRef = useRef<Record<string, string>>({});
  const lastStreamSequenceRef = useRef(0);
  const lastHistorySessionRef = useRef<string | null | undefined>(undefined);
  const composerRef = useRef<HTMLDivElement>(null);
  const dragPositionRef = useRef<{ x: number; y: number } | null>(null);
  const dragListenersRef = useRef<{
    move: (event: PointerEvent) => void;
    up: (event: PointerEvent) => void;
  } | null>(null);

  useEffect(() => {
    if (!sessionMenuOpen && !skillMenuOpen && !moreMenuOpen) return;
    const closeFromOutside = (event: PointerEvent) => {
      if (composerRef.current?.contains(event.target as Node)) return;
      setSessionMenuOpen(false);
      setSkillMenuOpen(false);
      setMoreMenuOpen(false);
    };
    const closeFromKeyboard = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setSessionMenuOpen(false);
      setSkillMenuOpen(false);
      setMoreMenuOpen(false);
    };
    document.addEventListener("pointerdown", closeFromOutside, true);
    document.addEventListener("keydown", closeFromKeyboard);
    return () => {
      document.removeEventListener("pointerdown", closeFromOutside, true);
      document.removeEventListener("keydown", closeFromKeyboard);
    };
  }, [moreMenuOpen, sessionMenuOpen, skillMenuOpen]);

  useEffect(() => {
    const replayed = buildAgentHistoryMessages(historyMessages, historyRuns);
    setMessages((current) => {
      const streamingIndex = current.findIndex(
        (message) => message.role === "assistant" && message.streaming,
      );
      if (streamingIndex === -1) return replayed;
      // A live turn is in flight: history replay arriving mid-stream (session
      // list refresh, run settlement) must not wipe the streaming message
      // before message.done settles it; the stream reducer owns that tail.
      return [...replayed, ...current.slice(streamingIndex)];
    });
    toolEventSeenRef.current = {};
    // Only a genuine session switch should blank the composer; a same-session
    // history replay (run settlement, session refresh) must not destroy an
    // unsent draft the user is still typing.
    if (lastHistorySessionRef.current !== activeSessionId) {
      lastHistorySessionRef.current = activeSessionId;
      setDraft("");
      setStartersVisible(true);
      setSessionMenuOpen(false);
    }
  }, [historyVersion, historyMessages, historyRuns, activeSessionId]);

  useEffect(() => {
    if (toolCalls.length === 0) return;
    const seen = toolEventSeenRef.current;
    const events: ChatMsg[] = [];
    for (const call of toolCalls) {
      if (call.status === "planned" || call.status === "pending") {
        seen[call.task_name] = call.status;
        continue;
      }
      if (seen[call.task_name] === call.status) continue;
      seen[call.task_name] = call.status;
      events.push({
        role: "tool",
        label: call.label,
        status: call.status,
        text:
          call.status === "running"
            ? call.reason
              ? `正在调用：${call.reason}`
              : "正在调用…"
            : call.status === "failed"
              ? call.error || "执行失败"
              : call.message || (call.status === "skipped" ? "已跳过" : "完成"),
        details: call.reason || call.error || undefined,
      });
    }
    if (events.length) setMessages((prev) => [...prev, ...events]);
  }, [toolCalls]);

  useEffect(() => {
    const pending = streamEvents.filter(
      (envelope) => envelope.sequence > lastStreamSequenceRef.current,
    );
    if (pending.length === 0) return;
    lastStreamSequenceRef.current = pending.at(-1)?.sequence || 0;
    setMessages((current) => pending.reduce(applyAgentStreamEvent, current));
  }, [streamEvents]);

  useEffect(() => {
    if (agentQuestions.length > 0 && !busy) answerRef.current?.focus();
  }, [agentQuestions, busy]);

  useEffect(() => {
    try {
      localStorage.setItem(AGENT_PANEL_OPEN_STORAGE_KEY, open ? "1" : "0");
    } catch {
      /* ignore */
    }
  }, [open]);

  useEffect(() => {
    const query = window.matchMedia("(max-width: 767px)");
    const update = () => setCompactViewport(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(DOCK_SIDE_KEY, dockSide);
    } catch {
      /* ignore */
    }
  }, [dockSide]);

  useEffect(() => {
    try {
      if (dockY === null) {
        localStorage.removeItem(DOCK_Y_KEY);
      } else {
        localStorage.setItem(DOCK_Y_KEY, String(dockY));
      }
    } catch {
      /* ignore */
    }
  }, [dockY]);

  useEffect(() => {
    return () => {
      const listeners = dragListenersRef.current;
      if (!listeners) return;
      window.removeEventListener("pointermove", listeners.move);
      window.removeEventListener("pointerup", listeners.up);
      window.removeEventListener("pointercancel", listeners.up);
    };
  }, []);

  const imageList = form.images
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
  const documentAttachments = form.attachments.filter(
    (attachment) => attachment.kind === "document",
  );
  const hasConversation = Boolean(
    messages.length || agentReply || agentQuestions.length || toolCalls.length,
  );
  // Progress belongs to stream mechanics. Toolbar keeps one caption row max.
  const statusText = error || "";
  const activeSession =
    sessions.find((session) => session.id === activeSessionId) || null;
  const agentModelOptions = useMemo(
    () =>
      llmChannels.flatMap((channel) =>
        channel.models.map((model) => ({
          value: `${channel.id}\u001f${model}`,
          provider: channel.id,
          providerLabel: channel.label,
          model,
        })),
      ),
    [llmChannels],
  );
  const selectedAgentModel = agentModelOptions.find(
    (option) =>
      option.provider === llmSelection?.provider &&
      option.model === llmSelection?.model,
  );
  const currentExecutionMode =
    EXECUTION_MODE_OPTIONS.find((option) => option.value === executionMode) ??
    EXECUTION_MODE_OPTIONS[0];
  const usageCaption = useMemo(() => {
    if (!agentUsage) return null;
    const parts: string[] = [];
    if (
      (agentUsage.input_tokens ?? 0) > 0 ||
      (agentUsage.output_tokens ?? 0) > 0
    ) {
      parts.push(
        `tokens ${agentUsage.input_tokens}+${agentUsage.output_tokens}`,
      );
    }
    if (
      agentUsage.media_settled_cost_cny != null &&
      agentUsage.media_settled_cost_cny > 0
    ) {
      parts.push(`媒体 ¥${agentUsage.media_settled_cost_cny.toFixed(2)}`);
    } else if (
      agentUsage.media_estimated_cost_cny != null &&
      agentUsage.media_estimated_cost_cny > 0
    ) {
      parts.push(`媒体约 ¥${agentUsage.media_estimated_cost_cny.toFixed(2)}`);
    } else if (agentUsage.media_cost_unknown) {
      parts.push("媒体费用未知");
    }
    if (
      agentUsage.llm_estimated_cost_cny != null &&
      agentUsage.llm_estimated_cost_cny > 0
    ) {
      parts.push(`LLM ¥${agentUsage.llm_estimated_cost_cny.toFixed(2)}`);
    } else if (agentUsage.llm_cost_unknown) {
      parts.push("LLM 价格未知");
    }
    return parts.length ? parts.join(" · ") : null;
  }, [agentUsage]);
  const usageTitle = useMemo(() => {
    if (!agentUsage) return undefined;
    const lines = [
      `输入 ${agentUsage.input_tokens ?? 0} · 输出 ${agentUsage.output_tokens ?? 0} tokens`,
    ];
    if (agentUsage.media_settled_cost_cny != null) {
      lines.push(`媒体结算 ¥${agentUsage.media_settled_cost_cny.toFixed(2)}`);
    } else if (agentUsage.media_estimated_cost_cny != null) {
      lines.push(
        `媒体预估 ¥${agentUsage.media_estimated_cost_cny.toFixed(2)} · ${agentUsage.media_task_count || 0} 任务`,
      );
    }
    if (agentUsage.llm_estimated_cost_cny != null) {
      lines.push(`LLM 预估 ¥${agentUsage.llm_estimated_cost_cny.toFixed(2)}`);
    }
    if (agentUsage.media_cost_unknown) lines.push("部分媒体费用暂无法核算");
    if (agentUsage.llm_cost_unknown) lines.push("当前模型未配置可核算费率");
    return lines.join("\n");
  }, [agentUsage]);
  const showReleaseAction = Boolean(
    !readOnly && !busy && agentSlotActive && onReleaseStuckAgent,
  );
  // Agent occupies the run slot either via the local stream (busy) or a
  // background/durable run. In both cases sending is blocked and the primary
  // button becomes "stop" so the user can terminate and re-run.
  const agentExecuting = busy || agentSlotActive;
  const canStop = !readOnly && agentExecuting && Boolean(onStop);
  const lifecycle = agentLifecyclePresentation(
    agentRunStatus,
    agentSlotActive || busy,
    agentTransportDisconnected,
  );
  const failureLabel = failureStageLabel(agentFailureStage);
  const progressText = agentStatus || lifecycle?.detail || "";
  const toolbarCaption =
    statusText || failureLabel || progressText || usageCaption;
  const toolbarCaptionTitle = statusText
    ? statusText
    : failureLabel
      ? agentFailureStage || failureLabel
      : progressText || usageTitle;
  const hasTimelineContent = hasConversation || Boolean(toolbarCaption);
  const toolMessageCount = messages.filter(
    (message) => message.role === "trace" || message.role === "tool",
  ).length;
  const conversationMessageCount = messages.filter(
    (message) => message.role === "user" || message.role === "assistant",
  ).length;

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, agentReply, agentQuestions, toolbarCaption, busy]);

  function submitMessage() {
    const message = draft.trim();
    if (readOnly || !message || agentExecuting) return;
    setMessages((prev) => [...prev, { role: "user", text: message }]);
    setDraft("");
    onSend(message, { executionMode });
  }

  function submitApproval(decision: AgentApprovalResponse["decision"]) {
    if (readOnly || !pendingApproval || busy) return;
    const message = decision === "approve" ? "批准执行" : "拒绝执行";
    setMessages((prev) => [...prev, { role: "user", text: message }]);
    onSend(message, {
      executionMode: decision === "approve" ? "execute" : "analyze",
      approval: {
        approval_id: pendingApproval.id,
        decision,
      },
    });
  }

  async function copyMessage(text: string, key: string) {
    if (!text.trim()) return;

    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const textarea = document.createElement("textarea");
        textarea.value = text;
        textarea.setAttribute("readonly", "");
        textarea.style.position = "fixed";
        textarea.style.opacity = "0";
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand("copy");
        textarea.remove();
      }
      setCopiedMessageKey(key);
      window.setTimeout(() => {
        setCopiedMessageKey((current) => (current === key ? null : current));
      }, 1600);
    } catch {
      // Clipboard access can be denied by the browser or document context.
    }
  }

  function renderCopyButton(text: string, key: string) {
    if (!text.trim()) return null;
    const copied = copiedMessageKey === key;
    return (
      <button
        type="button"
        onClick={() => void copyMessage(text, key)}
        className="inline-flex size-6 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        aria-label={copied ? "已复制消息" : "复制消息"}
        title={copied ? "已复制" : "复制"}
      >
        {copied ? (
          <Check className="size-3" aria-hidden />
        ) : (
          <Copy className="size-3" aria-hidden />
        )}
      </button>
    );
  }

  function rootRect() {
    const root = composerRef.current?.closest(".app-shell");
    return (
      root?.getBoundingClientRect() ?? {
        left: 0,
        top: 0,
        width: window.innerWidth,
        height: window.innerHeight,
      }
    );
  }

  function stopDragging(event?: PointerEvent) {
    const listeners = dragListenersRef.current;
    if (listeners) {
      window.removeEventListener("pointermove", listeners.move);
      window.removeEventListener("pointerup", listeners.up);
      window.removeEventListener("pointercancel", listeners.up);
      dragListenersRef.current = null;
    }
    const rect = rootRect();
    const finalPosition = dragPositionRef.current;
    const finalX = finalPosition?.x ?? 0;
    const panelWidth =
      composerRef.current?.getBoundingClientRect().width ?? 368;
    const pointerX = event?.clientX ?? rect.left + finalX + panelWidth / 2;
    setDockSide(pointerX - rect.left < rect.width / 2 ? "left" : "right");
    if (finalPosition) setDockY(finalPosition.y);
    dragPositionRef.current = null;
    setDragPosition(null);
    setDragging(false);
  }

  function startDragging(event: React.PointerEvent<HTMLDivElement>) {
    if (
      compactViewport ||
      expanded ||
      event.button !== 0 ||
      !composerRef.current
    )
      return;
    const target = event.target as HTMLElement;
    if (target.closest("button, input, textarea, select, a")) return;

    event.preventDefault();
    const panel = composerRef.current.getBoundingClientRect();
    const offsetX = event.clientX - panel.left;
    const offsetY = event.clientY - panel.top;
    const panelWidth = panel.width;
    const panelHeight = panel.height;

    const updatePosition = (clientX: number, clientY: number) => {
      const currentRoot = rootRect();
      const x = Math.max(
        8,
        Math.min(
          currentRoot.width - panelWidth - 8,
          clientX - currentRoot.left - offsetX,
        ),
      );
      const y = Math.max(
        8,
        Math.min(
          currentRoot.height - panelHeight - 8,
          clientY - currentRoot.top - offsetY,
        ),
      );
      const position = { x, y };
      dragPositionRef.current = position;
      setDragPosition(position);
    };

    const move = (moveEvent: PointerEvent) => {
      updatePosition(moveEvent.clientX, moveEvent.clientY);
    };
    const up = (upEvent: PointerEvent) => stopDragging(upEvent);
    dragListenersRef.current = { move, up };
    setDragging(true);
    updatePosition(event.clientX, event.clientY);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
  }

  if (!open) {
    return (
      <div
        className={cn(
          "pointer-events-none absolute bottom-4 z-30",
          dockSide === "left" ? "left-4" : "right-4",
        )}
      >
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="glass-deep pointer-events-auto relative flex size-12 items-center justify-center rounded-full border border-border shadow-lg shadow-black/30 transition hover:scale-105 hover:border-primary/35 hover:bg-accent hover:text-accent-foreground active:scale-95"
          title={
            lifecycle
              ? `${lifecycle.label}：${lifecycle.detail}`
              : "展开创作 Agent"
          }
          aria-label={
            lifecycle ? `展开创作 Agent，${lifecycle.label}` : "展开创作 Agent"
          }
        >
          {busy ? (
            <Loader2 className="size-5 animate-spin text-primary" />
          ) : (
            <Bot className="size-5 text-primary" />
          )}
          {lifecycle ? (
            <span
              className={cn(
                "absolute right-0 top-0 size-3 rounded-full border-2 border-[color:var(--background)]",
                lifecycle.tone === "active" && "animate-pulse bg-primary",
                lifecycle.tone === "warning" && "bg-warning",
                lifecycle.tone === "danger" && "bg-destructive",
                lifecycle.tone === "success" && "bg-[color:var(--success)]",
                lifecycle.tone === "neutral" && "bg-muted-foreground",
              )}
              aria-hidden
            />
          ) : null}
        </button>
      </div>
    );
  }

  return (
    <>
      <div
        ref={composerRef}
        className={cn(
          "pointer-events-none absolute z-50",
          expanded
            ? compactViewport
              ? "inset-3"
              : "top-3 bottom-3 w-[352px]"
            : compactViewport
              ? "h-[min(36rem,62vh)] w-auto"
              : "h-[671px] w-[352px]",
          dragging && "z-40",
          !dragging &&
            !expanded &&
            "transition-[left,right,top] duration-200 ease-out",
        )}
        style={
          dragging && dragPosition
            ? { left: dragPosition.x, top: dragPosition.y, right: "auto" }
            : expanded
              ? compactViewport
                ? { left: 12, right: 12, top: 12, bottom: 12 }
                : {
                    left: dockSide === "left" ? 12 : "auto",
                    right: dockSide === "right" ? 12 : "auto",
                    top: 12,
                    bottom: 12,
                  }
              : compactViewport
                ? { left: 12, right: 12, bottom: 12, top: "auto" }
                : dockY === null
                  ? {
                      left: "auto",
                      right: 12,
                      bottom: 20,
                      top: "auto",
                    }
                  : {
                      left: dockSide === "left" ? 12 : "auto",
                      right: dockSide === "right" ? 12 : "auto",
                      top: dockY,
                    }
        }
      >
        <div
          className="pointer-events-auto relative flex h-full w-full flex-col overflow-visible rounded-xl border border-border bg-card text-card-foreground shadow-[0_18px_50px_rgb(23_26_25/0.12)]"
        >
          {/* Drag the title area to move; releasing snaps to the nearest side. */}
          <div
            className={cn(
              "flex shrink-0 items-center justify-between gap-2 border-b border-border/70 px-3 py-2.5 select-none touch-none sm:px-4",
              expanded
                ? "cursor-default"
                : dragging
                  ? "cursor-grabbing"
                  : "cursor-grab",
            )}
            onPointerDown={startDragging}
            title={expanded ? undefined : "拖动后吸附到左侧或右侧"}
          >
            <span className="flex min-w-0 shrink items-center gap-2 whitespace-nowrap text-[15px] font-medium tracking-tight text-foreground">
              <GripHorizontal className="size-3.5 shrink-0 text-muted-foreground/70" />
              <span className="truncate">
                {hasConversation
                  ? activeSession?.title || "创作 Agent"
                  : "新对话"}
              </span>
            </span>
            <div className="flex shrink-0 items-center gap-1">
              <button
                type="button"
                onClick={() => {
                  setSkillMenuOpen(false);
                  setMoreMenuOpen(false);
                  setSessionMenuOpen((value) => !value);
                }}
                disabled={busy || sessionsLoading}
                className="flex h-7 max-w-28 items-center gap-1 rounded-md px-2 text-[10px] font-medium text-muted-foreground transition hover:bg-accent hover:text-accent-foreground disabled:cursor-not-allowed disabled:opacity-45"
                title={activeSession?.title || "Agent 会话记录"}
                aria-label="选择 Agent 会话"
                aria-expanded={sessionMenuOpen}
              >
                <History className="size-3.5 shrink-0" />
                <span className="truncate">
                  {activeSession?.title ||
                    (sessionsLoading ? "载入会话…" : "新会话")}
                </span>
                <ChevronDown
                  className={cn(
                    "size-3 shrink-0 transition-transform",
                    sessionMenuOpen && "rotate-180",
                  )}
                />
              </button>
              <button
                type="button"
                onClick={() => {
                  setSessionMenuOpen(false);
                  onNewSession?.();
                }}
                disabled={readOnly || busy || sessionsLoading}
                className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground disabled:cursor-not-allowed disabled:opacity-40"
                title="新建 Agent 会话"
                aria-label="新建 Agent 会话"
              >
                <MessageSquarePlus className="size-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setExpanded((value) => !value)}
                className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground"
                title={expanded ? "还原窗口" : "展开 Agent"}
                aria-label={expanded ? "还原窗口" : "展开 Agent"}
              >
                {expanded ? (
                  <Minimize2 className="size-3.5" />
                ) : (
                  <Expand className="size-3.5" />
                )}
              </button>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground"
                title="收起 Agent"
                aria-label="收起 Agent"
              >
                <Minus className="size-3.5" />
              </button>
            </div>
          </div>

          {sessionMenuOpen && (
            <div className="animate-spawn-pop absolute left-3 right-3 top-10 z-50 overflow-hidden rounded-xl border border-border bg-[color:var(--popover)] shadow-xl shadow-black/35">
              <div className="flex items-center justify-between border-b border-border px-3 py-2">
                <span className="text-[11px] font-semibold text-foreground/85">
                  当前项目的会话
                </span>
                <span className="text-[10px] text-muted-foreground">
                  {sessions.length} 个
                </span>
              </div>
              <div className="max-h-64 overflow-y-auto p-1.5">
                {sessionsLoading ? (
                  <div className="flex items-center gap-2 px-2.5 py-4 text-[11px] text-muted-foreground">
                    <Loader2 className="size-3.5 animate-spin" />
                    正在读取会话记录…
                  </div>
                ) : sessions.length === 0 ? (
                  <div className="px-2.5 py-4 text-[11px] leading-relaxed text-muted-foreground">
                    还没有会话。发送第一条消息后会自动保存。
                  </div>
                ) : (
                  sessions.map((session) => {
                    const active = session.id === activeSessionId;
                    return (
                      <button
                        key={session.id}
                        type="button"
                        onClick={() => {
                          setSessionMenuOpen(false);
                          onSelectSession?.(session.id);
                        }}
                        className={cn(
                          "flex w-full items-start gap-2 rounded-lg px-2.5 py-2 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60",
                          active
                            ? "bg-primary/10 text-foreground"
                            : "text-foreground/80 hover:bg-accent hover:text-accent-foreground",
                        )}
                      >
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[11px] font-medium">
                            {session.title}
                          </span>
                          <span className="mt-0.5 block truncate text-[10px] text-muted-foreground">
                            {session.preview || "尚未开始对话"}
                          </span>
                          <span className="mt-1 block text-[9px] text-muted-foreground/75">
                            {session.message_count} 条消息 ·{" "}
                            {formatSessionTime(session.updated_at)}
                          </span>
                        </span>
                        {active && (
                          <Check className="mt-0.5 size-3.5 shrink-0 text-primary" />
                        )}
                      </button>
                    );
                  })
                )}
              </div>
            </div>
          )}

          {executionContinuation ? (
            <div className="mx-3 mt-2 rounded-lg border border-warning/20 bg-warning/[0.07] px-3 py-2.5 sm:mx-4">
              <p className="text-[11px] font-medium text-foreground/90">
                当前模式未授权执行，画布没有被修改
              </p>
              <p className="mt-1 text-[10px] leading-relaxed text-muted-foreground">
                切换后最大影响：{executionContinuation.impact}。
              </p>
              <button
                type="button"
                onClick={onContinueExecution}
                disabled={readOnly || busy}
                className="mt-2 rounded-md bg-warning/15 px-2.5 py-1.5 text-[10px] font-semibold text-warning transition hover:bg-warning/25 disabled:cursor-not-allowed disabled:opacity-50"
              >
                切换为执行并继续
              </button>
            </div>
          ) : null}

          {!hasTimelineContent && (
            <div className="flex min-h-0 flex-1 flex-col items-center justify-center px-6 py-8 text-center">
              <div className="mb-5 flex size-14 items-center justify-center rounded-xl bg-primary/10 text-primary shadow-sm">
                <Bot className="size-7" strokeWidth={1.6} />
              </div>
              <h2 className="max-w-[16rem] text-base font-semibold leading-snug tracking-tight text-foreground">
                创作 Agent，随时可以开始
              </h2>
              <p className="mt-2 max-w-[18rem] text-[13px] leading-relaxed text-muted-foreground">
                描述目标后，我可以帮你改画布、跑节点、整理结果。你也可以先自己加节点。
              </p>
            </div>
          )}

          {/* Keep only a compact, scrollable trace in the docked state. */}
          {hasTimelineContent && (
            <div
              ref={logRef}
              className={cn(
                "min-w-0 space-y-1.5 overflow-x-hidden overflow-y-auto px-4 pt-2.5",
                "min-h-0 flex-1",
              )}
            >
              {toolMessageCount > 0 ? (
                <button
                  type="button"
                  aria-expanded={toolCallsExpanded}
                  onClick={() => setToolCallsExpanded((value) => !value)}
                  className="-mx-1.5 flex w-fit items-center gap-1.5 rounded-[7px] px-1.5 py-1 text-[12px] text-muted-foreground transition-colors hover:bg-accent/60"
                >
                  <ChevronDown
                    className={cn(
                      "size-3 transition-transform duration-200",
                      !toolCallsExpanded && "-rotate-90",
                    )}
                    aria-hidden
                  />
                  <span className="tabular-nums">
                    {toolMessageCount} 次工具调用，{conversationMessageCount}{" "}
                    条消息
                  </span>
                </button>
              ) : null}
              {messages.map((message, index) => {
                const isToolMessage =
                  message.role === "trace" || message.role === "tool";
                if (
                  isToolMessage &&
                  !toolCallsExpanded &&
                  !(message.role === "trace" && message.kind === "thinking")
                )
                  return null;
                if (isToolMessage) {
                  if (message.role === "trace" && message.kind === "thinking") {
                    return (
                      <div key={`thinking-${index}`} className="overflow-hidden">
                        <AgentThinkingTrace
                          label={message.label}
                          text={message.text}
                          details={message.details}
                          status={
                            message.status === "pending" ||
                            message.status === "cancelled" ||
                            message.status === "cached"
                              ? "planned"
                              : message.status
                          }
                        />
                      </div>
                    );
                  }
                  const previousMessage = index > 0 ? messages[index - 1] : null;
                  if (
                    previousMessage?.role === "tool" ||
                    (previousMessage?.role === "trace" &&
                      previousMessage.kind !== "thinking")
                  ) {
                    return null;
                  }
                  const toolMessages = [];
                  for (
                    let toolIndex = index;
                    toolIndex < messages.length;
                    toolIndex += 1
                  ) {
                    const candidate = messages[toolIndex];
                    if (
                      candidate.role === "trace" && candidate.kind === "thinking"
                    )
                      break;
                    if (candidate.role !== "trace" && candidate.role !== "tool")
                      break;
                    toolMessages.push(candidate);
                  }
                  const toolCalls = toolMessages.map((toolMessage) => ({
                    label: toolMessage.label,
                    text: toolMessage.text,
                    details: toolMessage.details,
                    status:
                      toolMessage.status === "pending" ||
                      toolMessage.status === "cancelled" ||
                      toolMessage.status === "cached"
                        ? ("planned" as const)
                        : toolMessage.status,
                  }));
                  return toolCalls.length > 1 ? (
                    <AgentToolGroup
                      key={`tool-group-${index}`}
                      calls={toolCalls}
                    />
                  ) : (
                    <AgentToolChip key={`tool-${index}`} {...toolCalls[0]} />
                  );
                }
                return (
                  <div
                    key={`${message.role}-${index}`}
                    className={cn(
                      "flex text-[13px]",
                      message.role === "user" ? "justify-end" : "justify-start",
                    )}
                  >
                    <div
                      className={cn(
                        "flex min-w-0 max-w-[90%] flex-col",
                        message.role === "user" ? "items-end" : "items-start",
                      )}
                    >
                      <div
                        className={cn(
                          "min-w-0 w-fit max-w-full overflow-hidden rounded-[12px] px-3 py-2.5 leading-relaxed",
                          message.role === "user"
                            ? "rounded-br-sm bg-primary/12 text-foreground"
                            : "rounded-bl-sm bg-muted text-foreground/85",
                        )}
                      >
                        {message.role === "assistant" ? (
                          <StreamingAgentMessage
                            text={message.text}
                            streaming={message.streaming}
                            className="border-0 bg-transparent p-0 shadow-none"
                          />
                        ) : (
                          <MarkdownText text={message.text || "…"} />
                        )}
                      </div>
                      {!message.streaming
                        ? renderCopyButton(message.text, `message-${index}`)
                        : null}
                    </div>
                  </div>
                );
              })}
              {agentReply &&
                !messages.some(
                  (message) =>
                    message.role === "assistant" && message.text === agentReply,
                ) && (
                  <div className="flex gap-2 text-[13px]">
                    {/*<span className="shrink-0 text-[10px] font-semibold text-muted-foreground/55">Agent</span>*/}
                    <div className="flex min-w-0 max-w-[90%] flex-col items-start">
                      <MarkdownText
                        text={agentReply}
                        className="min-w-0 rounded-[12px] bg-muted px-3 py-2.5 leading-relaxed text-foreground/85"
                      />
                      {renderCopyButton(agentReply, "agent-reply")}
                    </div>
                  </div>
                )}
              {toolbarCaption ? (
                busy ? (
                  <AgentThinking
                    label={progressText || "正在处理你的创作目标"}
                    detail={agentStatus ? lifecycle?.detail : undefined}
                  />
                ) : (
                  <div
                    className="agent-execution-status flex items-center gap-2 px-1 py-1.5 text-[11px] text-muted-foreground"
                    title={toolbarCaptionTitle}
                    role="status"
                    aria-live="polite"
                    data-testid="agent-timeline-status"
                  >
                    {statusText ? (
                      <XCircle
                        className="size-3.5 shrink-0 text-destructive"
                        aria-hidden
                      />
                    ) : failureLabel ? (
                      <ShieldAlert
                        className="size-3.5 shrink-0 text-warning"
                        aria-hidden
                      />
                    ) : (
                      <CheckCircle2
                        className="size-3.5 shrink-0 text-[color:var(--success)]"
                        aria-hidden
                      />
                    )}
                    <span
                      className={cn(
                        "min-w-0 truncate",
                        statusText && "text-destructive",
                        !statusText && failureLabel && "text-warning",
                      )}
                    >
                      {toolbarCaption}
                    </span>
                  </div>
                )
              ) : null}
              {agentQuestions.length > 0 && !pendingApproval && (
                <div className="pb-1">
                  <div className="rounded-[14px] border border-warning/20 bg-warning/[0.06] px-3 py-2.5">
                    <p className="text-xs leading-relaxed text-foreground/90">
                      {agentQuestions[0]}
                    </p>
                    {getAgentQuestionOptions(agentQuestions[0], agentQuestionOptions).length > 0 ? (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {getAgentQuestionOptions(
                          agentQuestions[0],
                          agentQuestionOptions,
                        ).map((option) => (
                          <button
                            key={option}
                            type="button"
                            onClick={() => {
                              setDraft(option);
                              answerRef.current?.focus();
                            }}
                            className={cn(
                              "rounded-md border px-2.5 py-1.5 text-left text-[11px] transition",
                              draft === option
                                ? "border-primary/40 bg-primary/10 text-foreground"
                                : "border-border bg-muted text-muted-foreground hover:border-primary/35 hover:bg-primary/[0.06] hover:text-foreground",
                            )}
                            title="选择后可编辑，发送才会确认"
                          >
                            {option}
                          </button>
                        ))}
                      </div>
                    ) : null}
                  </div>
                  <p className="mt-1.5 text-[10px] text-muted-foreground/65">
                    选择一个答案或自行输入，发送后确认
                  </p>
                </div>
              )}
            </div>
          )}

          {pendingApproval ? (
            <div className="relative z-20 mx-3 mb-2 shrink-0 rounded-[14px] border border-warning/25 bg-warning/[0.08] px-3 py-2.5 shadow-[0_8px_20px_rgb(0_0_0/0.18)]">
              <p className="max-h-20 overflow-y-auto text-[12px] leading-relaxed text-foreground/90">
                {agentQuestions[0] ||
                  "Agent 请求执行需要额外权限，请确认是否继续。"}
              </p>
              <p className="mt-1.5 text-[10px] text-muted-foreground/75">
                确认仅对当前操作与画布版本生效；发送失败时可直接重试
              </p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => submitApproval("approve")}
                  disabled={readOnly || busy}
                  className="rounded-md border border-primary/40 bg-primary/10 px-2.5 py-1.5 text-left text-[11px] text-foreground transition hover:bg-primary/18 disabled:opacity-40"
                >
                  {agentQuestionOptions[0] || "确认并继续"}
                </button>
                <button
                  type="button"
                  onClick={() => submitApproval("reject")}
                  disabled={readOnly || busy}
                  className="rounded-md border border-border bg-muted px-2.5 py-1.5 text-left text-[11px] text-muted-foreground transition hover:border-destructive/35 hover:text-foreground disabled:opacity-40"
                >
                  {agentQuestionOptions[1] || "取消操作"}
                </button>
              </div>
            </div>
          ) : null}

          {/* The composer follows the reference's two-level rhythm: starters,
              then one focused input with tools anchored along its lower edge. */}
          <div className="mx-3 mb-3 mt-auto flex min-h-0 flex-col rounded-xl">
            {startersVisible && !pendingApproval && (
              <div className="mb-1 flex min-h-11 items-center gap-1.5 rounded-xl bg-muted/45 px-2 py-1.5">
                <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
                  {EMPTY_AGENT_STARTERS.map((starter) => (
                    <button
                      key={starter.id}
                      type="button"
                      onClick={() => {
                        if (readOnly) return;
                        setDraft(starter.draft);
                        answerRef.current?.focus();
                      }}
                      disabled={readOnly}
                      className="flex h-8 shrink-0 items-center gap-2 rounded-[10px] border border-border/70 bg-background/80 px-3 text-[12px] font-medium text-foreground/85 transition hover:border-primary/35 hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-45"
                    >
                      {starter.id === "polish" ? (
                        <WandSparkles className="size-3.5" aria-hidden />
                      ) : (
                        <ListChecks className="size-3.5" aria-hidden />
                      )}
                      {starter.label}
                    </button>
                  ))}
                </div>
                <button
                  type="button"
                  onClick={() => setStartersVisible(false)}
                  className="flex size-8 shrink-0 items-center justify-center rounded-[10px] text-muted-foreground transition hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  title="隐藏快捷建议"
                  aria-label="隐藏快捷建议"
                >
                  <X className="size-4" />
                </button>
              </div>
            )}
            <div
              className={cn(
                "relative flex flex-col overflow-visible rounded-[12px] bg-background transition focus-within:ring-2 focus-within:ring-primary/15",
              )}
            >
              <input
                ref={fileRef}
                type="file"
                accept="image/jpeg,image/png,image/webp,application/pdf,text/html,text/markdown,text/plain,application/json,text/csv,.pdf,.html,.htm,.md,.markdown,.txt,.json,.csv"
                multiple
                disabled={readOnly}
                className="hidden"
                onChange={(e) => {
                  if (e.target.files?.length) onUpload(e.target.files);
                  e.target.value = "";
                }}
              />
              {readOnly && !accessPending && (
                <p
                  data-testid="agent-read-only"
                  className="px-3.5 pt-3 text-[11px] font-medium text-muted-foreground"
                >
                  查看者只能浏览 Agent 记录，无法发送消息或操作节点
                </p>
              )}
              <AutoTextarea
                ref={answerRef}
                placeholder={
                  accessPending
                    ? "正在校验项目权限…"
                    : readOnly
                    ? "当前项目为只读模式"
                    : agentQuestions.length > 0
                      ? "回答 Agent 的追问，或继续补充你的目标…"
                      : "描述你想完成的任务，Agent 会与画布一起协作…"
                }
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                minRows={1}
                maxRows={expanded ? 10 : 8}
                className={cn(
                  "resize-none border-none bg-transparent px-3.5 pb-2.5 pt-3 text-[14px] leading-relaxed shadow-none placeholder:whitespace-nowrap placeholder:overflow-hidden placeholder:text-ellipsis placeholder:text-muted-foreground/65 focus-visible:outline-none focus-visible:ring-0",
                  expanded
                    ? "min-h-0 px-4 pb-3 pt-3"
                    : "min-h-0",
                )}
                disabled={readOnly || busy}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    submitMessage();
                  }
                }}
              />

              {imageList.length > 0 || documentAttachments.length > 0 ? (
                <div className="mx-2 flex items-center gap-1.5 overflow-x-auto rounded-xl bg-muted/45 px-2 py-1.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
                  <ReferenceStack
                    size="sm"
                    references={imageList.slice(0, 5).map((uri, index) => ({
                      id: `composer:${index}:${uri}`,
                      source: uri,
                      url: mediaUriUrl(uri),
                      label: `参考图 ${index + 1}`,
                      removable: true,
                    }))}
                    onPreview={(reference) =>
                      setPreviewUri(reference.source || reference.url)
                    }
                    onRemove={(reference) => {
                      if (!reference.source) return;
                      onChange(
                        "images",
                        imageList
                          .filter((uri) => uri !== reference.source)
                          .join("\n"),
                      );
                    }}
                  />
                  {documentAttachments.map((attachment) => (
                    <div
                      key={attachment.uri}
                      className="flex h-8 max-w-40 shrink-0 items-center gap-1 rounded-lg bg-muted pl-2 pr-1 text-[10px] text-foreground/80"
                      title={attachment.name}
                    >
                      <FileText className="size-3.5 shrink-0 text-primary" />
                      <span className="truncate">{attachment.name}</span>
                      <button
                        type="button"
                        className="flex size-6 shrink-0 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                        onClick={() =>
                          onChange(
                            "attachments",
                            form.attachments.filter(
                              (item) => item.uri !== attachment.uri,
                            ),
                          )
                        }
                        aria-label={`移除附件 ${attachment.name}`}
                      >
                        <XCircle className="size-3.5" />
                      </button>
                    </div>
                  ))}
                  {imageList.length > 5 ? (
                    <span className="shrink-0 text-[10px] text-muted-foreground">
                      +{imageList.length - 5}
                    </span>
                  ) : null}
                </div>
              ) : null}

              {/* Input tools only: runtime feedback belongs to the timeline above. */}
              <div
                className="flex shrink-0 items-center gap-1 px-2.5 pb-2 pt-2"
                data-testid="agent-composer-toolbar"
              >
                <button
                  type="button"
                  onClick={() => fileRef.current?.click()}
                  disabled={readOnly || uploading || busy}
                  className={cn(
                    "flex size-9 shrink-0 items-center justify-center rounded-xl text-muted-foreground transition hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-40",
                    (imageList.length > 0 || documentAttachments.length > 0) &&
                      "bg-primary/10 text-primary",
                  )}
                  title="添加附件（图片、PDF、HTML、Markdown、文本）"
                  aria-label="添加附件"
                >
                  {uploading ? (
                    <Loader2 className="size-[18px] animate-spin" />
                  ) : (
                    <Plus className="size-[18px]" strokeWidth={1.8} />
                  )}
                </button>

                {/* Skill remains one tap away, matching the reference's lower tool row. */}
                <div className="relative shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      if (busy || skillBusy) return;
                      setSessionMenuOpen(false);
                      setMoreMenuOpen(false);
                      const next = !skillMenuOpen;
                      setSkillMenuOpen(next);
                      if (next) onPrepareSkillMenu?.();
                    }}
                    disabled={
                      readOnly || busy || skillBusy || !skillProjectReady
                    }
                    className={cn(
                      "flex size-9 items-center justify-center rounded-xl transition hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-40",
                      skillBinding?.name
                        ? "bg-primary/12 text-primary"
                        : "text-muted-foreground hover:text-foreground",
                    )}
                    title={
                      !skillProjectReady
                        ? "请先打开或创建项目后再绑定 Skill"
                        : skillBinding?.name
                          ? `当前 Skill：${skillBinding.name} v${skillBinding.version ?? "?"}`
                          : "选择已发布的 Creative Skill"
                    }
                    aria-label="选择 Skill"
                    aria-expanded={skillMenuOpen}
                  >
                    {skillBusy ? (
                      <Loader2 className="size-[18px] animate-spin opacity-70" />
                    ) : (
                      <GraduationCap
                        className="size-[18px]"
                        strokeWidth={1.8}
                      />
                    )}
                  </button>
                  {skillMenuOpen && (
                    <div className="animate-spawn-pop absolute bottom-full left-0 z-50 mb-1.5 w-72 overflow-hidden rounded-xl border border-border bg-popover text-popover-foreground shadow-2xl shadow-black/50 backdrop-blur-xl">
                      <div className="flex items-center justify-between border-b border-border px-2.5 py-1.5">
                        <span className="flex items-center gap-1.5 text-[11px] font-medium">
                          <SkillIcon
                            className="size-3.5 text-primary"
                            strokeWidth={1.9}
                          />
                          已发布 Skill
                        </span>
                        <button
                          type="button"
                          className="rounded p-0.5 text-muted-foreground hover:bg-accent hover:text-accent-foreground"
                          onClick={() => setSkillMenuOpen(false)}
                          aria-label="关闭"
                        >
                          <X className="size-3.5" />
                        </button>
                      </div>
                      <div className="max-h-52 overflow-y-auto p-1">
                        {!skillProjectReady ? (
                          <p className="px-2 py-3 text-center text-[11px] text-muted-foreground">
                            请先打开项目，或在画布上运行/发送消息以创建项目。
                          </p>
                        ) : skillLoading || skillBusy ? (
                          <p className="px-2 py-3 text-center text-[11px] text-muted-foreground">
                            <Loader2 className="mr-1 inline size-3 animate-spin" />
                            {skillBusy && !skillLoading
                              ? "准备会话…"
                              : "加载 Skill…"}
                          </p>
                        ) : skillOptions.filter(
                            (s) =>
                              s.status === "active" ||
                              (s.current_version ?? 0) > 0,
                          ).length === 0 ? (
                          <div className="space-y-1.5 px-2 py-3 text-center">
                            <p className="text-[11px] text-muted-foreground">
                              暂无已发布 Skill。请到「Skill」页发布版本。
                            </p>
                            <button
                              type="button"
                              className="text-[11px] font-medium text-primary hover:underline"
                              onClick={() => {
                                setSkillMenuOpen(false);
                                onPrepareSkillMenu?.();
                              }}
                            >
                              重新加载
                            </button>
                          </div>
                        ) : (
                          skillOptions
                            .filter(
                              (skill) =>
                                skill.status === "active" ||
                                (skill.current_version ?? 0) > 0,
                            )
                            .map((skill) => (
                              <button
                                key={skill.id}
                                type="button"
                                className={cn(
                                  "flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left transition hover:bg-accent hover:text-accent-foreground",
                                  skillBinding?.skill_id === skill.id &&
                                    "bg-primary/10",
                                )}
                                onClick={() => {
                                  onSelectSkill?.(skill.id);
                                  setSkillMenuOpen(false);
                                }}
                              >
                                <SkillIcon
                                  className="mt-0.5 size-3.5 shrink-0 text-primary"
                                  strokeWidth={1.9}
                                />
                                <span className="min-w-0 flex-1">
                                  <span className="block truncate text-[12px] font-medium text-foreground">
                                    {skill.name}
                                  </span>
                                  <span className="block text-[10px] text-muted-foreground">
                                    v{skill.current_version}
                                    {skill.description
                                      ? ` · ${skill.description.slice(0, 40)}`
                                      : ""}
                                  </span>
                                </span>
                              </button>
                            ))
                        )}
                      </div>
                      {skillBinding?.skill_id && (
                        <button
                          type="button"
                          className="w-full border-t border-border px-2.5 py-1.5 text-left text-[11px] text-muted-foreground hover:bg-accent hover:text-accent-foreground"
                          onClick={() => {
                            onClearSkill?.();
                            setSkillMenuOpen(false);
                          }}
                        >
                          取消绑定
                        </button>
                      )}
                    </div>
                  )}
                </div>

                <div className="min-w-0 flex-1" aria-hidden="true" />

                {/* Low-frequency model and permission controls stay together. */}
                <div className="relative shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      setSessionMenuOpen(false);
                      setSkillMenuOpen(false);
                      setMoreMenuOpen((open) => !open);
                    }}
                    disabled={readOnly || busy}
                    className="flex size-9 items-center justify-center rounded-xl text-muted-foreground transition hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-40"
                    title={`Agent 设置，当前权限：${currentExecutionMode.label}`}
                    aria-label={`打开 Agent 设置，当前权限：${currentExecutionMode.label}`}
                    aria-expanded={moreMenuOpen}
                  >
                    <Settings2 className="size-[18px]" strokeWidth={1.8} />
                  </button>
                  {moreMenuOpen && (
                    <div
                      className={cn(
                        "animate-spawn-pop z-50 rounded-xl border border-border bg-popover text-popover-foreground shadow-2xl shadow-black/35 backdrop-blur-xl",
                        compactViewport
                          ? "fixed inset-x-4 bottom-4 w-auto origin-bottom"
                          : "absolute bottom-full right-0 mb-2 w-[min(20rem,calc(100vw-2rem))] origin-bottom-right",
                      )}
                    >
                      <div className="border-b border-border px-3 py-2.5">
                        <div className="flex items-center justify-between gap-3">
                          <p className="text-[12px] font-medium text-foreground/90">
                            Agent 设置
                          </p>
                          <span className="text-[10px] text-muted-foreground">
                            {currentExecutionMode.label}
                          </span>
                        </div>
                        <Select
                          variant="toolbar"
                          menuPlacement="bottom"
                          className="mt-2 w-full rounded-lg bg-muted/65 p-1"
                          value={selectedAgentModel?.value || ""}
                          onChange={(value) => {
                            const selected = agentModelOptions.find(
                              (option) => option.value === value,
                            );
                            if (selected) {
                              onLlmSelectionChange?.({
                                provider: selected.provider,
                                model: selected.model,
                              });
                            }
                          }}
                          disabled={busy || agentModelOptions.length === 0}
                          placeholder="无模型"
                          title={
                            selectedAgentModel
                              ? `${selectedAgentModel.providerLabel} · ${selectedAgentModel.model}`
                              : "没有已配置并可用的 LLM 模型"
                          }
                          ariaLabel="选择 Agent 模型"
                          options={
                            agentModelOptions.length === 0
                              ? [{ value: "", label: "无模型", disabled: true }]
                              : agentModelOptions.map((option) => ({
                                  value: option.value,
                                  label: option.model,
                                }))
                          }
                        />
                      </div>
                      <div className="border-b border-border px-3 py-2 text-[11px] font-medium text-muted-foreground">
                        权限范围
                      </div>
                      <div className="space-y-0.5 p-1.5" role="menu">
                        {EXECUTION_MODE_OPTIONS.map((option) => {
                          const ModeIcon = option.Icon;
                          const active = option.value === executionMode;
                          const elevated = option.value === "execute";
                          return (
                            <button
                              key={option.value}
                              type="button"
                              role="menuitemradio"
                              aria-checked={active}
                              className={cn(
                                "flex w-full items-start gap-2.5 rounded-md px-2.5 py-1.5 text-left transition hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
                                elevated
                                  ? "text-warning hover:text-warning"
                                  : "text-foreground hover:text-accent-foreground",
                              )}
                              onClick={() => {
                                onExecutionModeChange?.(option.value);
                                setMoreMenuOpen(false);
                              }}
                            >
                              <ModeIcon
                                className={cn(
                                  "mt-0.5 size-4 shrink-0",
                                  elevated
                                    ? "text-warning"
                                    : active
                                      ? "text-primary"
                                      : "text-muted-foreground",
                                )}
                                strokeWidth={1.8}
                              />
                              <span className="min-w-0 flex-1">
                                <span className="flex items-center justify-between gap-2 text-[12px] font-medium leading-4">
                                  <span>{option.label}</span>
                                  {active ? (
                                    <Check
                                      className={cn(
                                        "size-3.5 shrink-0",
                                        elevated
                                          ? "text-warning"
                                          : "text-foreground",
                                      )}
                                      strokeWidth={2}
                                    />
                                  ) : null}
                                </span>
                                <span
                                  className={cn(
                                    "block text-[10px] leading-[1.35]",
                                    elevated
                                      ? "text-warning/80"
                                      : "text-muted-foreground",
                                  )}
                                >
                                  {option.description}
                                </span>
                              </span>
                            </button>
                          );
                        })}
                      </div>
                      {showReleaseAction ? (
                        <button
                          type="button"
                          disabled={agentReleaseBusy}
                          className="mx-1.5 mb-1.5 flex w-[calc(100%-0.75rem)] items-center rounded-md border border-warning/20 px-3 py-2 text-left text-[11px] text-warning transition hover:bg-warning/10 disabled:opacity-50"
                          onClick={() => {
                            onReleaseStuckAgent?.();
                            setMoreMenuOpen(false);
                          }}
                        >
                          {agentReleaseBusy
                            ? "停止中…"
                            : agentRunStatus === "waiting_task" ||
                                agentRunStatus === "resume_pending"
                              ? "停止后台 Agent"
                              : "释放卡住的 Agent"}
                        </button>
                      ) : null}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={canStop ? onStop : submitMessage}
                  disabled={
                    readOnly ||
                    (canStop ? !onStop : !draft.trim() || agentExecuting)
                  }
                  className="group flex size-10 shrink-0 items-center justify-center rounded-xl text-primary-foreground transition hover:-translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:pointer-events-none disabled:translate-y-0"
                  aria-label={
                    canStop
                      ? "终止 Agent 执行"
                      : agentQuestions.length > 0
                        ? "回答 Agent"
                        : "发送给 Agent"
                  }
                  title={
                    canStop
                      ? "终止 Agent 执行，终止后可重新发送"
                      : agentQuestions.length > 0
                        ? "回答 Agent"
                        : agentExecuting
                          ? "Agent 正在执行，可先终止当前运行"
                          : "发送给 Agent"
                  }
                >
                  <span
                    className={cn(
                      "flex size-8 items-center justify-center rounded-full transition",
                      canStop || draft.trim()
                        ? "bg-primary text-primary-foreground group-hover:bg-primary/90"
                        : "bg-muted text-muted-foreground",
                    )}
                  >
                    {canStop ? (
                      <Square
                        className="size-[18px] fill-current"
                        strokeWidth={1.8}
                      />
                    ) : (
                      <ArrowUp className="size-[18px]" strokeWidth={1.8} />
                    )}
                  </span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Click-to-preview lightbox for uploaded references / attachments. */}
      {previewUri && (
        <div
          className="pointer-events-auto fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-6 backdrop-blur-sm"
          onClick={() => setPreviewUri(null)}
        >
          <img
            src={
              previewUri.startsWith("http") || previewUri.startsWith("/")
                ? previewUri
                : mediaUriUrl(previewUri)
            }
            alt="参考图预览"
            className="max-h-full max-w-full rounded-lg object-contain shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          />
        </div>
      )}
    </>
  );
}
