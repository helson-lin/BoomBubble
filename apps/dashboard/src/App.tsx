import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  ArrowLeft,
  AudioLines,
  Bot,
  Eye,
  FileText,
  Film,
  Image as ImageIcon,
  Layers3,
  Loader2,
  Lock,
  Map as MapIcon,
  Minus,
  Plus,
  RotateCcw,
  Scissors,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  Navigate,
  Route,
  Routes,
  useNavigate,
  useParams,
  useLocation,
} from "react-router-dom";

import { Button } from "@/components/ui/button";
import { InlineTitle } from "@/components/ui/inline-title";
import { AuthGate } from "@/components/auth/AuthGate";
import { LoginPage } from "@/components/auth/LoginPage";
import { ProjectsPanel } from "@/components/shell/ProjectsPanel";
import { LazyChunkBoundary } from "@/components/ui/lazy-chunk-boundary";
import type {
  AgentComposerSendOptions,
  AgentToolCall,
  ComposerForm,
} from "@/components/canvas/ComposerBar";
import {
  CanvasMinimap,
  type MinimapEdge,
  type MinimapNode,
} from "@/components/canvas/CanvasMinimap";
import {
  INSPECTOR_GAP,
  INSPECTOR_W,
  NodeInspector,
} from "@/components/canvas/NodeInspector";
import {
  type NodeMediaPreview,
  type NodeVisualStatus,
} from "@/components/canvas/PipelineNode";
import { AgentCanvasNodes } from "@/components/canvas/AgentCanvasNodes";
import { FreeNodeCard } from "@/components/canvas/FreeNodeCard";
import type {
  TimelineEditorClip,
  TimelineExportState,
} from "@/components/canvas/CanvasTimelineEditor";
import { TimelineEditorPage } from "@/components/canvas/TimelineEditorPage";
import {
  NodeContextToolbar,
  type NodeContextAction,
} from "@/components/canvas/NodeContextToolbar";
import { NodeGenerationOverlay } from "@/components/canvas/NodeGenerationOverlay";
import { VariantStackOverlay } from "@/components/canvas/VariantStackOverlay";
import {
  CanvasConflictBanner,
  CanvasExecutionConfirm,
  CanvasP0Controls,
} from "@/components/canvas/CanvasP0Controls";
import {
  FreeNodeInspector,
  TextNodeAiAssistant,
  type FreeNodeReference,
} from "@/components/canvas/FreeNodeInspector";
import { MediaLightbox } from "@/components/ui/media-player";
import {
  FREE_NODE_H,
  FREE_NODE_W,
  canConnect,
  connectBlockedReason,
  createContextNode,
  createFreeNode,
  createImportedAudioNode,
  createImportedMediaNode,
  createKeyframeMediaNodes,
  freeNodeHeight,
  freeNodePortPosition,
  freeNodeWidth,
  isDocumentNodeKind,
  isMediaAssetNode,
  wiredUpstreamText,
  type FreeEdge,
  type FreeGraph,
  type FreeNode,
  type FreeNodeKind,
  type FreeNodeOperationConfig,
} from "@/lib/freeCanvas";
import { buildTimelineEditorAudioClips, buildTimelineEditorClips } from "@/lib/timelineEditorModel";
import {
  canvasGraphRevision,
  hasMissingRecoveredMedia,
  isCanvasHydrationComplete,
  mergeProfessionalDocumentResults,
  normalizeFreeGraph,
  selectFreeGraphRecovery,
  selectDisplayedFreeGraph,
  selectFreeGraphForRefresh,
  upsertFreeGraphNode,
} from "@/lib/canvasGraphHydration";
import { preferredVideoParameters } from "@/lib/videoModelCapabilities";
import { resolveCanvasPorts } from "@/lib/canvasPorts";
import { AppSidebar, type NavKey } from "@/components/shell/AppSidebar";
import type { ReferenceStackItem } from "@/components/ui/reference-stack";
import {
  artifactContentUrl,
  cancelCanvasTask,
  createAgentSession,
  createVideoJob,
  deleteAsset,
  deleteVideoJob,
  getJobArtifacts,
  bindAgentSessionSkill,
  getAgentSession,
  getFreeGraph,
  getVideoJob,
  getCurrentUser,
  logout,
  isPreviewableMedia,
  listAssets,
  listAgentSessions,
  listCanvasTasks,
  listCreativeSkills,
  listProjects,
  listMediaModels,
  listFreeGraphVersions,
  listProviderConfigs,
  listTemplates,
  mediaUriUrl,
  renameVideoJob,
  unbindAgentSessionSkill,
  restoreFreeGraphVersion,
  rerunVideoJob,
  retryCanvasTask,
  enqueueCanvasTasks,
  estimateFreeNodes,
  extractVideoKeyframes,
  saveFreeGraph,
  releaseAgentRun,
  streamAgentMessage,
  uploadAgentAttachments,
  uploadProductImages,
  uploadCanvasMedia,
  type AgentLlmSelection,
  type AgentApprovalRequest,
  type AgentExecutionMode,
  type AgentRunHistory,
  type AgentStreamEvent,
  type AgentSessionMessage,
  type AgentSessionSummary,
  type ArtifactOut,
  type AssetItem,
  type JobStatusResponse,
  type MediaModelItem,
  type MediaChannelItem,
  type LlmChannelItem,
  type ProviderConfigItem,
  type ProjectSummary,
  type TaskSummary,
  type TemplateItem,
  type CanvasGraphVersion,
  type CanvasTaskActivity,
  type CreativeSkillBindingSummary,
  type CreativeSkillSummary,
} from "@/lib/api";
import { findRecoverableAgentPrompt } from "@/lib/agentHistory";
import {
  AGENT_PANEL_OPEN_STORAGE_KEY,
  agentQuestionOptions as normalizeAgentQuestionOptions,
  executionContinuationForEvent,
  initialAgentPanelOpen,
} from "@/lib/agentPresentation";
import { useAgentRunController } from "@/hooks/useAgentRunController";
import {
  resolveAgentCanvasView,
  shouldShowCanvasEmptyState,
} from "@/lib/agentCanvasView";
import { message } from "@/lib/message";
import {
  rerunCanvasHistory,
  restoreCanvasHistoryResult,
} from "@/lib/canvasHistory";
import {
  canvasCancellationMessage,
  canvasRetryMessage,
  canvasTaskFailureText,
  canvasTaskPollDelay,
  canSubmitCanvasTasks,
  createCanvasClientRequestId,
  markCanvasTasksOffline,
  reconcileCanvasNodeTaskStates,
  reconcileCanvasTasks,
  type CanvasTaskActivityState,
} from "@/lib/canvasTasks";
import {
  CanvasPersistenceConflictError,
  CanvasPersistenceController,
  type CanvasPersistenceSnapshot,
} from "@/lib/canvasPersistence";
import {
  createEditableSnapshot,
  executionOrder,
  mergeServerRuntimeGraph,
  readLocalSnapshot,
  restoreEditableSnapshot,
  unknownEstimate,
  writeLocalSnapshot,
  type CanvasEditableSnapshot,
  type CanvasEstimate,
  type CanvasP0Node,
  type FreeNodeRunRecord,
} from "@/lib/canvasP0";
import {
  CANVAS_NODES,
  type CanvasNodeDef,
  ZOOM_MAX,
  ZOOM_MIN,
  ZOOM_STEP,
  canvasSize,
  defaultNodeLayout,
  nodeSize,
  nodePosition,
  taskArtifacts,
  type NodePos,
} from "@/lib/pipeline";

const AssetsPanel = lazy(async () => {
  const module = await import("@/components/shell/AssetsPanel");
  return { default: module.AssetsPanel };
});
const SkillsPanel = lazy(async () => {
  const module = await import("@/components/shell/SkillsPanel");
  return { default: module.SkillsPanel };
});
const ProviderSettingsPanel = lazy(async () => {
  const module = await import("@/components/shell/ProviderSettingsPanel");
  return { default: module.ProviderSettingsPanel };
});
const ComposerBar = lazy(async () => {
  const module = await import("@/components/canvas/ComposerBar");
  return { default: module.ComposerBar };
});
function PanelLoadingFallback() {
  return (
    <div className="flex h-full items-center justify-center gap-2 text-xs text-muted-foreground">
      <Loader2 className="size-4 animate-spin" />
      正在载入…
    </div>
  );
}

// Generic plan-step labels for the Agent tool-call timeline; registered
// capabilities reuse the CANVAS_NODES titles.
const GENERIC_STEP_LABELS: Record<string, string> = {
  understand_request: "理解需求",
  gather_context: "收集上下文",
  research: "调研分析",
  create: "内容创作",
  review: "评审复核",
};

function skillAvailabilityMessage(availability: string): string {
  switch (availability) {
    case "disabled":
      return "当前会话绑定的 Skill 已禁用，请取消绑定或重新选择已发布版本。";
    case "deleted":
      return "当前会话绑定的 Skill 已删除，请取消绑定或重新选择。";
    case "invalid_assets":
      return "当前会话绑定的 Skill 参考素材/封面已失效，请到 Skill 页更新后重新绑定。";
    case "invalid_configuration":
      return "当前会话绑定的 Skill 配置已失效（例如默认模型不可用），请到 Skill 页修复后重新发布并绑定。";
    case "private":
      return "当前会话绑定了他人的私有 Skill，你无法使用。请取消绑定或选择自己的 Skill。";
    default:
      return `当前会话绑定的 Skill 不可用（${availability}），请取消绑定后重新选择。`;
  }
}

function startedAsPromptDesign(metadata: Record<string, unknown>): boolean {
  const history = Array.isArray(metadata.agent_messages)
    ? metadata.agent_messages
    : [];
  const firstUser = history.find((item): item is Record<string, unknown> =>
    Boolean(
      item &&
      typeof item === "object" &&
      (item as Record<string, unknown>).role === "user",
    ),
  );
  const text = String(firstUser?.content || "").toLowerCase();
  return (
    (text.includes("提示词") || text.includes("prompt")) &&
    ["设计", "写", "优化", "改写", "输出", "帮我"].some((marker) =>
      text.includes(marker),
    )
  );
}

// defaultNodeLayout used for drag + reset
import { cn } from "@/lib/utils";

const LAYOUT_KEY = (id: string) => `boombuble.canvas.layout.${id || "draft"}`;
const HIDDEN_KEY = (id: string) => `boombuble.canvas.hidden.${id || "draft"}`;
const FREE_KEY = (id: string) => `boombuble.canvas.free.${id || "draft"}`;
const TITLES_KEY = (id: string) => `boombuble.canvas.titles.${id || "draft"}`;
const ZOOM_KEY = "boombuble.canvas.zoom";

function loadLayout(projectKey: string): Record<string, NodePos> {
  const base = defaultNodeLayout();
  try {
    const raw = localStorage.getItem(LAYOUT_KEY(projectKey));
    if (!raw) return base;
    const parsed = JSON.parse(raw) as Record<string, NodePos>;
    return { ...base, ...parsed };
  } catch {
    return base;
  }
}

function saveLayout(projectKey: string, layout: Record<string, NodePos>) {
  try {
    localStorage.setItem(LAYOUT_KEY(projectKey), JSON.stringify(layout));
  } catch {
    /* ignore */
  }
}

function loadFreeGraph(projectKey: string): {
  nodes: FreeNode[];
  edges: FreeEdge[];
} {
  try {
    const raw = localStorage.getItem(FREE_KEY(projectKey));
    if (raw) {
      return normalizeFreeGraph(JSON.parse(raw), projectKey);
    }
  } catch {
    /* ignore */
  }
  return { nodes: [], edges: [] };
}

function loadRecoveredFreeGraph(projectKey: string): {
  graph: FreeGraph;
  revision: number;
  dirty: boolean;
  source: "snapshot" | "legacy" | "none";
} {
  const recovery = readLocalSnapshot(projectKey);
  const snapshotGraph = recovery
    ? normalizeFreeGraph(recovery.graph, projectKey)
    : null;
  const legacyGraph = loadFreeGraph(projectKey);
  return selectFreeGraphRecovery({
    snapshotGraph,
    snapshotRevision: recovery?.revision,
    snapshotDirty: recovery?.dirty,
    legacyGraph,
  });
}

function loadHiddenNodes(projectKey: string): string[] {
  try {
    const v = localStorage.getItem(HIDDEN_KEY(projectKey));
    if (v) {
      const arr = JSON.parse(v) as unknown;
      if (Array.isArray(arr)) return arr.map(String);
    }
  } catch {
    /* ignore */
  }
  return [];
}

function loadNodeTitles(projectKey: string): Record<string, string> {
  try {
    const v = localStorage.getItem(TITLES_KEY(projectKey));
    if (v) {
      const obj = JSON.parse(v) as unknown;
      if (obj && typeof obj === "object") return obj as Record<string, string>;
    }
  } catch {
    /* ignore */
  }
  return {};
}

function loadZoom(): number {
  try {
    const z = Number(localStorage.getItem(ZOOM_KEY));
    if (Number.isFinite(z) && z >= ZOOM_MIN && z <= ZOOM_MAX) return z;
  } catch {
    /* ignore */
  }
  return 1;
}

const DEFAULT_FORM: ComposerForm = {
  product_id: "",
  product_name: "",
  price: "",
  category: "",
  selling_points: "",
  pain_points: "",
  target_audience: "",
  images: "",
  attachments: [],
  platform: "",
  style: "",
  template_id: "",
  hook_type: "",
  image_model: "",
  video_model: "",
  duration_sec: "",
  variant_count: "1",
  tts_enabled: false,
  cta: "",
  discount_text: "",
};

function lines(value: string): string[] {
  return value
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
}

function resolveNodeStatus(
  nodeId: string,
  job: JobStatusResponse | null,
  taskMap: Map<string, TaskSummary>,
): NodeVisualStatus {
  if (nodeId === "input") {
    if (!job) return "idle";
    return "success";
  }
  if (nodeId === "output") {
    if (!job) return "idle";
    if (
      job.status === "READY" ||
      job.status === "PLANNED" ||
      job.status === "PUBLISHED"
    )
      return "ready";
    if (job.status.startsWith("FAILED")) return "failed";
    if (job.tasks.some((t) => t.status === "running")) return "active";
    return "pending";
  }
  const t = taskMap.get(nodeId);
  if (!t) return job ? "pending" : "idle";
  return t.status;
}

function navFromPath(pathname: string): NavKey {
  if (pathname.startsWith("/assets")) return "assets";
  if (pathname.startsWith("/skills")) return "skills";
  if (pathname.startsWith("/settings")) return "settings";
  if (/^\/projects\/[^/]+\/edit$/.test(pathname)) return "canvas";
  // /projects/:id or /projects/new → smart canvas
  if (/^\/projects\/[^/]+/.test(pathname)) return "canvas";
  return "projects";
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<Navigate to="/projects" replace />} />
      <Route
        path="/projects"
        element={
          <AuthGate>
            <DashboardShell />
          </AuthGate>
        }
      />
      <Route
        path="/projects/new"
        element={
          <AuthGate>
            <DashboardShell />
          </AuthGate>
        }
      />
      <Route
        path="/projects/:projectId"
        element={
          <AuthGate>
            <DashboardShell />
          </AuthGate>
        }
      />
      <Route
        path="/projects/:projectId/edit"
        element={
          <AuthGate>
            <DashboardShell />
          </AuthGate>
        }
      />
      <Route
        path="/assets"
        element={
          <AuthGate>
            <DashboardShell />
          </AuthGate>
        }
      />
      <Route
        path="/skills"
        element={
          <AuthGate>
            <DashboardShell />
          </AuthGate>
        }
      />
      <Route
        path="/settings/providers"
        element={
          <AuthGate>
            <DashboardShell />
          </AuthGate>
        }
      />
      <Route path="*" element={<Navigate to="/projects" replace />} />
    </Routes>
  );
}

function DashboardShell() {
  const navigate = useNavigate();
  const location = useLocation();
  const { projectId: routeProjectId } = useParams<{ projectId?: string }>();
  const nav = navFromPath(location.pathname);
  const isTimelineEditor = /^\/projects\/[^/]+\/edit$/.test(location.pathname);
  const isNewProject = location.pathname === "/projects/new";
  const routeJobId =
    routeProjectId && routeProjectId !== "new" ? routeProjectId : "";
  // Updated synchronously by project-opening actions so an in-flight refresh
  // from the previous project can never replace the newly selected canvas.
  const activeProjectIdRef = useRef(routeJobId);
  // Project navigation changes the route key before the incoming graph is
  // installed. A null value is the write barrier for that transition.
  const canvasHydrationKeyRef = useRef<string | null>(routeJobId || null);
  // Every ordinary server refresh gets a monotonically increasing token. This
  // keeps a slower visibility/task poll from applying an older graph after a
  // newer refresh has already completed for the same project.
  const canvasRefreshSequenceRef = useRef(0);
  // A refresh can outlive a project switch even when the route eventually
  // points back to the same project id. Keep a separate project epoch so a
  // late response from the previous hydration pass cannot write into the new
  // canvas during that transition.
  const canvasProjectEpochRef = useRef(0);

  const activateProjectTarget = useCallback((projectId: string) => {
    if (activeProjectIdRef.current === projectId) return;
    activeProjectIdRef.current = projectId;
    canvasProjectEpochRef.current += 1;
    canvasRefreshSequenceRef.current += 1;
  }, []);

  const [form, setForm] = useState<ComposerForm>(DEFAULT_FORM);
  const [jobId, setJobId] = useState(routeJobId);
  const [job, setJob] = useState<JobStatusResponse | null>(null);
  const projectCanWriteRef = useRef(!routeJobId);
  const [projectCanWrite, setProjectCanWrite] = useState(!routeJobId);
  const [projectAccessRole, setProjectAccessRole] = useState<string | null>(
    null,
  );
  const [canvasTitle, setCanvasTitle] = useState("未命名项目");
  const [artifacts, setArtifacts] = useState<ArtifactOut[]>([]);
  const [loggingOut, setLoggingOut] = useState(false);
  const [currentUserRole, setCurrentUserRole] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [agentQuestions, setAgentQuestions] = useState<string[]>([]);
  const [agentQuestionOptions, setAgentQuestionOptions] = useState<string[]>(
    [],
  );
  const [agentPendingApproval, setAgentPendingApproval] =
    useState<AgentApprovalRequest | null>(null);
  const [agentExecutionMode, setAgentExecutionMode] =
    useState<AgentExecutionMode>("analyze");
  const [agentReply, setAgentReply] = useState<string | null>(null);
  const [agentPanelOpen, setAgentPanelOpen] = useState(() => {
    try {
      return initialAgentPanelOpen(
        localStorage.getItem(AGENT_PANEL_OPEN_STORAGE_KEY),
        window.innerWidth,
      );
    } catch {
      return window.innerWidth >= 768;
    }
  });
  const [agentComposerLoaded, setAgentComposerLoaded] =
    useState(agentPanelOpen);
  const [agentSessions, setAgentSessions] = useState<AgentSessionSummary[]>([]);
  const [activeAgentSessionId, setActiveAgentSessionId] = useState<
    string | null
  >(null);
  const activeAgentSessionIdRef = useRef<string | null>(null);
  activeAgentSessionIdRef.current = activeAgentSessionId;
  const agentRunController = useAgentRunController({
    projectId: jobId,
    selectedSessionId: activeAgentSessionId,
    pollingEnabled: nav === "canvas",
  });
  const {
    displayStatus: agentStatus,
    usage: agentUsage,
    failureStage: agentFailureStage,
    slotActive: agentSlotActive,
    runStatus: agentRunLifecycleStatus,
    transportDisconnected: agentTransportDisconnected,
    executionContinuation: agentExecutionContinuation,
    releaseBusy: agentReleaseBusy,
    settledRevision: agentRunSettledRevision,
  } = agentRunController.state;
  const {
    refresh: refreshAgentRunStatus,
    selectProject: selectAgentProject,
    beginStream: beginAgentStream,
    applyStreamEvent: applyAgentStreamEvent,
    markTransportFailure: markAgentTransportFailure,
    finishStream: finishAgentStream,
    restoreHistoryRun: restoreAgentHistoryRun,
    clearView: clearAgentRunView,
    setDisplayStatus: setAgentStatus,
    setExecutionContinuation: setAgentExecutionContinuation,
    beginRelease: beginAgentRelease,
    completeRelease: completeAgentRelease,
    finishRelease: finishAgentRelease,
  } = agentRunController;
  const [agentSessionMessages, setAgentSessionMessages] = useState<
    AgentSessionMessage[]
  >([]);
  const [agentSessionRuns, setAgentSessionRuns] = useState<AgentRunHistory[]>(
    [],
  );
  const [agentSessionHistoryVersion, setAgentSessionHistoryVersion] =
    useState(0);
  const [agentSessionsLoading, setAgentSessionsLoading] = useState(false);
  const [skillBinding, setSkillBinding] =
    useState<CreativeSkillBindingSummary | null>(null);
  const [skillOptions, setSkillOptions] = useState<CreativeSkillSummary[]>([]);
  const [skillOptionsLoading, setSkillOptionsLoading] = useState(false);

  const [skillBusy, setSkillBusy] = useState(false);
  const [agentLlmChannels, setAgentLlmChannels] = useState<LlmChannelItem[]>(
    [],
  );
  const [agentLlmSelection, setAgentLlmSelection] =
    useState<AgentLlmSelection | null>(null);
  const agentLlmChannelsRef = useRef<LlmChannelItem[]>([]);
  const defaultAgentLlmSelectionRef = useRef<AgentLlmSelection | null>(null);
  const projectAgentLlmSelectionRef = useRef<AgentLlmSelection | null>(null);
  const applyAgentLlmCatalog = useCallback(
    (
      llm:
        | {
            channels: LlmChannelItem[];
            default_provider: string;
            default_model: string;
          }
        | undefined,
    ) => {
      const channels = llm?.channels || [];
      const defaultSelection =
        llm?.default_provider && llm.default_model
          ? { provider: llm.default_provider, model: llm.default_model }
          : null;
      agentLlmChannelsRef.current = channels;
      defaultAgentLlmSelectionRef.current = defaultSelection;
      setAgentLlmChannels(channels);
      setAgentLlmSelection((current) => {
        const projectSelection = projectAgentLlmSelectionRef.current;
        if (
          projectSelection &&
          channels.some(
            (channel) =>
              channel.id === projectSelection.provider &&
              channel.models.includes(projectSelection.model),
          )
        ) {
          return projectSelection;
        }
        if (
          current &&
          channels.some(
            (channel) =>
              channel.id === current.provider &&
              channel.models.includes(current.model),
          )
        ) {
          return current;
        }
        return defaultSelection;
      });
    },
    [],
  );
  const agentSessionLoadSequence = useRef(0);
  const [agentStreamEvents, setAgentStreamEvents] = useState<
    Array<{
      sequence: number;
      event: AgentStreamEvent;
    }>
  >([]);
  const agentStreamSequence = useRef(0);
  const agentStreamAbortController = useRef<AbortController | null>(null);
  const [uploading, setUploading] = useState(false);
  const [canvasMediaUploading, setCanvasMediaUploading] = useState(false);
  const [timelineUploading, setTimelineUploading] = useState(false);
  const [extractingKeyframeNodeId, setExtractingKeyframeNodeId] = useState<
    string | null
  >(null);
  const extractingKeyframeNodeIdRef = useRef<string | null>(null);
  const [canvasFileDragActive, setCanvasFileDragActive] = useState(false);
  const canvasFileDragDepth = useRef(0);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (error) message.error(error);
  }, [error]);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [selectedNode, setSelectedNode] = useState<string | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectsTotal, setProjectsTotal] = useState(0);
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [assetsTotal, setAssetsTotal] = useState(0);
  const [assetsVideoCount, setAssetsVideoCount] = useState(0);
  const [assetsImageCount, setAssetsImageCount] = useState(0);
  const [assetsLoading, setAssetsLoading] = useState(false);
  const [imageModelOptions, setImageModelOptions] = useState<MediaModelItem[]>(
    [],
  );
  const [videoModelOptions, setVideoModelOptions] = useState<MediaModelItem[]>(
    [],
  );
  const [imageChannelOptions, setImageChannelOptions] = useState<
    MediaChannelItem[]
  >([]);
  const [videoChannelOptions, setVideoChannelOptions] = useState<
    MediaChannelItem[]
  >([]);
  const [processingChannelOptions, setProcessingChannelOptions] = useState<
    MediaChannelItem[]
  >([]);
  const [providerConfigs, setProviderConfigs] = useState<ProviderConfigItem[]>(
    [],
  );
  const [providerConfigsLoading, setProviderConfigsLoading] = useState(false);
  /** Path B: UGC master prompts for free-canvas gen_video presets */
  const [ugcTemplates, setUgcTemplates] = useState<TemplateItem[]>([]);
  const [selectedFreeNode, setSelectedFreeNode] = useState<string | null>(null);
  const [expandedVariantNode, setExpandedVariantNode] = useState<string | null>(
    null,
  );
  const [wire, setWire] = useState<{
    from: string;
    x: number;
    y: number;
    hoverTarget?: string | null;
    hoverValid?: boolean | null;
  } | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null);
  const [minimapCollapsed, setMinimapCollapsed] = useState(true);
  const freeDrag = useRef<{
    id: string;
    ox: number;
    oy: number;
    nx: number;
    ny: number;
    moved: boolean;
  } | null>(null);
  // Set when a free-node drag ended (not a click) so the follow-up click
  // event does not open the config inspector (same pattern as nodeDrag).
  const suppressFreeNodeClick = useRef(false);

  // Unique key per new-project session so every draft gets its own canvas.
  const [draftKey, setDraftKey] = useState(
    () => `draft-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
  );

  // pan / zoom / free node layout
  const viewportRef = useRef<HTMLDivElement>(null);
  const canvasLayerRef = useRef<HTMLDivElement>(null);
  const canvasImportInputRef = useRef<HTMLInputElement>(null);
  const [pan, setPan] = useState({ x: 24, y: 16 });
  const [zoom, setZoom] = useState(loadZoom);
  const layoutKey = routeJobId || jobId || draftKey;
  useEffect(() => {
    setCanvasTitle(
      job?.job_id === layoutKey
        ? job.project_name?.trim() || "未命名项目"
        : "未命名项目",
    );
  }, [layoutKey, job?.project_name]);
  const [initialFreeCanvas] = useState(() => loadRecoveredFreeGraph(layoutKey));
  // A new-project draft has no route id, but its locally generated draft key
  // is already hydrated by the lazy initial snapshot on the first render.
  if (
    canvasHydrationKeyRef.current === routeJobId &&
    routeJobId !== layoutKey
  ) {
    canvasHydrationKeyRef.current = layoutKey;
  }
  const canvasRecoveryRef = useRef<{
    projectKey: string;
    source: "snapshot" | "legacy" | "none";
    protected: boolean;
    graph: FreeGraph | null;
  }>({
    projectKey: layoutKey,
    source: initialFreeCanvas.source,
    protected:
      initialFreeCanvas.source !== "none" &&
      (initialFreeCanvas.graph.nodes.length > 0 ||
        initialFreeCanvas.graph.edges.length > 0),
    graph:
      initialFreeCanvas.source !== "none" &&
      (initialFreeCanvas.graph.nodes.length > 0 ||
        initialFreeCanvas.graph.edges.length > 0)
        ? initialFreeCanvas.graph
        : null,
  });
  // Deliberately advances only after the project-switch effect has loaded the
  // incoming canvas. Effects above that boundary must not write using a new
  // key while they still hold the outgoing project's graph.
  const layoutKeyRef = useRef(layoutKey);
  const [layout, setLayout] = useState<Record<string, NodePos>>(() =>
    loadLayout(layoutKey),
  );
  // Nodes hidden by the user (removed from canvas, persisted per project).
  const [hiddenNodes, setHiddenNodes] = useState<string[]>(() =>
    loadHiddenNodes(layoutKey),
  );
  // Custom titles for agent-planned nodes (e.g. role / card name), persisted
  // per project alongside hidden nodes.
  const [nodeTitles, setNodeTitles] = useState<Record<string, string>>(() =>
    loadNodeTitles(layoutKey),
  );
  // Free canvas nodes + wiring, restored after layoutKey (persisted per project).
  const [freeNodes, setFreeNodes] = useState<CanvasP0Node[]>(
    () => initialFreeCanvas.graph.nodes,
  );
  const [freeEdges, setFreeEdges] = useState<FreeEdge[]>(
    () => initialFreeCanvas.graph.edges,
  );
  const [canvasRevision, setCanvasRevision] = useState(
    () => initialFreeCanvas.revision,
  );
  const canvasRevisionRef = useRef(1);
  canvasRevisionRef.current = canvasRevision;
  const freeNodesRef = useRef(freeNodes);
  const freeEdgesRef = useRef(freeEdges);
  // Keep the imperative graph snapshot authoritative between React commits.
  // Hydration, task polling, and Agent events can all run before the state
  // update from a previous graph write has committed. Syncing these refs from
  // render would then replay the old (often empty) state and make nodes blink
  // out of the canvas. All graph writes below go through these wrappers so a
  // functional update updates the ref in the same turn as React state.
  const setFreeNodesSync = useCallback(
    (
      next:
        | CanvasP0Node[]
        | ((current: CanvasP0Node[]) => CanvasP0Node[]),
    ) => {
      const nextNodes =
        typeof next === "function" ? next(freeNodesRef.current) : next;
      freeNodesRef.current = nextNodes;
      setFreeNodes(nextNodes);
    },
    [],
  );
  const setFreeEdgesSync = useCallback(
    (next: FreeEdge[] | ((current: FreeEdge[]) => FreeEdge[])) => {
      const nextEdges =
        typeof next === "function" ? next(freeEdgesRef.current) : next;
      freeEdgesRef.current = nextEdges;
      setFreeEdges(nextEdges);
    },
    [],
  );
  const replaceFreeGraph = useCallback((graph: FreeGraph) => {
    freeNodesRef.current = graph.nodes;
    freeEdgesRef.current = graph.edges;
    setFreeNodes(graph.nodes);
    setFreeEdges(graph.edges);
  }, []);
  const [canvasPersistence] = useState(
    () =>
      new CanvasPersistenceController<FreeGraph>({
        storage: window.localStorage,
        debounceMs: 600,
        writable: projectCanWriteRef.current,
        adapter: {
          async save({ projectId, graph, baseRevision }) {
            try {
              const saved = await saveFreeGraph(projectId, graph, baseRevision);
              return {
                graph,
                revision: saved.revision,
              };
            } catch (error) {
              const text =
                error instanceof Error ? error.message : String(error);
              if (!text.includes("canvas_revision_conflict")) throw error;
              const server = await getFreeGraph(projectId);
              throw new CanvasPersistenceConflictError({
                graph: normalizeFreeGraph(server, projectId),
                revision: server.revision,
              });
            }
          },
        },
      }),
  );
  const [canvasPersistenceState, setCanvasPersistenceState] = useState<
    CanvasPersistenceSnapshot<FreeGraph>
  >(() => canvasPersistence.getSnapshot());
  const lastPersistenceStatusRef = useRef(canvasPersistenceState.status);
  const undoStackRef = useRef<CanvasEditableSnapshot[]>([]);
  const redoStackRef = useRef<CanvasEditableSnapshot[]>([]);
  const lastHistoryEditRef = useRef<{ key: string; at: number } | null>(null);
  const localRecoveryNoticeRef = useRef<string | null>(null);
  const canvasEditSeqRef = useRef(0);
  const [historyTick, setHistoryTick] = useState(0);
  const [canvasTaskState, setCanvasTaskState] =
    useState<CanvasTaskActivityState>({
      tasks: [],
      connection: navigator.onLine ? "online" : "offline",
      loaded: false,
      lastSyncedAt: null,
    });
  const canvasTasksRef = useRef<CanvasTaskActivity[]>([]);
  const [queuePaused, setQueuePaused] = useState(false);
  const [canvasVersions, setCanvasVersions] = useState<CanvasGraphVersion[]>(
    [],
  );
  const [pendingCanvasRun, setPendingCanvasRun] = useState<{
    nodeIds: string[];
    rootNodeIds: string[];
    scope: "all" | "downstream" | "selected";
    estimate: CanvasEstimate;
  } | null>(null);
  // A new canvas is intentionally usable before a Project/Job exists. Its
  // first meaningful edit materializes a free-canvas project; the same guard
  // is shared by manual run and Agent entry points to prevent duplicates.
  const canvasJobPromiseRef = useRef<{
    draftKey: string;
    promise: Promise<string>;
  } | null>(null);
  const materializedDraftRef = useRef<{ from: string; to: string } | null>(
    null,
  );
  // True only when the user edits the canvas — server-side Agent changes are
  // synced without a redundant normalized CanvasGraph revision write.
  const userEditedCanvasRef = useRef(initialFreeCanvas.dirty);

  useEffect(
    () =>
      canvasPersistence.subscribe((snapshot) => {
        const isActiveSnapshot =
          snapshot.projectId === activeProjectIdRef.current;
        const previous = lastPersistenceStatusRef.current;
        if (isActiveSnapshot) setCanvasPersistenceState(snapshot);
        if (isActiveSnapshot && snapshot.baseRevision !== null) {
          setCanvasRevision(snapshot.baseRevision);
        }
        // A bootstrap openProject() also emits `saved`. Do not treat that
        // event as confirmation of a recovered graph: its server payload may
        // still be the stale head that the hydration guard deliberately kept
        // off the canvas. Only a completed local save can release recovery.
        const completedLocalSave =
          previous === "saving" || previous === "unsaved";
        if (
          isActiveSnapshot &&
          snapshot.status === "saved" &&
          completedLocalSave
        ) {
          const recovery = canvasRecoveryRef.current;
          const recoveryStillNeedsServerConfirmation =
            recovery.projectKey === snapshot.projectId &&
            recovery.protected &&
            !(
              snapshot.graph &&
              typeof snapshot.graph === "object" &&
              Array.isArray((snapshot.graph as FreeGraph).nodes) &&
              Array.isArray((snapshot.graph as FreeGraph).edges) &&
              ((snapshot.graph as FreeGraph).nodes.length > 0 ||
                (snapshot.graph as FreeGraph).edges.length > 0)
            );
          if (!recoveryStillNeedsServerConfirmation) {
            if (recovery.projectKey === snapshot.projectId) {
              canvasRecoveryRef.current = {
                ...recovery,
                source: "none",
                protected: false,
                graph: null,
              };
            }
            userEditedCanvasRef.current = false;
          }
        }
        if (isActiveSnapshot) {
          lastPersistenceStatusRef.current = snapshot.status;
        }
        if (snapshot.status === "failed" && previous !== "failed") {
          message.error(`画布保存失败：${snapshot.error || "请稍后重试"}`);
        }
        if (snapshot.status === "conflict" && previous !== "conflict") {
          message.warning(
            "服务器画布已有更新：请在画布顶部横幅中选择保留本地或加载服务器版本",
          );
        }
      }),
    [canvasPersistence],
  );

  useEffect(() => {
    if (
      !jobId ||
      jobId !== layoutKey ||
      layoutKeyRef.current !== layoutKey ||
      !isCanvasHydrationComplete(
        layoutKey,
        canvasHydrationKeyRef.current,
      )
    )
      return;
    const graph = {
      nodes: freeNodes,
      edges: freeEdges,
      styleLock: freeNodes.find((node) => node.styleLock)?.styleLock,
    };
    const recovery = canvasRecoveryRef.current;
    if (
      recovery.projectKey === jobId &&
      recovery.protected &&
      (graph.nodes.length > 0 || graph.edges.length > 0)
    ) {
      // The first render may come from a legacy/local recovery before the
      // authoritative API head arrives. Do not register that recovery as a
      // saved server graph; applyServerFreeGraph will bind it against the
      // actual server revision and mark it dirty when necessary.
      return;
    }
    if (canvasPersistence.getSnapshot().projectId !== jobId) {
      canvasPersistence.openProject(jobId, {
        graph,
        revision: canvasRevisionRef.current,
      });
    }
    if (!userEditedCanvasRef.current) return;
    canvasPersistence.setGraph(graph);
  }, [canvasPersistence, freeNodes, freeEdges, jobId, layoutKey]);

  useEffect(() => {
    // On navigation, layoutKey changes one render before the incoming graph is
    // installed. Skipping that render prevents the outgoing graph from being
    // stored under the destination project's recovery key.
    if (
      layoutKeyRef.current !== layoutKey ||
      !isCanvasHydrationComplete(layoutKey, canvasHydrationKeyRef.current)
    )
      return;
    try {
      writeLocalSnapshot({
        schemaVersion: 1,
        projectKey: layoutKey,
        revision: canvasRevision,
        savedAt: Date.now(),
        dirty: canvasPersistenceState.status !== "saved",
        graph: {
          nodes: freeNodes,
          edges: freeEdges,
          styleLock: freeNodes.find((node) => node.styleLock)?.styleLock,
        },
      });
    } catch {
      /* storage can be unavailable in private mode */
    }
  }, [
    layoutKey,
    canvasRevision,
    canvasPersistenceState.status,
    freeNodes,
    freeEdges,
  ]);
  // Measured card heights so the inspector anchors below the right card.
  const [nodeHeights, setNodeHeights] = useState<Record<string, number>>({});
  // Full-screen media preview opened from a free node's result.
  const [mediaPreview, setMediaPreview] = useState<{
    url: string;
    kind: "image" | "video";
    title: string;
  } | null>(null);
  // Node-type picker shown when a wire is dropped on blank canvas.
  const [spawnMenu, setSpawnMenu] = useState<{
    x: number;
    y: number;
    sx: number;
    sy: number;
    from: string;
  } | null>(null);
  const [canvasContextMenu, setCanvasContextMenu] = useState<{
    x: number;
    y: number;
    sx: number;
    sy: number;
  } | null>(null);
  const [canvasContextMenuHover, setCanvasContextMenuHover] = useState<{
    top: number;
    height: number;
  } | null>(null);
  const [nodePaletteMenu, setNodePaletteMenu] = useState<
    "processing" | "professional" | null
  >(null);
  // Global delete-confirmation dialog target.
  const [deleteTarget, setDeleteTarget] = useState<{
    title: string;
    onConfirm: () => void;
  } | null>(null);
  const panDrag = useRef<{
    x: number;
    y: number;
    px: number;
    py: number;
  } | null>(null);
  const livePanRef = useRef(pan);
  const panFrameRef = useRef<number | null>(null);
  // Marquee multi-select (Shift + drag on blank canvas)
  const [marquee, setMarquee] = useState<{
    x0: number;
    y0: number;
    x1: number;
    y1: number;
  } | null>(null);
  const [marqueeIds, setMarqueeIds] = useState<string[]>([]);
  const marqueeDrag = useRef<{ x: number; y: number } | null>(null);
  const nodeDrag = useRef<{
    id: string;
    startX: number;
    startY: number;
    ox: number;
    oy: number;
    moved: boolean;
  } | null>(null);
  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;
  livePanRef.current = pan;
  const suppressNodeClick = useRef(false);

  const terminal = useMemo(() => {
    if (!job) return false;
    return (
      job.status === "READY" ||
      job.status === "PLANNED" ||
      job.status === "PUBLISHED" ||
      job.status.startsWith("FAILED")
    );
  }, [job]);

  const taskMap = useMemo(() => {
    const m = new Map<string, TaskSummary>();
    for (const t of job?.tasks || []) m.set(t.task_name, t);
    return m;
  }, [job]);

  const agentCanvasView = useMemo(
    () => resolveAgentCanvasView(job?.metadata),
    [job],
  );

  /** Legacy Pipeline timeline; current ReAct/free projects ignore stale plans. */
  const agentToolCalls = useMemo<AgentToolCall[]>(() => {
    if (agentCanvasView !== "legacy_pipeline") return [];
    const raw = job?.metadata?.workflow_plan;
    const planNodes =
      raw &&
      typeof raw === "object" &&
      Array.isArray((raw as { nodes?: unknown }).nodes)
        ? ((raw as { nodes: unknown[] }).nodes as Array<
            Record<string, unknown>
          >)
        : [];
    return planNodes
      .filter(
        (n) =>
          n &&
          typeof n === "object" &&
          typeof n.task_name === "string" &&
          n.task_name !== "deliver",
      )
      .map((n) => {
        const name = String(n.task_name);
        const t = taskMap.get(name);
        const canvas = CANVAS_NODES.find((c) => c.taskName === name);
        return {
          task_name: name,
          label: canvas?.title || GENERIC_STEP_LABELS[name] || name,
          status: t ? t.status : ("planned" as const),
          reason: typeof n.reason === "string" ? n.reason : undefined,
          message: t?.message ?? null,
          error: t?.error ?? null,
        };
      });
  }, [agentCanvasView, job, taskMap]);

  const statusMap = useMemo(() => {
    const map: Record<string, NodeVisualStatus> = {};
    for (const n of CANVAS_NODES) {
      map[n.id] = resolveNodeStatus(n.id, job, taskMap);
    }
    return map;
  }, [job, taskMap]);

  const plannedCanvasNodes = useMemo(() => {
    if (agentCanvasView !== "legacy_pipeline") return [];
    const raw = job?.metadata?.workflow_plan;
    if (!raw || typeof raw !== "object") {
      // New Agent projects show no fixed product graph before the first turn.
      if (!job) return [];
      const workMode = String(job.metadata?.work_mode || "agent");
      if (workMode === "pipeline") return CANVAS_NODES;
      return [];
    }
    const plan = raw as {
      nodes?: unknown;
      intent_type?: unknown;
      interaction_mode?: unknown;
      needs_input?: unknown;
    };
    const nodes = plan.nodes;
    if (!Array.isArray(nodes)) return [];
    const planNodes = nodes.filter(
      (node): node is { task_name?: unknown; depends_on?: unknown } =>
        Boolean(node) &&
        typeof node === "object" &&
        String((node as { task_name?: unknown }).task_name || "") !== "deliver",
    );
    const intentType = String(plan.intent_type || "general");
    const interactionMode = String(plan.interaction_mode || "plan");
    const legacyPromptDesign =
      startedAsPromptDesign(job?.metadata || {}) &&
      ["general", "design", "writing"].includes(intentType);
    // Questions and text-only responses belong in the Agent conversation, not
    // on the canvas. Prompt design never creates visual workflow placeholders.
    if (
      intentType === "prompt_design" ||
      legacyPromptDesign ||
      interactionMode === "clarify" ||
      interactionMode === "respond" ||
      plan.needs_input ||
      planNodes.length === 0
    )
      return [];

    const plannedNames = new Set(
      planNodes.map((node) => String(node.task_name || "")).filter(Boolean),
    );
    const visible = plannedNames;
    const defs = planNodes.map((plannedNode, index): CanvasNodeDef => {
      const id = String(plannedNode.task_name || `step_${index + 1}`);
      const existing = CANVAS_NODES.find((node) => node.id === id);
      const proposedParents = Array.isArray(plannedNode.depends_on)
        ? plannedNode.depends_on
            .map(String)
            .filter((parent) => visible.has(parent))
        : [];
      const parents = proposedParents;
      if (existing) return { ...existing, parents };
      const titleMap: Record<string, string> = {
        understand_request: "理解目标",
        gather_context: "补充上下文",
        research: "研究分析",
        create: "执行创作",
        review: "检查评审",
        breakdown_script: "剧本拆解",
        scene_breakdown: "场景拆解",
        prop_breakdown: "道具拆解",
      };
      return {
        id,
        // scene_breakdown.s1 → "场景拆解" via prefix match
        title:
          titleMap[id] || titleMap[id.split(".")[0]] || id.replaceAll("_", " "),
        subtitle: "Agent 计划步骤",
        col: index + 1,
        row: 0,
        parents,
      };
    });
    return defs;
  }, [agentCanvasView, job]);

  // Planned nodes minus the ones the user removed from this canvas.
  const visibleCanvasNodes = useMemo(() => {
    const hidden = new Set(hiddenNodes);
    return plannedCanvasNodes.filter((n) => !hidden.has(n.id));
  }, [plannedCanvasNodes, hiddenNodes]);

  const positionForNode = useCallback(
    (id: string): NodePos => {
      if (layout[id]) return layout[id];
      const planned = plannedCanvasNodes.find((node) => node.id === id);
      if (planned) return nodePosition(planned.col, planned.row);
      const legacy = defaultNodeLayout()[id];
      return legacy || { x: 36, y: 56 };
    },
    [layout, plannedCanvasNodes],
  );

  const minimapNodes = useMemo<MinimapNode[]>(() => {
    const planned = visibleCanvasNodes.map((node) => {
      const status = statusMap[node.id] || "idle";
      const position = positionForNode(node.id);
      return {
        id: node.id,
        kind: "task" as const,
        x: position.x,
        y: position.y,
        width: FREE_NODE_W,
        height: nodeHeights[node.id] ?? FREE_NODE_H,
        selected: selectedNode === node.id,
        status:
          status === "running" || status === "active"
            ? "running"
            : status === "success" || status === "ready"
              ? "success"
              : status === "failed"
                ? "failed"
                : "idle",
      } satisfies MinimapNode;
    });
    const free = freeNodes.map((node) => ({
      id: node.id,
      kind: node.kind === "task" ? "task" : node.kind,
      x: node.x,
      y: node.y,
      width: freeNodeWidth(node),
      height: freeNodeHeight(node, nodeHeights[node.id]),
      selected: selectedFreeNode === node.id,
      status: node.status || "idle",
    })) satisfies MinimapNode[];
    return [...planned, ...free];
  }, [
    freeNodes,
    nodeHeights,
    positionForNode,
    selectedFreeNode,
    selectedNode,
    statusMap,
    visibleCanvasNodes,
  ]);

  const minimapEdges = useMemo<MinimapEdge[]>(() => {
    const edges: MinimapEdge[] = freeEdges.map((edge) => ({
      from: edge.from,
      to: edge.to,
    }));
    const visible = new Set(visibleCanvasNodes.map((node) => node.id));
    const plan = job?.metadata?.workflow_plan as
      | {
          nodes?: Array<{ task_name?: unknown; depends_on?: unknown }>;
        }
      | undefined;
    for (const node of plan?.nodes || []) {
      const to = String(node.task_name || "");
      if (!visible.has(to)) continue;
      for (const dependency of (node.depends_on || []) as unknown[]) {
        const from = String(dependency);
        if (visible.has(from)) edges.push({ from, to });
      }
    }
    return edges;
  }, [freeEdges, job, visibleCanvasNodes]);

  const size = useMemo(() => {
    const base = canvasSize(layout);
    if (!selectedNode) return base;
    const pos = positionForNode(selectedNode);
    const sz = nodeSize(selectedNode);
    // Room for popover under the selected node (~420px panel)
    const needH = pos.y + sz.h + INSPECTOR_GAP + 440;
    const needW = Math.max(
      base.width,
      pos.x + Math.max(sz.w, INSPECTOR_W) / 2 + INSPECTOR_W / 2 + 24,
    );
    return {
      width: Math.max(base.width, needW),
      height: Math.max(base.height, needH),
    };
  }, [layout, positionForNode, selectedNode]);

  // Reload layout when project changes
  useEffect(() => {
    setLayout(loadLayout(layoutKey));
  }, [layoutKey]);

  useEffect(() => {
    if (!plannedCanvasNodes.length) return;
    setLayout((prev) => {
      const next = { ...prev };
      let changed = false;
      for (const node of plannedCanvasNodes) {
        if (next[node.id]) continue;
        next[node.id] = nodePosition(node.col, node.row);
        changed = true;
      }
      return changed ? next : prev;
    });
  }, [plannedCanvasNodes]);

  useEffect(() => {
    try {
      localStorage.setItem(ZOOM_KEY, String(zoom));
    } catch {
      /* ignore */
    }
  }, [zoom]);

  // Persist the current project's canvas (layout / hidden / free graph) to
  // its own key whenever it changes. layoutKeyRef tracks the active project
  // so a project switch never writes the outgoing canvas under the new key.
  useEffect(() => {
    try {
      const k = layoutKeyRef.current;
      if (
        k !== layoutKey ||
        !isCanvasHydrationComplete(layoutKey, canvasHydrationKeyRef.current)
      ) {
        return;
      }
      localStorage.setItem(
        FREE_KEY(k),
        JSON.stringify({
          nodes: freeNodes,
          edges: freeEdges,
          styleLock: freeNodes.find((n) => n.styleLock)?.styleLock,
        }),
      );
      localStorage.setItem(LAYOUT_KEY(k), JSON.stringify(layout));
      localStorage.setItem(HIDDEN_KEY(k), JSON.stringify(hiddenNodes));
      localStorage.setItem(TITLES_KEY(k), JSON.stringify(nodeTitles));
    } catch {
      /* ignore */
    }
  }, [freeNodes, freeEdges, layout, hiddenNodes, nodeTitles]);

  // Project switch: save the outgoing canvas, then load the incoming one.
  useEffect(() => {
    const prev = layoutKeyRef.current;
    if (prev === layoutKey) return;
    const writableBeforeAuthorization = !routeJobId;
    projectCanWriteRef.current = writableBeforeAuthorization;
    setProjectCanWrite(writableBeforeAuthorization);
    setProjectAccessRole(null);
    canvasPersistence.setWritable(writableBeforeAuthorization);
    // Invalidate every persistence effect before binding the incoming graph.
    // The old graph is still in React state during this effect's first pass.
    canvasHydrationKeyRef.current = null;
    canvasProjectEpochRef.current += 1;
    canvasRefreshSequenceRef.current += 1;
    try {
      localStorage.setItem(
        FREE_KEY(prev),
        JSON.stringify({
          nodes: freeNodes,
          edges: freeEdges,
          styleLock: freeNodes.find((n) => n.styleLock)?.styleLock,
        }),
      );
      localStorage.setItem(LAYOUT_KEY(prev), JSON.stringify(layout));
      localStorage.setItem(HIDDEN_KEY(prev), JSON.stringify(hiddenNodes));
      localStorage.setItem(TITLES_KEY(prev), JSON.stringify(nodeTitles));
    } catch {
      /* ignore */
    }
    const materialized = materializedDraftRef.current;
    if (materialized?.from === prev && materialized.to === layoutKey) {
      try {
        localStorage.setItem(LAYOUT_KEY(layoutKey), JSON.stringify(layout));
        localStorage.setItem(
          HIDDEN_KEY(layoutKey),
          JSON.stringify(hiddenNodes),
        );
        localStorage.setItem(TITLES_KEY(layoutKey), JSON.stringify(nodeTitles));
      } catch {
        /* ignore */
      }
      materializedDraftRef.current = null;
      canvasRecoveryRef.current = {
        projectKey: layoutKey,
        source: "none",
        protected: false,
        graph: null,
      };
      layoutKeyRef.current = layoutKey;
      canvasHydrationKeyRef.current = layoutKey;
      return;
    }
    const recovery = loadRecoveredFreeGraph(layoutKey);
    canvasRecoveryRef.current = {
      projectKey: layoutKey,
      source: recovery.source,
      protected:
        recovery.source !== "none" &&
        (recovery.graph.nodes.length > 0 || recovery.graph.edges.length > 0),
      graph:
        recovery.source !== "none" &&
        (recovery.graph.nodes.length > 0 || recovery.graph.edges.length > 0)
          ? recovery.graph
          : null,
    };
    userEditedCanvasRef.current = recovery.dirty;
    canvasEditSeqRef.current = recovery.dirty ? 1 : 0;
    // Keep imperative readers in lockstep with the recovered render. Refresh
    // and task callbacks may run before React commits the state update.
    replaceFreeGraph(recovery.graph);
    setCanvasRevision(recovery.revision);
    undoStackRef.current = [];
    redoStackRef.current = [];
    setHistoryTick((value) => value + 1);
    setHiddenNodes(loadHiddenNodes(layoutKey));
    setNodeTitles(loadNodeTitles(layoutKey));
    setLayout(loadLayout(layoutKey));
    setSelectedFreeNode(null);
    setSelectedNode(null);
    setSelectedEdge(null);
    layoutKeyRef.current = layoutKey;
    canvasHydrationKeyRef.current = layoutKey;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- switch only on key change
  }, [layoutKey, replaceFreeGraph]);

  // Escape closes overlays and clears canvas selection focus.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (mediaPreview) {
        setMediaPreview(null);
        return;
      }
      if (spawnMenu) {
        setSpawnMenu(null);
        return;
      }
      if (canvasContextMenu) {
        setCanvasContextMenu(null);
        return;
      }
      if (deleteTarget) {
        setDeleteTarget(null);
        return;
      }
      if (selectedEdge) {
        setSelectedEdge(null);
        return;
      }
      if (marqueeIds.length > 0 || selectedFreeNode || selectedNode) {
        setMarqueeIds([]);
        setSelectedFreeNode(null);
        setSelectedNode(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    mediaPreview,
    spawnMenu,
    canvasContextMenu,
    deleteTarget,
    selectedEdge,
    marqueeIds,
    selectedFreeNode,
    selectedNode,
  ]);

  useEffect(() => {
    if (!nodePaletteMenu) return;
    const closeFromOutside = (event: PointerEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest("[data-node-palette-menu]")) return;
      setNodePaletteMenu(null);
    };
    const closeFromKeyboard = (event: KeyboardEvent) => {
      if (event.key === "Escape") setNodePaletteMenu(null);
    };
    document.addEventListener("pointerdown", closeFromOutside, true);
    document.addEventListener("keydown", closeFromKeyboard);
    return () => {
      document.removeEventListener("pointerdown", closeFromOutside, true);
      document.removeEventListener("keydown", closeFromKeyboard);
    };
  }, [nodePaletteMenu]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        target?.matches("input, textarea, select") ||
        target?.isContentEditable
      ) {
        return;
      }
      const isMutationShortcut =
        ((event.metaKey || event.ctrlKey) &&
          event.key.toLowerCase() === "z") ||
        event.key === "Backspace" ||
        event.key === "Delete";
      if (isMutationShortcut && !projectCanWriteRef.current) return;
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redoCanvasEdit();
        else undoCanvasEdit();
        return;
      }
      if (event.key === "Backspace" || event.key === "Delete") {
        // Inline timeline editor owns Delete/Backspace for segment removal.
        const active = document.activeElement as HTMLElement | null;
        const eventTarget = event.target as HTMLElement | null;
        if (
          active?.closest?.("[data-timeline-editor]") ||
          eventTarget?.closest?.("[data-timeline-editor]")
        ) {
          return;
        }
        // Prefer deleting a focused edge; otherwise confirm node deletion.
        if (selectedEdge) {
          event.preventDefault();
          deleteFreeEdge(selectedEdge);
          return;
        }
        const freeIds = selectedFreeNodeIds();
        const agentIds = marqueeIds.filter((id) =>
          visibleCanvasNodes.some((node) => node.id === id),
        );
        // When only timeline node(s) are selected, Delete is segment-edit —
        // remove free nodes via the card × control instead.
        if (
          freeIds.length > 0 &&
          agentIds.length === 0 &&
          freeIds.every(
            (id) =>
              freeNodesRef.current.find((node) => node.id === id)?.kind ===
              "timeline",
          )
        ) {
          return;
        }
        if (freeIds.length === 0 && agentIds.length === 0) return;
        event.preventDefault();
        const count = freeIds.length + agentIds.length;
        setDeleteTarget({
          title: count === 1 ? "选中的节点" : `已选 ${count} 个节点`,
          onConfirm: deleteMarqueeSelection,
        });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  function rememberCanvasEdit(key: string, coalesceMs = 0) {
    const now = Date.now();
    canvasEditSeqRef.current += 1;
    userEditedCanvasRef.current = true;
    const recovery = canvasRecoveryRef.current;
    if (recovery.protected) {
      canvasRecoveryRef.current = {
        ...recovery,
        source: "none",
        protected: false,
        graph: null,
      };
    }
    const previous = lastHistoryEditRef.current;
    if (
      coalesceMs > 0 &&
      previous?.key === key &&
      now - previous.at < coalesceMs
    ) {
      lastHistoryEditRef.current = { key, at: now };
      return;
    }
    undoStackRef.current = [
      ...undoStackRef.current.slice(-49),
      createEditableSnapshot(freeNodesRef.current, freeEdgesRef.current),
    ];
    redoStackRef.current = [];
    lastHistoryEditRef.current = { key, at: now };
    setHistoryTick((value) => value + 1);
  }

  function undoCanvasEdit() {
    const snapshot = undoStackRef.current.pop();
    if (!snapshot) return;
    redoStackRef.current.push(
      createEditableSnapshot(freeNodesRef.current, freeEdgesRef.current),
    );
    const restored = restoreEditableSnapshot(snapshot, freeNodesRef.current);
    userEditedCanvasRef.current = true;
    canvasRecoveryRef.current = {
      ...canvasRecoveryRef.current,
      source: "none",
      protected: false,
      graph: null,
    };
    canvasEditSeqRef.current += 1;
    replaceFreeGraph({
      nodes: restored.nodes,
      edges: restored.edges,
      styleLock: restored.nodes.find((node) => node.styleLock)?.styleLock,
    });
    setSelectedFreeNode(null);
    setSelectedEdge(null);
    lastHistoryEditRef.current = null;
    setHistoryTick((value) => value + 1);
  }

  function redoCanvasEdit() {
    const snapshot = redoStackRef.current.pop();
    if (!snapshot) return;
    undoStackRef.current.push(
      createEditableSnapshot(freeNodesRef.current, freeEdgesRef.current),
    );
    const restored = restoreEditableSnapshot(snapshot, freeNodesRef.current);
    userEditedCanvasRef.current = true;
    canvasRecoveryRef.current = {
      ...canvasRecoveryRef.current,
      source: "none",
      protected: false,
      graph: null,
    };
    canvasEditSeqRef.current += 1;
    replaceFreeGraph({
      nodes: restored.nodes,
      edges: restored.edges,
      styleLock: restored.nodes.find((node) => node.styleLock)?.styleLock,
    });
    setSelectedFreeNode(null);
    setSelectedEdge(null);
    lastHistoryEditRef.current = null;
    setHistoryTick((value) => value + 1);
  }

  function clampZoom(z: number) {
    return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round(z * 100) / 100));
  }

  function applyCanvasLayerTransform(nextPan: { x: number; y: number }) {
    const layer = canvasLayerRef.current;
    if (!layer) return;
    layer.style.transform = `translate(${nextPan.x}px, ${nextPan.y + 52}px) scale(${zoomRef.current})`;
  }

  function queueCanvasLayerTransform(nextPan: { x: number; y: number }) {
    livePanRef.current = nextPan;
    if (panFrameRef.current !== null) return;
    panFrameRef.current = window.requestAnimationFrame(() => {
      panFrameRef.current = null;
      applyCanvasLayerTransform(livePanRef.current);
    });
  }

  function onNodeDragStart(e: React.PointerEvent, id: string) {
    const pos = positionForNode(id);
    nodeDrag.current = {
      id,
      startX: e.clientX,
      startY: e.clientY,
      ox: pos.x,
      oy: pos.y,
      moved: false,
    };
    const onMove = (ev: PointerEvent) => {
      if (!nodeDrag.current) return;
      const z = zoomRef.current || 1;
      const dx = (ev.clientX - nodeDrag.current.startX) / z;
      const dy = (ev.clientY - nodeDrag.current.startY) / z;
      if (Math.abs(dx) + Math.abs(dy) > 3) nodeDrag.current.moved = true;
      const nid = nodeDrag.current.id;
      const nx = nodeDrag.current.ox + dx;
      const ny = nodeDrag.current.oy + dy;
      setLayout((prev) => ({ ...prev, [nid]: { x: nx, y: ny } }));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
      if (!nodeDrag.current) return;
      if (nodeDrag.current.moved) suppressNodeClick.current = true;
      nodeDrag.current = null;
      setLayout((prev) => {
        saveLayout(layoutKey, prev);
        return prev;
      });
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  }

  function onCanvasPointerMove(e: React.PointerEvent) {
    if (nodeDrag.current) return;
    if (marqueeDrag.current) {
      const p = toCanvasPoint(e.clientX, e.clientY);
      const s = marqueeDrag.current;
      setMarquee({
        x0: Math.min(s.x, p.x),
        y0: Math.min(s.y, p.y),
        x1: Math.max(s.x, p.x),
        y1: Math.max(s.y, p.y),
      });
      return;
    }
    if (panDrag.current) {
      queueCanvasLayerTransform({
        x: panDrag.current.px + (e.clientX - panDrag.current.x),
        y: panDrag.current.py + (e.clientY - panDrag.current.y),
      });
    }
  }

  function onCanvasPointerUp() {
    if (nodeDrag.current) return;
    if (marqueeDrag.current) {
      marqueeDrag.current = null;
      if (marquee) {
        const hits = nodesInMarquee(marquee);
        setMarqueeIds(hits);
        const freeHits = hits.filter((id) =>
          freeNodesRef.current.some((node) => node.id === id),
        );
        // One free hit → open inspector; multi-select keeps focus clear.
        setSelectedFreeNode(freeHits.length === 1 ? freeHits[0] : null);
        setSelectedNode(null);
        setSelectedEdge(null);
      }
      setMarquee(null);
      return;
    }
    if (panDrag.current) {
      if (panFrameRef.current !== null) {
        window.cancelAnimationFrame(panFrameRef.current);
        panFrameRef.current = null;
      }
      applyCanvasLayerTransform(livePanRef.current);
      setPan(livePanRef.current);
      panDrag.current = null;
    }
  }

  function onCanvasWheel(e: React.WheelEvent) {
    e.preventDefault();
    const viewport = viewportRef.current;

    // Ctrl/⌘ + wheel and trackpad pinch zoom around the pointer position.
    if (e.ctrlKey || e.metaKey) {
      const currentZoom = zoomRef.current || 1;
      const direction = e.deltaY > 0 ? -1 : 1;
      const nextZoom = clampZoom(currentZoom + direction * ZOOM_STEP);
      if (nextZoom === currentZoom) return;

      const rect = viewport?.getBoundingClientRect();
      const cursorX = e.clientX - (rect?.left ?? 0);
      const cursorY = e.clientY - (rect?.top ?? 0);
      setPan((currentPan) => {
        const worldX = (cursorX - currentPan.x) / currentZoom;
        const worldY = (cursorY - 52 - currentPan.y) / currentZoom;
        return {
          x: cursorX - worldX * nextZoom,
          y: cursorY - 52 - worldY * nextZoom,
        };
      });
      setZoom(nextZoom);
      return;
    }

    // Normal wheel / two-finger scrolling pans the canvas. Normalize line and
    // page deltas so mouse wheels and trackpads feel consistent.
    const deltaScale =
      e.deltaMode === WheelEvent.DOM_DELTA_LINE
        ? 16
        : e.deltaMode === WheelEvent.DOM_DELTA_PAGE
          ? viewport?.clientHeight || window.innerHeight
          : 1;
    const deltaX = e.deltaX * deltaScale;
    const deltaY = e.deltaY * deltaScale;
    setPan((currentPan) =>
      e.shiftKey && Math.abs(deltaX) < Math.abs(deltaY)
        ? { x: currentPan.x - deltaY, y: currentPan.y }
        : {
            x: currentPan.x - deltaX,
            y: currentPan.y - deltaY,
          },
    );
  }

  function navigateCanvasTo(worldX: number, worldY: number) {
    const viewport = viewportRef.current;
    if (!viewport) return;
    const currentZoom = zoomRef.current || 1;
    setPan({
      x: viewport.clientWidth / 2 - worldX * currentZoom,
      y: viewport.clientHeight / 2 - 52 - worldY * currentZoom,
    });
  }

  function resetLayout() {
    const base = defaultNodeLayout();
    setLayout(base);
    saveLayout(layoutKey, base);
    setZoom(1);
    setPan({ x: 24, y: 16 });
    setHiddenNodes([]);
  }

  /** Remove a planned node from the canvas (persisted per project). */
  function hideNode(id: string) {
    setHiddenNodes((prev) => (prev.includes(id) ? prev : [...prev, id]));
    setSelectedNode(null);
  }

  /** Rect vs rect overlap test for marquee selection (canvas world coords). */
  function nodesInMarquee(rect: {
    x0: number;
    y0: number;
    x1: number;
    y1: number;
  }): string[] {
    const hit: string[] = [];
    const over = (nx: number, ny: number, nw: number, nh: number) =>
      nx < rect.x1 && nx + nw > rect.x0 && ny < rect.y1 && ny + nh > rect.y0;
    for (const n of visibleCanvasNodes) {
      const pos = positionForNode(n.id);
      const sz = nodeSize(n.id);
      if (over(pos.x, pos.y, sz.w, sz.h)) hit.push(n.id);
    }
    for (const n of freeNodes) {
      if (
        over(n.x, n.y, freeNodeWidth(n), freeNodeHeight(n, nodeHeights[n.id]))
      )
        hit.push(n.id);
    }
    return hit;
  }

  /**
   * Unified free-node selection: marquee multi-select plus the focused card.
   * Used by run-selected, batch delete, and the selection count badge.
   */
  function selectedFreeNodeIds(): string[] {
    const freeIdSet = new Set(freeNodesRef.current.map((node) => node.id));
    const ids = new Set<string>();
    for (const id of marqueeIds) {
      if (freeIdSet.has(id)) ids.add(id);
    }
    if (selectedFreeNode && freeIdSet.has(selectedFreeNode)) {
      ids.add(selectedFreeNode);
    }
    return [...ids];
  }

  /** Batch-delete every free/agent node in the current selection set. */
  function deleteMarqueeSelection() {
    const agentIdSet = new Set(visibleCanvasNodes.map((n) => n.id));
    const freeIds = selectedFreeNodeIds();
    const agentIds = marqueeIds.filter((id) => agentIdSet.has(id));
    const lockedIds = new Set(
      freeNodesRef.current.filter((node) => node.locked).map((node) => node.id),
    );
    const deletableIds = freeIds.filter((id) => !lockedIds.has(id));
    if (deletableIds.length) {
      rememberCanvasEdit("delete-selection");
      userEditedCanvasRef.current = true;
      const deleting = new Set(deletableIds);
      setFreeNodesSync((nodes) => nodes.filter((node) => !deleting.has(node.id)));
      setFreeEdgesSync((edges) =>
        edges.filter(
          (edge) => !deleting.has(edge.from) && !deleting.has(edge.to),
        ),
      );
    }
    for (const id of agentIds) {
      hideNode(id);
    }
    if (freeIds.some((id) => lockedIds.has(id))) {
      message.warning("已跳过锁定节点，请先解锁再删除");
    }
    setMarqueeIds([]);
    setSelectedNode(null);
    setSelectedFreeNode(null);
    setSelectedEdge(null);
  }

  /** Add a free node from the bottom palette, centered under the viewport. */
  function addFreeNode(kind: FreeNodeKind, at?: { x: number; y: number }) {
    if (!projectCanWriteRef.current) {
      message.warning("查看者只能浏览项目，无法添加节点");
      return;
    }
    rememberCanvasEdit("add-node");
    userEditedCanvasRef.current = true;
    const agentPanelWidth =
      agentPanelOpen && window.innerWidth >= 768
        ? Math.min(28 * 16, window.innerWidth * 0.92) + 24
        : 0;
    const usableWidth = Math.max(
      FREE_NODE_W + 48,
      window.innerWidth - agentPanelWidth,
    );
    const n = createFreeNode(
      kind,
      at || {
        x: Math.max(16, (usableWidth / 2 - pan.x) / zoom - FREE_NODE_W / 2),
        y: Math.max(
          16,
          (window.innerHeight / 2 - pan.y - 52) / zoom - FREE_NODE_H / 2,
        ),
      },
      {
        imageModel: form.image_model,
        videoModel: form.video_model,
        imageProvider: imageChannelOptions[0]?.id,
        videoProvider: videoChannelOptions[0]?.id,
        ...preferredVideoParameters(
          videoModelOptions.find((model) => model.id === form.video_model) ||
            videoModelOptions[0],
        ),
      },
    );
    setFreeNodesSync((prev) => [...prev, n]);
    // 添加节点时不自动选中：配置面板只在点击节点卡片时打开（LiveArt 风格）
    setSelectedNode(null);
    setSelectedFreeNode(null);
  }

  function addContextNode(sourceId: string, kind: FreeNodeKind) {
    const source = freeNodesRef.current.find((node) => node.id === sourceId);
    if (!source) return null;
    if (source.locked) {
      message.warning("节点已锁定，请先解锁再添加处理步骤");
      return null;
    }

    rememberCanvasEdit(`context-node:${sourceId}:${kind}`);
    userEditedCanvasRef.current = true;
    const created = createContextNode(
      source,
      kind,
      freeNodesRef.current,
      freeEdgesRef.current,
      {
        imageModel: form.image_model,
        videoModel: form.video_model,
        imageProvider: imageChannelOptions[0]?.id,
        videoProvider: videoChannelOptions[0]?.id,
        ...preferredVideoParameters(
          videoModelOptions.find((model) => model.id === form.video_model) ||
            videoModelOptions[0],
        ),
      },
    );
    setFreeNodesSync((nodes) => [...nodes, created.node]);
    if (created.edge) {
      setFreeEdgesSync((edges) => [...edges, created.edge!]);
      message.success(`已创建并连接「${created.node.title}」`);
    } else {
      message.success(
        `已创建「${created.node.title}」，请完成配置后接入时间线`,
      );
    }
    setSelectedNode(null);
    setMarqueeIds([]);
    setSelectedFreeNode(created.node.id);
    return created.node.id;
  }

  async function extractNodeKeyframes(sourceId: string) {
    if (extractingKeyframeNodeIdRef.current) return;
    const source = freeNodesRef.current.find((node) => node.id === sourceId);
    if (
      !source ||
      !["video_asset", "gen_video", "timeline"].includes(source.kind)
    ) {
      message.warning("请选择可预览的视频节点");
      return;
    }
    if (source.locked) {
      message.warning("节点已锁定，请先解锁再提取关键帧");
      return;
    }
    const selectedVariant = source.variants?.find(
      (variant) => variant.id === source.selectedVariantId,
    );
    const sourceUri = selectedVariant?.outputUri || source.outputUri;
    if (!sourceUri) {
      message.warning("请先将视频生成或上传到素材库");
      return;
    }

    const startedProjectId = activeProjectIdRef.current;
    extractingKeyframeNodeIdRef.current = sourceId;
    setExtractingKeyframeNodeId(sourceId);
    const closeProgress = message.info("正在提取视频关键帧…", 0);
    try {
      const result = await extractVideoKeyframes(sourceUri, job?.project_id, 6);
      if (activeProjectIdRef.current !== startedProjectId) {
        message.info("关键帧已保存到素材库，当前画布未发生变化");
        return;
      }
      const currentSource = freeNodesRef.current.find(
        (node) => node.id === sourceId,
      );
      if (!currentSource) {
        message.warning("源视频节点已被删除，关键帧已保存到素材库");
        void refreshAssets();
        return;
      }
      const keyframeNodes = createKeyframeMediaNodes(
        currentSource,
        result.items,
        freeNodesRef.current,
      );
      if (!keyframeNodes.length) {
        message.warning("该视频没有可提取的关键帧");
        return;
      }
      rememberCanvasEdit(`extract-keyframes:${sourceId}`);
      userEditedCanvasRef.current = true;
      setFreeNodesSync((nodes) => [...nodes, ...keyframeNodes]);
      setSelectedNode(null);
      setMarqueeIds([]);
      setSelectedFreeNode(keyframeNodes[0].id);
      void refreshAssets();
      message.success(`已提取 ${keyframeNodes.length} 张关键帧`);
    } catch (extractError) {
      message.error(
        extractError instanceof Error ? extractError.message : "关键帧提取失败",
      );
    } finally {
      closeProgress();
      extractingKeyframeNodeIdRef.current = null;
      setExtractingKeyframeNodeId(null);
    }
  }

  function onNodeContextAction(sourceId: string, action: NodeContextAction) {
    if (action === "extract_keyframes") {
      void extractNodeKeyframes(sourceId);
      return;
    }
    if (action === "timeline") {
      const existing = freeNodesRef.current.find((node) => node.kind === "timeline");
      if (existing && jobId) {
        navigate(`/projects/${jobId}/edit`);
        return;
      }
      const createdId = addContextNode(sourceId, action);
      if (createdId && jobId) navigate(`/projects/${jobId}/edit`);
      return;
    }
    addContextNode(sourceId, action);
  }

  async function importCanvasFiles(files: File[], point = {
    x: (window.innerWidth / 2 - pan.x) / zoom,
    y: (window.innerHeight / 2 - pan.y - 52) / zoom,
  }) {
    const supportedFiles = files
      .filter(
        (file) =>
          file.type.startsWith("image/") ||
          file.type.startsWith("video/") ||
          /\.(jpe?g|png|webp|mp4|webm|mov)$/i.test(file.name),
      )
      .slice(0, 10);
    if (!supportedFiles.length) {
      message.warning("仅支持拖入 JPG、PNG、WebP、MP4、WebM 或 MOV 素材");
      return;
    }

    const closeUploading = message.info(
      `正在导入 ${supportedFiles.length} 个素材…`,
      0,
    );
    setCanvasMediaUploading(true);
    try {
      const result = await uploadCanvasMedia(supportedFiles, job?.project_id);
      rememberCanvasEdit("drop-media");
      userEditedCanvasRef.current = true;
      const imported = result.items
        .filter((item): item is typeof item & { kind: "image" | "video" } =>
          item.kind === "image" || item.kind === "video",
        )
        .map((item, index) =>
        createImportedMediaNode(
          item,
          {
            x: Math.max(16, point.x - FREE_NODE_W / 2 + (index % 3) * 248),
            y: Math.max(
              16,
              point.y - FREE_NODE_H / 2 + Math.floor(index / 3) * 318,
            ),
          },
          {
            imageModel: form.image_model,
            videoModel: form.video_model,
            imageProvider: imageChannelOptions[0]?.id,
            videoProvider: videoChannelOptions[0]?.id,
          },
        ),
        );
      setFreeNodesSync((nodes) => [...nodes, ...imported]);
      setSelectedNode(null);
      setMarqueeIds([]);
      setSelectedFreeNode(imported.at(-1)?.id ?? null);
      void refreshAssets();
      message.success(`已在画布创建 ${imported.length} 个素材节点`);
    } catch (uploadError) {
      message.error(
        uploadError instanceof Error ? uploadError.message : "素材导入失败",
      );
    } finally {
      closeUploading();
      setCanvasMediaUploading(false);
    }
  }

  async function importDroppedMedia(event: React.DragEvent<HTMLDivElement>) {
    event.preventDefault();
    canvasFileDragDepth.current = 0;
    setCanvasFileDragActive(false);
    await importCanvasFiles(
      Array.from(event.dataTransfer.files),
      toCanvasPoint(event.clientX, event.clientY),
    );
  }

  async function uploadTtsAudio(nodeId: string, file: File) {
    const closeUploading = message.info("正在上传音频…", 0);
    try {
      const result = await uploadCanvasMedia([file], job?.project_id);
      const item = result.items.find((candidate) => candidate.kind === "audio");
      if (!item) throw new Error("未找到可用音频");
      updateFreeNode(nodeId, {
        status: "success",
        message: "已上传音频",
        previewUrl: item.url,
        previewKind: "audio",
        outputUri: item.uri,
        remoteUrl: item.url,
      });
      void refreshAssets();
      message.success("音频已上传");
    } catch (uploadError) {
      message.error(uploadError instanceof Error ? uploadError.message : "音频上传失败");
    } finally {
      closeUploading();
    }
  }

  async function handleTimelineUploadFiles(files: File[]) {
    const targetNode = timelineNode;
    if (!targetNode) return;
    const mediaFiles = files.filter(
      (file) =>
        file.type.startsWith("video/") ||
        file.type.startsWith("audio/") ||
        /\.(mp4|webm|mov|m4v|mp3|wav|m4a|ogg|aac|flac)$/i.test(file.name),
    );
    if (!mediaFiles.length) {
      message.warning("仅支持上传视频或 MP3、WAV、M4A 等音频素材");
      return;
    }
    setTimelineUploading(true);
    const closeUploading = message.info(
      `正在上传 ${mediaFiles.length} 个本地素材…`,
      0,
    );
    try {
      const result = await uploadCanvasMedia(mediaFiles, job?.project_id);
      const videoItems = result.items.filter(
        (item): item is typeof item & { kind: "video" } =>
          item.kind === "video",
      );
      const audioItems = result.items.filter(
        (item): item is typeof item & { kind: "audio" } => item.kind === "audio",
      );
      if (!videoItems.length && !audioItems.length) throw new Error("没有可用的音视频素材");
      rememberCanvasEdit("timeline-upload");
      userEditedCanvasRef.current = true;
      const importedVideos = videoItems.map((item, index) =>
        createImportedMediaNode(
          item,
          {
            x: Math.max(16, targetNode.x + (index % 3) * 248),
            y: Math.max(
              16,
              targetNode.y + FREE_NODE_H + 96 + Math.floor(index / 3) * 318,
            ),
          },
          {
            imageModel: form.image_model,
            videoModel: form.video_model,
            imageProvider: imageChannelOptions[0]?.id,
            videoProvider: videoChannelOptions[0]?.id,
          },
        ),
      );
      const importedAudio = audioItems.map((item, index) =>
        createImportedAudioNode(item, {
          x: Math.max(16, targetNode.x + ((videoItems.length + index) % 3) * 248),
          y: Math.max(16, targetNode.y + FREE_NODE_H + 96 + Math.floor((videoItems.length + index) / 3) * 318),
        }),
      );
      const imported = [...importedVideos, ...importedAudio];
      setFreeNodesSync((nodes) => [...nodes, ...imported]);
      setFreeEdgesSync((edges) => [
        ...edges,
        ...imported.map((node) => ({
          id: `e_${node.id}_${targetNode.id}`,
          from: node.id,
          to: targetNode.id,
          fromPort: node.kind === "bgm" ? "bgm" : "video",
          toPort: node.kind === "bgm" ? "bgm" : "video",
        })),
      ]);
      void refreshAssets();
      message.success(`已添加 ${imported.length} 个本地素材到剪辑`);
    } catch (uploadError) {
      message.error(
        uploadError instanceof Error ? uploadError.message : "本地上传失败",
      );
    } finally {
      closeUploading();
      setTimelineUploading(false);
    }
  }

  function removeTimelineClip(clip: TimelineEditorClip) {
    const targetNode = freeNodesRef.current.find(
      (node) => node.kind === "timeline",
    );
    if (!targetNode) return;
    const sourceId = clip.id;
    const nextEdges = freeEdgesRef.current.filter(
      (edge) => !(edge.from === sourceId && edge.to === targetNode.id),
    );
    if (nextEdges.length === freeEdgesRef.current.length) return;

    const connected = freeEdgesRef.current.some(
      (edge) => edge.from === sourceId && edge.to === targetNode.id,
    );
    if (!connected) return;

    rememberCanvasEdit(`timeline-remove:${sourceId}`);
    userEditedCanvasRef.current = true;
    const config = targetNode.operationConfig || {};
    const nextConfig: FreeNodeOperationConfig = {
      ...config,
      timeline_segments: (config.timeline_segments || []).filter(
        (segment) => segment.source_id !== sourceId,
      ),
      clip_order: (config.clip_order || []).filter((id) => id !== sourceId),
      clip_edits: Object.fromEntries(
        Object.entries(config.clip_edits || {}).filter(
          ([id]) => id !== sourceId,
        ),
      ),
      excluded_clip_ids: [],
    };
    // Update both halves of the timeline graph from the same imperative
    // snapshot. Keeping the edge and node config in one render prevents the
    // preview from briefly observing a disconnected, empty timeline and also
    // avoids a stale render re-introducing the edge on the first click.
    const nextNodes = freeNodesRef.current.map((node) =>
      node.id === targetNode.id
        ? { ...node, operationConfig: nextConfig }
        : node,
    );
    setFreeNodesSync(nextNodes);
    setFreeEdgesSync(nextEdges);
    message.success(`已从时间轴移除${clip.title}`);
  }

  function updateFreeNode(
    id: string,
    patch: Partial<CanvasP0Node>,
    options: { runtime?: boolean; historyKey?: string } = {},
  ) {
    const current = freeNodesRef.current.find((node) => node.id === id);
    const keys = Object.keys(patch);
  const runtimeOnly =
      options.runtime ||
      keys.every((key) =>
        [
          "status",
          "message",
          "artifactIds",
          "previewUrl",
          "previewKind",
          "outputUri",
          "remoteUrl",
          "variants",
          "selectedVariantId",
          "inputFingerprint",
          "cacheHit",
          "runHistory",
        ].includes(key),
      );
    if (
      current?.locked &&
      keys.some((key) => !["x", "y", "locked"].includes(key)) &&
      !runtimeOnly
    ) {
      message.warning("节点已锁定，请先解锁再修改配置");
      return;
    }
    if (!runtimeOnly) {
      rememberCanvasEdit(options.historyKey || `node:${id}`, 700);
      userEditedCanvasRef.current = true;
    }
    const updated = freeNodesRef.current.map((node) => {
      if (node.id !== id) return node;
      const next = { ...node, ...patch };
      if (patch.selectedVariantId && next.variants?.length) {
        const selected = next.variants.find(
          (variant) => variant.id === patch.selectedVariantId,
        );
        if (selected) {
          next.previewUrl =
            selected.previewUrl ||
            selected.remoteUrl ||
            selected.outputUri ||
            null;
          next.previewKind = selected.previewKind || next.previewKind;
          next.outputUri = selected.outputUri || null;
          next.remoteUrl = selected.remoteUrl || null;
          next.artifactIds = selected.artifactId
            ? [selected.artifactId]
            : next.artifactIds;
        }
      }
      return next;
    });
    setFreeNodesSync(updated);
  }

  function deleteFreeNode(id: string) {
    const target = freeNodesRef.current.find((node) => node.id === id);
    if (target?.locked) {
      message.warning("节点已锁定，请先解锁再删除");
      return;
    }
    rememberCanvasEdit(`delete-node:${id}`);
    userEditedCanvasRef.current = true;
    setFreeNodesSync((prev) => prev.filter((node) => node.id !== id));
    setFreeEdgesSync((prev) => prev.filter((e) => e.from !== id && e.to !== id));
    setSelectedFreeNode((cur) => (cur === id ? null : cur));
    setSelectedEdge(null);
  }

  function currentFreeGraph(edges = freeEdgesRef.current): FreeGraph {
    return {
      nodes: freeNodesRef.current,
      edges,
      styleLock: freeNodesRef.current.find((n) => n.styleLock)?.styleLock,
    };
  }

  /** Wire two free nodes, respecting canvas rules (e.g. video needs image upstream). */
  function connectFreeNodes(from: string, to: string): boolean {
    const lockedEndpoint = freeNodesRef.current.find(
      (node) => (node.id === from || node.id === to) && node.locked,
    );
    if (lockedEndpoint) {
      message.warning("节点已锁定，请先解锁再修改连线");
      return false;
    }
    const blocked = connectBlockedReason(currentFreeGraph(), from, to);
    if (blocked) {
      message.warning(blocked);
      return false;
    }
    const graph = currentFreeGraph();
    const source = graph.nodes.find((node) => node.id === from);
    const target = graph.nodes.find((node) => node.id === to);
    const ports =
      source && target
        ? resolveCanvasPorts(source.kind, target.kind, graph.edges, to)
        : null;
    if (!ports) {
      message.warning("节点端口不兼容或目标输入已被占用");
      return false;
    }
    rememberCanvasEdit(`connect:${from}:${to}`);
    userEditedCanvasRef.current = true;
    setFreeEdgesSync((prev) => {
      const graph = currentFreeGraph(prev);
      if (!canConnect(graph, from, to)) return prev;
      return [
        ...prev,
        {
          id: `fe_${from}_${to}_${Date.now()}`,
          from,
          to,
          fromPort: ports.fromPort.name,
          toPort: ports.toPort.name,
        },
      ];
    });
    setSelectedEdge(null);
    return true;
  }

  function deleteFreeEdge(id: string) {
    const edge = freeEdgesRef.current.find((item) => item.id === id);
    const lockedIds = new Set(
      freeNodesRef.current.filter((node) => node.locked).map((node) => node.id),
    );
    if (edge && (lockedIds.has(edge.from) || lockedIds.has(edge.to))) {
      message.warning("节点已锁定，请先解锁再修改连线");
      return;
    }
    rememberCanvasEdit(`delete-edge:${id}`);
    userEditedCanvasRef.current = true;
    setFreeEdgesSync((prev) => prev.filter((e) => e.id !== id));
    setSelectedEdge(null);
  }

  /** Pick a node type from the wire-drop menu; create + wire it in one step. */
  function spawnFromMenu(kind: FreeNodeKind) {
    if (!spawnMenu) return;
    if (
      freeNodesRef.current.find((node) => node.id === spawnMenu.from)?.locked
    ) {
      message.warning("节点已锁定，请先解锁再修改连线");
      setSpawnMenu(null);
      return;
    }
    rememberCanvasEdit("spawn-node");
    const from = spawnMenu.from;
    const n = createFreeNode(
      kind,
      { x: spawnMenu.x, y: spawnMenu.y },
      {
        imageModel: form.image_model,
        videoModel: form.video_model,
        imageProvider: imageChannelOptions[0]?.id,
        videoProvider: videoChannelOptions[0]?.id,
        ...preferredVideoParameters(
          videoModelOptions.find((model) => model.id === form.video_model) ||
            videoModelOptions[0],
        ),
      },
    );
    const currentNodes = freeNodesRef.current;
    const nextNodes = [...currentNodes, n];
    const previousEdges = freeEdgesRef.current;
    const nextEdges = (() => {
      const graph: FreeGraph = {
        nodes: nextNodes,
        edges: previousEdges,
        styleLock: nextNodes.find((item) => item.styleLock)?.styleLock,
      };
      const blocked = connectBlockedReason(graph, from, n.id);
      if (blocked) {
        // Node still appears so the user can rewire later; explain the miss.
        queueMicrotask(() =>
          message.warning(`节点已创建，但未连线：${blocked}`),
        );
        return previousEdges;
      }
      const source = nextNodes.find((node) => node.id === from);
      const ports = source
        ? resolveCanvasPorts(source.kind, n.kind, previousEdges, n.id)
        : null;
      if (!ports) {
        queueMicrotask(() =>
          message.warning("节点已创建，但目标输入端口不兼容或已被占用"),
        );
        return previousEdges;
      }
      return [
        ...previousEdges,
        {
          id: `fe_${from}_${n.id}_${Date.now()}`,
          from,
          to: n.id,
          fromPort: ports.fromPort.name,
          toPort: ports.toPort.name,
        },
      ];
    })();
    replaceFreeGraph({
      nodes: nextNodes,
      edges: nextEdges,
      styleLock: nextNodes.find((item) => item.styleLock)?.styleLock,
    });
    setSelectedNode(null);
    setMarqueeIds([n.id]);
    setSelectedFreeNode(n.id);
    setSpawnMenu(null);
  }

  /** Convert screen coords to canvas world coords (transform container space). */
  function toCanvasPoint(clientX: number, clientY: number) {
    return {
      x: (clientX - pan.x) / zoom,
      y: (clientY - pan.y - 52) / zoom,
    };
  }

  /** Drag from an output port; release over a node to wire it (LiveArt-style). */
  function onWireStart(e: React.PointerEvent, fromId: string) {
    e.stopPropagation();
    const start = toCanvasPoint(e.clientX, e.clientY);
    setWire({
      from: fromId,
      x: start.x,
      y: start.y,
      hoverTarget: null,
      hoverValid: null,
    });
    const resolveHover = (clientX: number, clientY: number) => {
      const el = document.elementFromPoint(clientX, clientY);
      const nodeEl = el?.closest?.("[data-free-node]") as HTMLElement | null;
      const toId = nodeEl?.getAttribute("data-free-node");
      if (!toId || toId === fromId) {
        return {
          hoverTarget: null as string | null,
          hoverValid: null as boolean | null,
        };
      }
      return {
        hoverTarget: toId,
        hoverValid: canConnect(currentFreeGraph(), fromId, toId),
      };
    };
    const move = (ev: PointerEvent) => {
      const p = toCanvasPoint(ev.clientX, ev.clientY);
      const hover = resolveHover(ev.clientX, ev.clientY);
      setWire((w) =>
        w
          ? {
              ...w,
              x: p.x,
              y: p.y,
              hoverTarget: hover.hoverTarget,
              hoverValid: hover.hoverValid,
            }
          : null,
      );
    };
    const up = (ev: PointerEvent) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      const p = toCanvasPoint(ev.clientX, ev.clientY);
      setWire(null);
      const el = document.elementFromPoint(ev.clientX, ev.clientY);
      const nodeEl = el?.closest?.("[data-free-node]") as HTMLElement | null;
      const toId = nodeEl?.getAttribute("data-free-node");
      if (toId && toId !== fromId) {
        // Dropped on an existing node → wire directly, no new node.
        connectFreeNodes(fromId, toId);
        return;
      }
      // Dropped on blank canvas → pick a node type to create & wire.
      setSpawnMenu({
        x: Math.max(16, p.x - FREE_NODE_W / 2),
        y: Math.max(16, p.y - 24),
        sx: Math.min(ev.clientX, window.innerWidth - 220),
        sy: Math.min(ev.clientY, window.innerHeight - 160),
        from: fromId,
      });
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  async function ensureCanvasJob(): Promise<string> {
    if (jobId) return jobId;
    const sourceDraftKey = layoutKeyRef.current;
    const sourceProjectId = activeProjectIdRef.current;
    if (canvasJobPromiseRef.current?.draftKey === sourceDraftKey) {
      return canvasJobPromiseRef.current.promise;
    }

    const promise = (async () => {
      const created = await createVideoJob({
        project_name: canvasTitle || "未命名项目",
        image_model: form.image_model || undefined,
        video_model: form.video_model || undefined,
        variant_count: Math.max(
          1,
          Math.min(5, Number(form.variant_count) || 1),
        ),
        tts_enabled: Boolean(form.tts_enabled),
        agent_runtime: "react",
        work_mode: "free",
      });
      const targetJobId = created.job_id;
      const savedEditSequence = canvasEditSeqRef.current;
      const graph = {
        nodes: freeNodesRef.current,
        edges: freeEdgesRef.current,
        styleLock: freeNodesRef.current.find((node) => node.styleLock)
          ?.styleLock,
      };
      const saved = await saveFreeGraph(targetJobId, graph);
      if (
        layoutKeyRef.current !== sourceDraftKey ||
        activeProjectIdRef.current !== sourceProjectId
      ) {
        return targetJobId;
      }
      setCanvasRevision(saved.revision);
      canvasPersistence.openProject(targetJobId, {
        graph,
        revision: saved.revision,
      });
      const editedDuringMaterialization =
        canvasEditSeqRef.current !== savedEditSequence;
      const latestGraph = editedDuringMaterialization
        ? {
            nodes: freeNodesRef.current,
            edges: freeEdgesRef.current,
            styleLock: freeNodesRef.current.find((node) => node.styleLock)
              ?.styleLock,
          }
        : graph;
      userEditedCanvasRef.current = editedDuringMaterialization;
      if (editedDuringMaterialization) {
        canvasPersistence.setGraph(latestGraph);
      }
      try {
        localStorage.setItem(
          FREE_KEY(targetJobId),
          JSON.stringify(latestGraph),
        );
      } catch {
        /* ignore storage quota / private-mode errors */
      }
      materializedDraftRef.current = {
        from: sourceDraftKey,
        to: targetJobId,
      };
      activateProjectTarget(targetJobId);
      selectAgentProject(targetJobId);
      setJobId(targetJobId);
      navigate(`/projects/${targetJobId}`, { replace: true });
      return targetJobId;
    })();

    canvasJobPromiseRef.current = { draftKey: sourceDraftKey, promise };
    try {
      return await promise;
    } finally {
      if (canvasJobPromiseRef.current?.promise === promise) {
        canvasJobPromiseRef.current = null;
      }
    }
  }

  useEffect(() => {
    if (
      !isNewProject ||
      jobId ||
      freeNodes.length === 0 ||
      !userEditedCanvasRef.current
    )
      return;
    const timer = window.setTimeout(() => {
      void ensureCanvasJob()
        .then(() => refreshProjects())
        .catch((reason) => {
          setError(
            reason instanceof Error
              ? `草稿保存失败：${reason.message}`
              : `草稿保存失败：${String(reason)}`,
          );
        });
    }, 120);
    return () => window.clearTimeout(timer);
    // The edit sequence and refs provide the in-flight fence; triggering on
    // the first node is enough to give every meaningful draft a stable URL.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [freeNodes.length, isNewProject, jobId]);

  async function refreshCanvasVersions() {
    if (!jobId) return;
    try {
      const result = await listFreeGraphVersions(jobId);
      setCanvasVersions(result.versions);
    } catch (error) {
      message.error(
        error instanceof Error ? error.message : "版本列表加载失败",
      );
    }
  }

  async function prepareCanvasRun(scope: "all" | "downstream" | "selected") {
    const roots =
      scope === "downstream"
        ? selectedFreeNode
          ? [selectedFreeNode]
          : selectedFreeNodeIds().slice(0, 1)
        : scope === "selected"
          ? selectedFreeNodeIds()
          : [];
    const ordered = executionOrder(
      { nodes: freeNodesRef.current, edges: freeEdgesRef.current },
      scope,
      roots,
    );
    if (ordered.blocked) {
      message.warning(ordered.blocked);
      return;
    }
    if (ordered.nodeIds.length === 0) {
      message.info("当前范围没有需要运行的未锁定节点");
      return;
    }
    let estimate = unknownEstimate(ordered.nodeIds.length);
    if (jobId) {
      try {
        estimate = await estimateFreeNodes(
          jobId,
          ordered.nodeIds,
          freeNodesRef.current.filter((node) =>
            ordered.nodeIds.includes(node.id),
          ),
        );
      } catch {
        message.info("渠道未配置估算费率，本次将显示未知费用和耗时");
      }
    }
    setPendingCanvasRun({
      nodeIds: ordered.nodeIds,
      rootNodeIds: roots,
      scope,
      estimate,
    });
  }

  async function enqueueCanvasRun(
    nodeIds: string[],
    force = false,
    scope: "all" | "downstream" | "selected" = "selected",
    rootNodeIds: string[] = nodeIds,
  ) {
    if (
      !canSubmitCanvasTasks({ online: navigator.onLine, paused: queuePaused })
    ) {
      message.info(
        queuePaused
          ? "已暂停提交新任务；服务器中已派发的任务会继续运行"
          : "当前离线，无法提交新任务；服务器活动会在联网后恢复同步",
      );
      return;
    }
    try {
      const targetJobId = await ensureCanvasJob();
      const graph = {
        nodes: freeNodesRef.current,
        edges: freeEdgesRef.current,
        styleLock: freeNodesRef.current.find((node) => node.styleLock)
          ?.styleLock,
      };
      const persistence = canvasPersistence.getSnapshot();
      if (persistence.projectId === targetJobId) {
        canvasPersistence.setGraph(graph);
        await canvasPersistence.retry();
        const latest = canvasPersistence.getSnapshot();
        if (latest.status === "conflict") {
          message.warning(
            "画布存在版本冲突：请先在顶部横幅选择保留本地或加载服务器，再运行节点",
          );
          return;
        }
        if (latest.status !== "saved") {
          message.error(
            `画布尚未保存，节点未入队：${latest.error || "请稍后重试"}`,
          );
          return;
        }
      }
      const response = await enqueueCanvasTasks(targetJobId, {
        node_ids: [...new Set(nodeIds)],
        ...(scope === "downstream"
          ? { root_node_ids: [...new Set(rootNodeIds)] }
          : {}),
        scope,
        force,
        client_request_id: createCanvasClientRequestId("run"),
      });
      canvasTasksRef.current = reconcileCanvasTasks(
        { ...canvasTaskState, tasks: canvasTasksRef.current },
        response.tasks,
      ).tasks;
      setCanvasTaskState((current) =>
        reconcileCanvasTasks(current, response.tasks),
      );
      message.success(`已提交 ${response.tasks.length} 个画布任务`);
    } catch (error) {
      message.error(
        error instanceof Error ? error.message : "画布任务提交失败",
      );
    }
  }

  function toggleCanvasQueuePause() {
    const next = !queuePaused;
    setQueuePaused(next);
    message.info(
      next
        ? "已暂停提交新任务；服务器中已派发的任务会继续运行"
        : "已恢复提交新任务",
    );
  }

  async function cancelCanvasRun(taskId?: string) {
    if (!jobId) return;
    const targets = canvasTasksRef.current.filter(
      (task) => task.cancellable && (!taskId || task.id === taskId),
    );
    if (targets.length === 0) {
      message.info("没有可取消的服务器任务");
      return;
    }
    try {
      const cancelled = await Promise.all(
        targets.map((task) => cancelCanvasTask(jobId, task.id)),
      );
      canvasTasksRef.current = reconcileCanvasTasks(
        { ...canvasTaskState, tasks: canvasTasksRef.current },
        cancelled,
      ).tasks;
      setCanvasTaskState((current) => reconcileCanvasTasks(current, cancelled));
      if (cancelled.length === 1)
        message.info(canvasCancellationMessage(cancelled[0]));
      else
        message.info(
          `已取消 ${cancelled.length} 个平台任务；渠道可能仍在处理，但结果不会写回画布`,
        );
    } catch (error) {
      message.error(error instanceof Error ? error.message : "取消任务失败");
    }
  }

  async function retryCanvasRun(taskId: string) {
    if (!jobId) return;
    try {
      const retried = await retryCanvasTask(
        jobId,
        taskId,
        createCanvasClientRequestId("retry"),
      );
      canvasTasksRef.current = reconcileCanvasTasks(
        { ...canvasTaskState, tasks: canvasTasksRef.current },
        [retried],
      ).tasks;
      setCanvasTaskState((current) => reconcileCanvasTasks(current, [retried]));
      message.success(canvasRetryMessage());
    } catch (error) {
      message.error(error instanceof Error ? error.message : "重试任务失败");
    }
  }

  function toggleSelectedNodeLock() {
    if (!selectedFreeNode) return;
    const node = freeNodesRef.current.find(
      (item) => item.id === selectedFreeNode,
    );
    if (!node) return;
    updateFreeNode(
      node.id,
      { locked: !node.locked },
      { historyKey: `lock:${node.id}` },
    );
    message.success(node.locked ? "节点已解锁" : "节点已锁定");
  }

  async function restoreNodeRun(record: FreeNodeRunRecord) {
    if (!selectedFreeNode || record.status !== "success") return;
    if (jobId && record.taskId) {
      try {
        const restored = await restoreCanvasHistoryResult(jobId, record.taskId);
        updateFreeNode(
          selectedFreeNode,
          restored.node_patch as Partial<CanvasP0Node>,
          {
            runtime: true,
          },
        );
        message.success("已恢复历史结果，未调用模型渠道");
        return;
      } catch (error) {
        message.error(
          error instanceof Error ? error.message : "恢复历史结果失败",
        );
        return;
      }
    }
    const selected =
      record.variants?.find(
        (variant) => variant.id === record.selectedVariantId,
      ) || record.variants?.[0];
    const restoredArtifactId = selected?.artifactId || record.artifactIds?.[0];
    updateFreeNode(
      selectedFreeNode,
      {
        status: "success",
        variants: record.variants,
        selectedVariantId:
          selected?.id || record.selectedVariantId || undefined,
        artifactIds: record.artifactIds,
        outputUri: selected?.outputUri || record.outputUri || null,
        remoteUrl: selected?.remoteUrl || record.remoteUrl || null,
        previewUrl:
          selected?.remoteUrl ||
          record.remoteUrl ||
          (restoredArtifactId && jobId
            ? artifactContentUrl(jobId, restoredArtifactId)
            : selected?.outputUri || record.outputUri || null),
        previewKind: selected?.previewKind || record.previewKind || null,
        content: record.content ?? undefined,
        inputFingerprint: undefined,
        cacheHit: false,
        message: "已恢复历史结果",
      },
      { runtime: true },
    );
    userEditedCanvasRef.current = true;
    canvasEditSeqRef.current += 1;
    message.success("已恢复历史结果，较新的生成记录仍会保留");
  }

  async function rerunNodeFromHistory(record: FreeNodeRunRecord) {
    if (!jobId || !record.taskId) return;
    try {
      const task = await rerunCanvasHistory(
        jobId,
        record.taskId,
        createCanvasClientRequestId("history"),
      );
      setCanvasTaskState((current) => reconcileCanvasTasks(current, [task]));
      message.success("已按历史配置创建新的运行任务");
    } catch (error) {
      message.error(
        error instanceof Error ? error.message : "按历史配置重跑失败",
      );
    }
  }

  async function restoreCanvasVersion(version: number) {
    if (!jobId) return;
    try {
      rememberCanvasEdit(`restore-version:${version}`);
      const restored = await restoreFreeGraphVersion(
        jobId,
        version,
        canvasRevisionRef.current,
      );
      const graph = normalizeFreeGraph(restored, jobId);
      userEditedCanvasRef.current = false;
      canvasPersistence.acceptServer(jobId, {
        graph,
        revision: restored.revision,
      });
      replaceFreeGraph(graph);
      setCanvasRevision(restored.revision);
      message.success(`已将画布版本 v${version} 恢复为新的当前版本`);
      void refreshCanvasVersions();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "版本恢复失败");
    }
  }

  function retryCanvasSave() {
    void canvasPersistence.retry();
  }

  function loadServerCanvas() {
    canvasPersistence.loadServer();
    const snapshot = canvasPersistence.getSnapshot();
    if (!snapshot.graph || snapshot.baseRevision === null) return;
    const graph = normalizeFreeGraph(snapshot.graph, jobId);
    userEditedCanvasRef.current = false;
    canvasRecoveryRef.current = {
      ...canvasRecoveryRef.current,
      source: "none",
      protected: false,
      graph: null,
    };
    replaceFreeGraph(graph);
    setCanvasRevision(snapshot.baseRevision);
    message.info("已加载服务器版本，本地冲突草稿已放弃");
  }

  function keepLocalCanvas() {
    userEditedCanvasRef.current = true;
    void canvasPersistence.keepLocal();
  }

  function onFreeNodeDragStart(e: React.PointerEvent, id: string) {
    e.stopPropagation();
    const node = freeNodes.find((x) => x.id === id);
    if (!node) return;
    freeDrag.current = {
      id,
      ox: e.clientX,
      oy: e.clientY,
      nx: node.x,
      ny: node.y,
      moved: false,
    };
    const move = (ev: PointerEvent) => {
      if (!freeDrag.current) return;
      const d = freeDrag.current;
      if (Math.abs(ev.clientX - d.ox) + Math.abs(ev.clientY - d.oy) > 3) {
        if (!d.moved) rememberCanvasEdit(`drag-node:${d.id}`);
        d.moved = true;
      }
      const z = zoomRef.current || 1;
      updateFreeNode(
        d.id,
        {
          x: d.nx + (ev.clientX - d.ox) / z,
          y: d.ny + (ev.clientY - d.oy) / z,
        },
        { runtime: true },
      );
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      if (!freeDrag.current) return;
      // A real drag (not a click) will still emit a click event on release —
      // suppress it so the config inspector does not pop open.
      if (freeDrag.current.moved) suppressFreeNodeClick.current = true;
      freeDrag.current = null;
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
  }

  const applyServerFreeGraph = useCallback(
    (
      targetJobId: string,
      raw: unknown,
      revision?: number,
      options: {
        runtimeUpdate?: boolean;
        refreshSequence?: number;
        projectEpoch?: number;
      } = {},
    ): boolean => {
      if (targetJobId !== activeProjectIdRef.current) return false;
      if (
        options.projectEpoch !== undefined &&
        options.projectEpoch !== canvasProjectEpochRef.current
      ) {
        return false;
      }
      if (options.refreshSequence === undefined) {
        // Agent stream mutations are authoritative runtime updates. Invalidate
        // an older polling response that may still be in flight, otherwise it
        // can arrive afterward and replace the Agent graph at the same
        // revision.
        canvasRefreshSequenceRef.current += 1;
      }
      if (
        options.refreshSequence !== undefined &&
        options.refreshSequence !== canvasRefreshSequenceRef.current
      ) {
        return false;
      }
      if (
        !raw ||
        typeof raw !== "object" ||
        !Array.isArray((raw as { nodes?: unknown }).nodes)
      )
        return false;
      let graph = normalizeFreeGraph(raw, targetJobId);
      const serverGraph = graph;
      const serverReason = String((raw as { reason?: unknown }).reason || "");
      const runtimeRevision =
        options.runtimeUpdate ||
        serverReason === "generation_result" ||
        serverReason === "history_restore";
      const activeQueueByNode = new Map(
        canvasTasksRef.current
          .filter(
            (task) => task.status === "pending" || task.status === "running",
          )
          .map((task) => [task.node_id, task]),
      );
      // Agent mutation events carry the authoritative revision inside their
      // graph payload. Reading it here keeps autosave based on the new head
      // instead of repeatedly writing against revision 1 and receiving 409.
      const serverRevision = canvasGraphRevision(raw, revision);
      const reportedCanWrite = (raw as { can_write?: unknown }).can_write;
      if (typeof reportedCanWrite === "boolean") {
        projectCanWriteRef.current = reportedCanWrite;
        setProjectCanWrite(reportedCanWrite);
        setProjectAccessRole(
          typeof (raw as { access_role?: unknown }).access_role === "string"
            ? String((raw as { access_role: string }).access_role)
            : null,
        );
        canvasPersistence.setWritable(reportedCanWrite);
      }
      if (!projectCanWriteRef.current) {
        canvasRecoveryRef.current = {
          projectKey: targetJobId,
          source: "none",
          protected: false,
          graph: null,
        };
        userEditedCanvasRef.current = false;
        canvasPersistence.openProject(targetJobId, {
          graph: serverGraph,
          revision: serverRevision,
        });
        replaceFreeGraph(serverGraph);
        setCanvasRevision(serverRevision);
        return true;
      }
      const persistenceBeforeOpen = canvasPersistence.getSnapshot();
      const renderedLocalGraph: FreeGraph = {
        nodes: freeNodesRef.current,
        edges: freeEdgesRef.current,
        styleLock: freeNodesRef.current.find((node) => node.styleLock)
          ?.styleLock,
      };
      // During the first route/task effects, React state and the imperative
      // refs can briefly be empty even though the recovery snapshot is still
      // the only copy containing the media nodes. Read that snapshot again at
      // the point where a server response is about to be applied, but only
      // while recovery is still protected. A user-cleared canvas releases the
      // protection in rememberCanvasEdit(), so this cannot resurrect an
      // intentional clear.
      const recovery = canvasRecoveryRef.current;
      const protectedGraph =
        recovery.projectKey === targetJobId && recovery.protected
          ? recovery.graph
          : null;
      const persistedRecovery =
        recovery.projectKey === targetJobId && recovery.protected && !protectedGraph
          ? loadRecoveredFreeGraph(targetJobId)
          : null;
      const recoveredGraph = protectedGraph || persistedRecovery?.graph || null;
      const renderedIsUsable =
        renderedLocalGraph.nodes.length > 0 || renderedLocalGraph.edges.length > 0;
      const recoveredGraphWithData =
        recoveredGraph &&
        (recoveredGraph.nodes.length > 0 || recoveredGraph.edges.length > 0)
          ? recoveredGraph
          : null;
      const protectedGraphShouldWin = Boolean(
        recoveredGraphWithData &&
          renderedIsUsable &&
          hasMissingRecoveredMedia(recoveredGraphWithData, renderedLocalGraph),
      );
      const localGraph =
        protectedGraphShouldWin && recoveredGraphWithData
          ? recoveredGraphWithData
          : renderedIsUsable
            ? renderedLocalGraph
            : recoveredGraphWithData || renderedLocalGraph;
      const localRecovery =
        canvasRecoveryRef.current.projectKey === targetJobId &&
        canvasRecoveryRef.current.protected &&
        (localGraph.nodes.length > 0 || localGraph.edges.length > 0);
      const localRevision =
        persistenceBeforeOpen.projectId === targetJobId &&
        persistenceBeforeOpen.baseRevision !== null
          ? persistenceBeforeOpen.baseRevision
          : canvasRevisionRef.current;
      const refreshSelection = selectFreeGraphForRefresh({
        localGraph,
        localRevision,
        serverGraph,
        serverRevision,
        localRecovery,
        preserveLocalOnEmpty: localRecovery,
        serverReason,
      });
      graph = refreshSelection.graph;
      if (localRecovery && !refreshSelection.preservedLocal) {
        canvasRecoveryRef.current = {
          projectKey: targetJobId,
          source: "none",
          protected: false,
          graph: null,
        };
      }
      const preservesLocalGraph =
        refreshSelection.preservedLocal &&
        (localGraph.nodes.length > 0 || localGraph.edges.length > 0);
      // A recovered graph may already be rendered before the first API
      // refresh finishes. Decide which graph is safe to bind before
      // openProject() — reconcileServer() cannot protect this first bind.
      const graphForInitialBind = userEditedCanvasRef.current
        ? localGraph
        : refreshSelection.graph;
      const revisionForInitialBind = userEditedCanvasRef.current
        ? localRevision
        : refreshSelection.revision;
      if (canvasPersistence.getSnapshot().projectId !== targetJobId) {
        if (preservesLocalGraph) {
          canvasPersistence.openProject(
            targetJobId,
            serverRevision >= localRevision
              ? { graph: serverGraph, revision: serverRevision }
              : { graph: localGraph, revision: localRevision },
          );
          canvasPersistence.setGraph(localGraph);
        } else if (userEditedCanvasRef.current) {
          canvasPersistence.openProject(targetJobId, {
            graph: localGraph,
            revision: revisionForInitialBind,
          });
          canvasPersistence.setGraph(localGraph);
        } else {
          canvasPersistence.openProject(targetJobId, {
            graph: graphForInitialBind,
            revision: revisionForInitialBind,
          });
        }
      } else if (preservesLocalGraph) {
        const current = canvasPersistence.getSnapshot();
        if (
          current.baseRevision === null ||
          serverRevision > current.baseRevision
        ) {
          canvasPersistence.rebaseLocal(
            targetJobId,
            localGraph,
            serverRevision,
          );
        } else if (current.status === "saved") {
          canvasPersistence.setGraph(localGraph);
        }
      }

      if (activeQueueByNode.size > 0) {
        graph = {
          ...graph,
          nodes: graph.nodes.map((serverNode) => {
          const task = activeQueueByNode.get(serverNode.id);
          if (!task) return serverNode;
          const restored = restoreEditableSnapshot(
            { nodes: [serverNode], edges: [] },
            freeNodesRef.current,
          ).nodes[0];
          if (task.status !== "pending" && task.status !== "running") {
            return restored;
          }
          return {
            ...restored,
            status: "running",
            message: task.stage
              ? `${task.stage}${task.progress == null ? "" : ` ${Math.round(task.progress)}%`}`
              : task.status === "pending"
                ? "等待服务器派发…"
                : "运行中…",
          };
          }),
        };
      }

      const currentPersistence = canvasPersistence.getSnapshot();
      const shouldRebaseRuntime =
        userEditedCanvasRef.current &&
        currentPersistence.projectId === targetJobId &&
        runtimeRevision &&
        (serverRevision > (currentPersistence.baseRevision || 0) ||
          (currentPersistence.status === "conflict" &&
            currentPersistence.serverRevision === serverRevision));
      let runtimeRebased = false;
      if (shouldRebaseRuntime) {
        const authoritativeRuntimeGraph = serverGraph;
        graph = mergeServerRuntimeGraph(localGraph, authoritativeRuntimeGraph);
        graph = mergeProfessionalDocumentResults(
          graph,
          authoritativeRuntimeGraph,
        );
        if (
          JSON.stringify(graph) ===
          JSON.stringify(normalizeFreeGraph(raw, targetJobId))
        ) {
          canvasPersistence.acceptServer(targetJobId, {
            graph,
            revision: serverRevision,
          });
        } else {
          canvasPersistence.rebaseLocal(targetJobId, graph, serverRevision);
        }
        runtimeRebased = true;
      } else if (
        userEditedCanvasRef.current &&
        serverRevision === canvasRevisionRef.current
      ) {
        const localEditable = createEditableSnapshot(
          freeNodesRef.current,
          freeEdgesRef.current,
        );
        const rebased = restoreEditableSnapshot(localEditable, graph.nodes);
        canvasPersistence.setGraph({
          ...graph,
          nodes: rebased.nodes,
          edges: rebased.edges,
        });
      }
      if (!runtimeRebased) {
        canvasPersistence.reconcileServer(targetJobId, {
          graph: serverGraph,
          revision: serverRevision,
        }, {
          preserveLocalOnEmpty: localRecovery,
          preserveLocalOnIncomplete: localRecovery,
          isIncompleteServerGraph: hasMissingRecoveredMedia,
        });
      }
      const persistence = canvasPersistence.getSnapshot();
      const selectedDisplayGraph = normalizeFreeGraph(
        preservesLocalGraph ? localGraph : persistence.graph || graph,
        targetJobId,
      );
      // Persistence can briefly settle on an empty server head after the
      // image node is already visible (for example, a bootstrap read racing
      // an autosave). Keep that rendered graph as the display source and
      // re-enter the local-save path so the next save restores it durably.
      const renderedDisplaySelection = selectDisplayedFreeGraph({
        renderedGraph: renderedLocalGraph,
        protectedGraph: recoveredGraph,
        selectedGraph: selectedDisplayGraph,
        preserveRenderedOnEmpty:
          serverGraph.nodes.length === 0 && serverGraph.edges.length === 0,
        preserveRenderedOnIncomplete:
          !runtimeRevision &&
          (localRecovery ||
            preservesLocalGraph ||
            hasMissingRecoveredMedia(renderedLocalGraph, serverGraph)),
        authoritative: runtimeRevision,
      });
      const displayGraph = normalizeFreeGraph(
        renderedDisplaySelection.graph,
        targetJobId,
      );
      const hasLocalEdit =
        preservesLocalGraph ||
        renderedDisplaySelection.preservedRendered ||
        persistence.status !== "saved";
      userEditedCanvasRef.current = hasLocalEdit;
      if (
        renderedDisplaySelection.preservedRendered &&
        persistence.graphJson !== JSON.stringify(displayGraph)
      ) {
        canvasPersistence.setGraph(displayGraph);
      }
      // Keep imperative reads in the same turn in sync with the rendered graph.
      // Agent tool.result handling can materialize a media node immediately
      // after this function, before React has committed the state update.
      replaceFreeGraph(displayGraph);
      setCanvasRevision(persistence.baseRevision ?? serverRevision);
      if (hasLocalEdit && localRecoveryNoticeRef.current !== targetJobId) {
        localRecoveryNoticeRef.current = targetJobId;
        message.info("检测到本地画布草稿，已保留并等待保存或冲突处理");
      }
      try {
        localStorage.setItem(
          FREE_KEY(targetJobId),
          JSON.stringify(displayGraph),
        );
      } catch {
        /* ignore */
      }
      return !hasLocalEdit;
    },
    [canvasPersistence, replaceFreeGraph],
  );

  const refreshCanvasActivity = useCallback(
    async (id?: string, options: { refreshGraph?: boolean } = {}) => {
      const target = (id ?? jobId).trim();
      if (!target) return;
      const refreshSequence = ++canvasRefreshSequenceRef.current;
      const projectEpoch = canvasProjectEpochRef.current;
      try {
        const result = await listCanvasTasks(target);
        if (
          target !== activeProjectIdRef.current ||
          refreshSequence !== canvasRefreshSequenceRef.current ||
          projectEpoch !== canvasProjectEpochRef.current
        )
          return;
        const previous = new Map(
          canvasTasksRef.current.map((task) => [task.id, task.status]),
        );
        const hasCompletion = result.tasks.some(
          (task) =>
            previous.get(task.id) !== task.status &&
            ["success", "cached", "skipped", "failed", "cancelled"].includes(
              task.status,
            ),
        );
        // Update the imperative task snapshot before applying the completed
        // server graph. Otherwise applyServerFreeGraph can still see the old
        // running task and overwrite the fresh success node back to running.
        const nextActivity = reconcileCanvasTasks(
          {
            tasks: canvasTasksRef.current,
            connection: "online",
            loaded: canvasTasksRef.current.length > 0,
            lastSyncedAt: null,
          },
          result.tasks,
        );
        canvasTasksRef.current = nextActivity.tasks;
        setCanvasTaskState(nextActivity);
        if (hasCompletion || options.refreshGraph) {
          const [graph, artifactResult] = await Promise.all([
            getFreeGraph(target),
            getJobArtifacts(target),
          ]);
          if (
            target !== activeProjectIdRef.current ||
            refreshSequence !== canvasRefreshSequenceRef.current ||
            projectEpoch !== canvasProjectEpochRef.current
          )
            return;
          applyServerFreeGraph(target, graph, graph.revision, {
            refreshSequence,
            projectEpoch,
          });
          setArtifacts(artifactResult.artifacts);
        }
      } catch {
        setCanvasTaskState((current) => markCanvasTasksOffline(current));
      }
    },
    [applyServerFreeGraph, jobId],
  );

  useEffect(() => {
    const projectEpoch = canvasProjectEpochRef.current;
    const recovery = canvasRecoveryRef.current;
    const currentNodes = freeNodesRef.current;
    const recovered =
      recovery.projectKey === layoutKey && recovery.protected
        ? loadRecoveredFreeGraph(layoutKey).graph
        : null;
    const persistenceGraph = canvasPersistence.getSnapshot().graph;
    const persistedNodes =
      canvasPersistence.getSnapshot().projectId === layoutKey &&
      persistenceGraph &&
      typeof persistenceGraph === "object" &&
      Array.isArray((persistenceGraph as FreeGraph).nodes)
        ? (persistenceGraph as FreeGraph).nodes
        : null;
    const nodesForReconcile =
      currentNodes.length > 0
        ? currentNodes
        : recovered && recovery.protected
          ? recovered.nodes
          : persistedNodes || currentNodes;
    // A task poll can run while project hydration is still settling. An empty
    // candidate means there is no node state to reconcile; writing [] here
    // would erase a graph that another hydration effect has just restored.
    if (nodesForReconcile.length === 0) return;
    const nextNodes = reconcileCanvasNodeTaskStates(
      nodesForReconcile,
      canvasTaskState.tasks,
    );
    if (projectEpoch !== canvasProjectEpochRef.current) return;
    setFreeNodesSync(nextNodes);
  }, [canvasPersistence, canvasTaskState.tasks, layoutKey, setFreeNodesSync]);

  const refreshJob = useCallback(
    async (id?: string) => {
      const target = (id ?? jobId).trim();
      if (!target) return;
      const refreshSequence = ++canvasRefreshSequenceRef.current;
      const projectEpoch = canvasProjectEpochRef.current;
      try {
        const [j, a, authoritativeGraph, activity] = await Promise.all([
          getVideoJob(target),
          getJobArtifacts(target),
          getFreeGraph(target),
          listCanvasTasks(target),
        ]);
        // Navigation may have happened while these requests were in flight.
        // Discarding the late response avoids cross-project canvas replacement.
        if (
          target !== activeProjectIdRef.current ||
          refreshSequence !== canvasRefreshSequenceRef.current ||
          projectEpoch !== canvasProjectEpochRef.current
        )
          return;
        setJob(j);
        setArtifacts(a.artifacts);
        const nextActivity = reconcileCanvasTasks(
          {
            tasks: canvasTasksRef.current,
            connection: "online",
            loaded: canvasTasksRef.current.length > 0,
            lastSyncedAt: null,
          },
          activity.tasks,
        );
        canvasTasksRef.current = nextActivity.tasks;
        setCanvasTaskState(nextActivity);
        setJobId(j.job_id);
        void refreshAgentRunStatus(j.job_id);
        const metadata = j.metadata || {};
        const projectLlmSelection = {
          provider: String(metadata.llm_provider || ""),
          model: String(metadata.llm_model || ""),
        };
        projectAgentLlmSelectionRef.current =
          projectLlmSelection.provider && projectLlmSelection.model
            ? projectLlmSelection
            : null;
        if (
          projectLlmSelection.provider &&
          projectLlmSelection.model &&
          agentLlmChannelsRef.current.some(
            (channel) =>
              channel.id === projectLlmSelection.provider &&
              channel.models.includes(projectLlmSelection.model),
          )
        ) {
          setAgentLlmSelection(projectLlmSelection);
        }
        applyServerFreeGraph(
          j.job_id,
          authoritativeGraph,
          authoritativeGraph.revision,
          { refreshSequence, projectEpoch },
        );
        const plan = metadata.workflow_plan;
        const questions = Array.isArray(metadata.agent_questions)
          ? metadata.agent_questions.map(String).filter(Boolean)
          : [];
        const rawQuestionOptions = Array.isArray(metadata.agent_question_options)
          ? metadata.agent_question_options.map(String).filter(Boolean)
          : [];
        const questionOptions = normalizeAgentQuestionOptions(
          questions[0],
          rawQuestionOptions,
        );
        const metadataSessionId = String(metadata.agent_session_id || "");
        const selectedSessionId = activeAgentSessionIdRef.current;
        const metadataMatchesSession =
          !selectedSessionId || selectedSessionId === metadataSessionId;
        if (!metadataMatchesSession) {
          setAgentQuestions([]);
          setAgentQuestionOptions([]);
          setAgentPendingApproval(null);
          setAgentReply(null);
          setAgentStatus(null);
        } else {
          setAgentQuestions(questions);
          setAgentQuestionOptions(questionOptions);
          setAgentReply(
            typeof metadata.agent_response === "string"
              ? metadata.agent_response
              : null,
          );
        }
        if (
          metadataMatchesSession &&
          plan &&
          typeof plan === "object" &&
          Array.isArray((plan as { nodes?: unknown }).nodes)
        ) {
          const nodes = (plan as { nodes: unknown[] }).nodes;
          const interactionMode = String(metadata.agent_interaction || "plan");
          setAgentStatus(
            questions.length
              ? interactionMode === "continue"
                ? "Agent 已暂停，可继续执行"
                : "Agent 需要你确认关键信息"
              : interactionMode === "direct"
                ? "Agent 已选择直接处理"
                : interactionMode === "respond"
                  ? "Agent 已完成分析"
                  : interactionMode === "continue"
                    ? "Agent 已暂停，可继续执行"
                    : `Agent 已安排 ${nodes.length} 项能力`,
          );
        } else if (metadataMatchesSession && j.status === "PLANNING") {
          setAgentStatus("Agent 正在分析目标与上下文…");
        } else if (
          metadataMatchesSession &&
          metadata.agent_interaction === "direct"
        ) {
          setAgentStatus(
            metadata.agent_intent === "image_generation"
              ? "图片已生成"
              : "Agent 已完成直接处理",
          );
        } else if (
          metadataMatchesSession &&
          metadata.agent_interaction === "continue"
        ) {
          setAgentStatus("Agent 已暂停，可继续执行");
        } else {
          setAgentStatus(null);
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      }
    },
    [
      applyServerFreeGraph,
      jobId,
      refreshAgentRunStatus,
      setAgentStatus,
    ],
  );

  const loadAgentSessions = useCallback(
    async (targetJobId: string, preferredSessionId?: string | null) => {
      const loadSequence = ++agentSessionLoadSequence.current;
      setAgentSessionsLoading(true);
      try {
        const result = await listAgentSessions(targetJobId);
        if (
          loadSequence !== agentSessionLoadSequence.current ||
          targetJobId !== activeProjectIdRef.current
        )
          return;
        setAgentSessions(result.sessions);
        const selectedId =
          (preferredSessionId &&
          result.sessions.some((item) => item.id === preferredSessionId)
            ? preferredSessionId
            : result.latest_session_id) || null;
        if (!selectedId) {
          setActiveAgentSessionId(null);
          setAgentSessionMessages([]);
          setAgentSessionRuns([]);
          setAgentSessionHistoryVersion((value) => value + 1);
          return;
        }
        const detail = await getAgentSession(targetJobId, selectedId);
        if (
          loadSequence !== agentSessionLoadSequence.current ||
          targetJobId !== activeProjectIdRef.current
        )
          return;
        setActiveAgentSessionId(detail.session.id);
        setAgentSessionMessages(detail.messages);
        setAgentSessionRuns(detail.runs || []);
        setAgentSessionHistoryVersion((value) => value + 1);
        setSkillBinding(detail.active_skill || null);
        if (
          detail.active_skill &&
          detail.active_skill.availability &&
          detail.active_skill.availability !== "active" &&
          detail.active_skill.availability !== "private"
        ) {
          message.warning(
            skillAvailabilityMessage(detail.active_skill.availability),
          );
        }
        const recoverablePrompt = findRecoverableAgentPrompt(detail.messages);
        const restoredApproval = recoverablePrompt?.pendingApproval || null;
        const restoredOptions = recoverablePrompt?.questionOptions || [];
        setAgentQuestions(
          restoredApproval || restoredOptions.length > 0
            ? [recoverablePrompt?.message.content || ""]
            : [],
        );
        setAgentQuestionOptions(restoredOptions);
        setAgentPendingApproval(restoredApproval);
        setAgentReply(null);
        const latestRun = detail.runs?.at(-1);
        restoreAgentHistoryRun(latestRun || null);
        setAgentStatus(
          restoredApproval
            ? "Agent 等待审批"
            : restoredOptions.length > 0
              ? "Agent 等待你补充信息"
              : null,
        );
      } catch (e) {
        if (loadSequence !== agentSessionLoadSequence.current) return;
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (loadSequence === agentSessionLoadSequence.current) {
          setAgentSessionsLoading(false);
        }
      }
    },
    [restoreAgentHistoryRun, setAgentStatus],
  );

  useEffect(() => {
    // Mid-stream reloads race live deltas and can wipe the streaming
    // message; the send flow reloads history once the stream settles.
    if (busy) return;
    if (
      agentRunSettledRevision > 0 &&
      jobId &&
      activeAgentSessionIdRef.current
    ) {
      void loadAgentSessions(jobId, activeAgentSessionIdRef.current);
    }
    // `busy` is intentionally not a dependency: a settle event arriving
    // mid-turn is covered by the post-stream reload, and re-firing right
    // after the turn races the composer draft.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentRunSettledRevision, jobId, loadAgentSessions]);

  async function selectAgentSession(sessionId: string) {
    if (busy || !jobId || sessionId === activeAgentSessionIdRef.current) return;
    await loadAgentSessions(jobId, sessionId);
  }

  async function refreshSkillOptions() {
    setSkillOptionsLoading(true);
    try {
      // Picker only needs published skills; drafts cannot bind to a session.
      const result = await listCreativeSkills({
        limit: 100,
        status: "active",
      });
      setSkillOptions(result.skills);
    } catch (err) {
      setSkillOptions([]);
      message.error(err instanceof Error ? err.message : "加载 Skill 列表失败");
    } finally {
      setSkillOptionsLoading(false);
    }
  }

  async function ensureAgentSessionForSkill(): Promise<string | null> {
    if (activeAgentSessionIdRef.current) return activeAgentSessionIdRef.current;
    if (!jobId) {
      message.warning("请先打开一个项目（新项目可先发送消息或运行画布创建）");
      return null;
    }
    const targetJobId = jobId;
    const loadSequence = ++agentSessionLoadSequence.current;
    setAgentSessionsLoading(true);
    try {
      const detail = await createAgentSession(targetJobId);
      if (
        loadSequence !== agentSessionLoadSequence.current ||
        targetJobId !== activeProjectIdRef.current
      ) {
        return null;
      }
      setActiveAgentSessionId(detail.session.id);
      setAgentSessionMessages([]);
      setAgentSessionRuns([]);
      setSkillBinding(detail.active_skill || null);
      setAgentSessionHistoryVersion((value) => value + 1);
      setAgentSessions((current) => [
        detail.session,
        ...current.filter((item) => item.id !== detail.session.id),
      ]);
      setAgentQuestions([]);
      setAgentQuestionOptions([]);
      setAgentPendingApproval(null);
      setAgentReply(null);
      clearAgentRunView();
      return detail.session.id;
    } catch (err) {
      message.error(err instanceof Error ? err.message : "创建 Agent 会话失败");
      return null;
    } finally {
      if (loadSequence === agentSessionLoadSequence.current) {
        setAgentSessionsLoading(false);
      }
    }
  }

  async function prepareSkillMenu() {
    await refreshSkillOptions();
    // Binding requires a session; create one lazily so the picker is usable
    // immediately on a fresh project (no prior Agent messages).
    if (jobId && !activeAgentSessionIdRef.current) {
      await ensureAgentSessionForSkill();
    }
  }

  async function selectSkillForSession(skillId: string) {
    if (!jobId) {
      message.warning("请先打开一个项目");
      return;
    }
    setSkillBusy(true);
    try {
      const sessionId = await ensureAgentSessionForSkill();
      if (!sessionId) return;
      const result = await bindAgentSessionSkill(jobId, sessionId, skillId);
      setSkillBinding(result.binding);
      if (result.binding && result.binding.availability !== "active") {
        message.warning(skillAvailabilityMessage(result.binding.availability));
      } else {
        const name = result.binding?.name || "Skill";
        const version = result.binding?.version;
        message.success(
          version != null ? `已绑定 ${name} · v${version}` : `已绑定 ${name}`,
        );
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : "绑定 Skill 失败");
    } finally {
      setSkillBusy(false);
    }
  }

  async function clearSkillForSession() {
    if (!jobId || !activeAgentSessionIdRef.current) return;
    setSkillBusy(true);
    try {
      const result = await unbindAgentSessionSkill(
        jobId,
        activeAgentSessionIdRef.current,
      );
      setSkillBinding(result.binding);
      message.success("已取消 Skill 绑定");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "取消绑定失败");
    } finally {
      setSkillBusy(false);
    }
  }

  async function startAgentSession() {
    if (!jobId) {
      setActiveAgentSessionId(null);
      setAgentSessionMessages([]);
      setAgentSessionRuns([]);
      setAgentSessionHistoryVersion((value) => value + 1);
      setAgentQuestions([]);
      setAgentQuestionOptions([]);
      setAgentPendingApproval(null);
      setAgentReply(null);
      clearAgentRunView();
      setSkillBinding(null);
      return;
    }
    // Always create a fresh session (do not reuse ensureAgentSessionForSkill).
    const targetJobId = jobId;
    const loadSequence = ++agentSessionLoadSequence.current;
    setAgentSessionsLoading(true);
    try {
      const detail = await createAgentSession(targetJobId);
      if (
        loadSequence !== agentSessionLoadSequence.current ||
        targetJobId !== activeProjectIdRef.current
      ) {
        return;
      }
      setActiveAgentSessionId(detail.session.id);
      setAgentSessionMessages([]);
      setAgentSessionRuns([]);
      setSkillBinding(detail.active_skill || null);
      setAgentSessionHistoryVersion((value) => value + 1);
      setAgentSessions((current) => [
        detail.session,
        ...current.filter((item) => item.id !== detail.session.id),
      ]);
      setAgentQuestions([]);
      setAgentQuestionOptions([]);
      setAgentPendingApproval(null);
      setAgentReply(null);
      clearAgentRunView();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (loadSequence === agentSessionLoadSequence.current) {
        setAgentSessionsLoading(false);
      }
    }
  }

  const refreshProjects = useCallback(async () => {
    setProjectsLoading(true);
    try {
      const res = await listProjects(80, 0);
      setProjects(res.projects);
      setProjectsTotal(res.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setProjectsLoading(false);
    }
  }, []);

  const refreshAssets = useCallback(async () => {
    setAssetsLoading(true);
    try {
      const res = await listAssets(150, "all");
      setAssets(res.assets);
      setAssetsTotal(res.total);
      setAssetsVideoCount(res.video_count ?? 0);
      setAssetsImageCount(res.image_count ?? 0);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setAssetsLoading(false);
    }
  }, []);

  const refreshProviderConfigs = useCallback(async () => {
    setProviderConfigsLoading(true);
    try {
      const res = await listProviderConfigs();
      setProviderConfigs(res.configs || []);
      const mediaModels = await listMediaModels();
      applyAgentLlmCatalog(mediaModels.llm);
      setImageModelOptions(mediaModels.image_models || []);
      setVideoModelOptions(mediaModels.video_models || []);
      setImageChannelOptions(mediaModels.image_channels || []);
      setVideoChannelOptions(mediaModels.video_channels || []);
      setProcessingChannelOptions(mediaModels.processing_channels || []);
      setForm((prev) => ({
        ...prev,
        image_model:
          prev.image_model ||
          mediaModels.defaults?.image_model ||
          prev.image_model,
        video_model:
          prev.video_model ||
          mediaModels.defaults?.video_model ||
          prev.video_model,
      }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setProviderConfigsLoading(false);
    }
  }, [applyAgentLlmCatalog]);

  useEffect(() => {
    getCurrentUser()
      .then((response) => setCurrentUserRole(response.user.role))
      .catch(() => setCurrentUserRole(null));
  }, []);

  useEffect(() => {
    if (nav === "settings" && currentUserRole && currentUserRole !== "admin") {
      navigate("/projects", { replace: true });
    }
  }, [currentUserRole, navigate, nav]);

  useEffect(() => {
    void listTemplates()
      .then((res) => {
        setUgcTemplates(res.templates || []);
        if (res.default_template_id) {
          setForm((prev) =>
            prev.template_id
              ? prev
              : {
                  ...prev,
                  template_id: res.default_template_id,
                  style: res.default_template_id,
                },
          );
        }
      })
      .catch(() => {
        /* offline: Composer has local fallbacks */
      });
    void listMediaModels()
      .then((res) => {
        applyAgentLlmCatalog(res.llm);
        setImageModelOptions(res.image_models || []);
        setVideoModelOptions(res.video_models || []);
        setImageChannelOptions(res.image_channels || []);
        setVideoChannelOptions(res.video_channels || []);
        setProcessingChannelOptions(res.processing_channels || []);
        setForm((prev) => ({
          ...prev,
          image_model:
            prev.image_model || res.defaults?.image_model || prev.image_model,
          video_model:
            prev.video_model || res.defaults?.video_model || prev.video_model,
        }));
      })
      .catch(() => {
        /* offline fallbacks in Composer */
      });
  }, [applyAgentLlmCatalog]);

  useEffect(() => {
    if (nav === "projects") void refreshProjects();
    if (nav === "assets") void refreshAssets();
    if (nav === "skills") void refreshAssets();
    if (nav === "canvas") void refreshSkillOptions();
    if (nav === "settings" && currentUserRole === "admin") {
      void refreshProviderConfigs();
    }
  }, [
    currentUserRole,
    nav,
    refreshProjects,
    refreshAssets,
    refreshProviderConfigs,
  ]);

  // Sync job from URL — survives refresh
  useEffect(() => {
    activateProjectTarget(routeJobId);
    if (isNewProject) {
      selectAgentProject("");
      projectAgentLlmSelectionRef.current = null;
      setAgentLlmSelection(defaultAgentLlmSelectionRef.current);
      setJob(null);
      setJobId("");
      setArtifacts([]);
      canvasTasksRef.current = [];
      setCanvasTaskState({
        tasks: [],
        connection: navigator.onLine ? "online" : "offline",
        loaded: false,
        lastSyncedAt: null,
      });
      return;
    }
    if (!routeJobId) return;
    selectAgentProject(routeJobId);
    if (routeJobId === jobId && job) return;
    canvasTasksRef.current = [];
    setCanvasTaskState({
      tasks: [],
      connection: navigator.onLine ? "online" : "offline",
      loaded: false,
      lastSyncedAt: null,
    });
    setJobId(routeJobId);
    void refreshJob(routeJobId);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only re-load when route id changes
  }, [activateProjectTarget, routeJobId, isNewProject, selectAgentProject]);

  useEffect(() => {
    agentSessionLoadSequence.current += 1;
    if (isNewProject || !routeJobId) {
      setAgentSessions([]);
      setActiveAgentSessionId(null);
      setAgentSessionMessages([]);
      setAgentSessionRuns([]);
      setAgentSessionHistoryVersion((value) => value + 1);
      setAgentSessionsLoading(false);
      setSkillBinding(null);
      return;
    }
    void loadAgentSessions(routeJobId);
    void refreshSkillOptions();
  }, [routeJobId, isNewProject, loadAgentSessions]);

  useEffect(() => {
    if (!jobId || !autoRefresh || terminal || nav !== "canvas") return;
    const t = window.setInterval(() => void refreshJob(jobId), 900);
    return () => window.clearInterval(t);
  }, [jobId, autoRefresh, terminal, refreshJob, nav]);

  useEffect(() => {
    if (!jobId || nav !== "canvas") return;
    const delay = canvasTaskPollDelay(canvasTaskState.tasks, {
      online: navigator.onLine,
      visible: document.visibilityState !== "hidden",
    });
    if (delay === null) return;
    const timer = window.setTimeout(
      () => void refreshCanvasActivity(jobId),
      delay,
    );
    return () => window.clearTimeout(timer);
  }, [
    canvasTaskState.connection,
    canvasTaskState.lastSyncedAt,
    canvasTaskState.tasks,
    jobId,
    nav,
    refreshCanvasActivity,
  ]);

  useEffect(() => {
    if (!jobId || nav !== "canvas") return;
    const reconcile = () => {
      if (document.visibilityState === "hidden") return;
      void refreshCanvasActivity(jobId, { refreshGraph: true });
    };
    const markOffline = () =>
      setCanvasTaskState((current) => markCanvasTasksOffline(current));
    window.addEventListener("online", reconcile);
    window.addEventListener("offline", markOffline);
    document.addEventListener("visibilitychange", reconcile);
    return () => {
      window.removeEventListener("online", reconcile);
      window.removeEventListener("offline", markOffline);
      document.removeEventListener("visibilitychange", reconcile);
    };
  }, [jobId, nav, refreshCanvasActivity]);

  function updateField<K extends keyof ComposerForm>(
    key: K,
    value: ComposerForm[K],
  ) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  async function handleDeleteProject(targetJobId: string) {
    setError(null);
    try {
      await deleteVideoJob(targetJobId);
      if (targetJobId === jobId || targetJobId === routeJobId) {
        selectAgentProject("");
        setJob(null);
        setJobId("");
        setArtifacts([]);
        navigate("/projects");
      }
      await refreshProjects();
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error));
      throw error;
    }
  }

  async function handleDeleteAsset(assetId: string) {
    setError(null);
    try {
      await deleteAsset(assetId);
      await refreshAssets();
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error));
      throw error;
    }
  }

  async function handleDeleteAssets(assetIds: string[]) {
    setError(null);
    const results = await Promise.allSettled(
      assetIds.map((assetId) => deleteAsset(assetId)),
    );
    await refreshAssets();
    const failed = results.filter((result) => result.status === "rejected");
    if (failed.length > 0) {
      const message = `${failed.length} 个资产删除失败，请重试`;
      setError(message);
      throw new Error(message);
    }
  }

  async function onUpload(files: FileList) {
    setUploading(true);
    setError(null);
    try {
      const res = await uploadAgentAttachments(files, job?.project_id);
      const imageUris = res.items
        .filter((item) => item.kind === "image")
        .map((item) => item.uri);
      const documents = res.items.filter((item) => item.kind === "document");
      if (imageUris.length || documents.length) {
        setForm((prev) => {
          const cur = lines(prev.images);
          const knownImages = new Set(cur);
          const knownDocuments = new Set(
            prev.attachments.map((attachment) => attachment.uri),
          );
          return {
            ...prev,
            images: [
              ...cur,
              ...imageUris.filter((uri) => !knownImages.has(uri)),
            ].join("\n"),
            attachments: [
              ...prev.attachments,
              ...documents.filter(
                (attachment) => !knownDocuments.has(attachment.uri),
              ),
            ],
          };
        });
        void refreshAssets();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setUploading(false);
    }
  }

  function materializeReactMediaNode(
    targetJobId: string,
    event: AgentStreamEvent,
  ) {
    if (
      event.type !== "tool.result" ||
      event.status === "failed" ||
      !event.output ||
      !event.artifact_ids?.length
    )
      return;
    const kind =
      event.name === "generate_image"
        ? "gen_image"
        : event.name === "generate_video"
          ? "gen_video"
          : event.name === "synthesize_voice"
            ? "tts"
            : null;
    if (!kind) return;
    const output = event.output;
    const media =
      kind === "gen_image"
        ? ((output.image || (output.images as unknown[])?.[0]) as
            | Record<string, unknown>
            | undefined)
        : kind === "gen_video"
          ? ((output.clips as Array<Record<string, unknown>>)?.[0] as
              | Record<string, unknown>
              | undefined)
          : (output.audio as Record<string, unknown> | undefined);
    const nodeId = String(
      output.node_id || `react_${event.name}_${Date.now()}`,
    );
    const artifactId = event.artifact_ids[0];
    const base = createFreeNode(
      kind,
      {
        x: (window.innerWidth / 2 - pan.x) / zoom - FREE_NODE_W / 2,
        y:
          (window.innerHeight / 2 - pan.y - 52) / zoom -
          FREE_NODE_H / 2 +
          freeNodes.length * 24,
      },
      {
        imageModel: form.image_model,
        videoModel: form.video_model,
        imageProvider: imageChannelOptions[0]?.id,
        videoProvider: videoChannelOptions[0]?.id,
        ...preferredVideoParameters(
          videoModelOptions.find((model) => model.id === form.video_model) ||
            videoModelOptions[0],
        ),
      },
    );
    const node: FreeNode = {
      ...base,
      id: nodeId,
      title:
        kind === "gen_image"
          ? "生成图片"
          : kind === "gen_video"
            ? "生成视频"
            : "生成配音",
      prompt: String(media?.prompt || media?.text || ""),
      status: "success",
      message: event.summary,
      artifactIds: event.artifact_ids,
      previewUrl: `${artifactContentUrl(targetJobId, artifactId)}?n=${encodeURIComponent(nodeId)}&t=${Date.now()}`,
      previewKind:
        kind === "gen_image"
          ? "image"
          : kind === "gen_video"
            ? "video"
            : "audio",
      outputUri: media ? String(media.local_uri || "") : null,
      remoteUrl: media?.remote_url ? String(media.remote_url) : null,
      // Real measured duration keeps timeline clip widths correct without
      // waiting on client-side metadata probes.
      durationSec:
        kind === "gen_image"
          ? undefined
          : Number(media?.duration_sec) || undefined,
      referenceUris: lines(form.images),
    };
    // A tool.result can contain the artifact before the authoritative server
    // graph has been updated. Treat the materialized result as a local edit so
    // an in-flight refresh cannot replace it with that older graph.
    rememberCanvasEdit(`agent-result:${nodeId}`);
    const nextGraph = upsertFreeGraphNode(
      currentFreeGraph(),
      node,
    );
    replaceFreeGraph(nextGraph);
    if (canvasPersistence.getSnapshot().projectId === targetJobId) {
      canvasPersistence.setGraph(nextGraph);
    }
    try {
      localStorage.setItem(FREE_KEY(targetJobId), JSON.stringify(nextGraph));
    } catch {
      /* ignore */
    }
  }

  async function releaseStuckAgent() {
    if (!jobId || agentReleaseBusy) return;
    beginAgentRelease();
    try {
      const result = await releaseAgentRun(jobId);
      message.success(result.message);
      completeAgentRelease(result.released);
      setError(null);
      await refreshAgentRunStatus(jobId);
      await refreshJob(jobId);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      finishAgentRelease();
    }
  }

  async function onSend(
    agentMessage: string,
    turnOptions: AgentComposerSendOptions = {
      executionMode: agentExecutionMode,
    },
  ) {
    if (jobId && !projectCanWriteRef.current) {
      message.warning("查看者只能浏览 Agent 记录，无法发送消息或操作节点");
      return;
    }
    const userMessage =
      agentMessage.trim() ||
      "请根据当前项目上下文继续处理；缺少关键信息时只问一个问题。";
    if (!userMessage) return;
    const submittedApproval = turnOptions.approval
      ? agentPendingApproval
      : null;
    const submittedApprovalQuestions = submittedApproval ? agentQuestions : [];
    const submittedApprovalOptions = submittedApproval
      ? agentQuestionOptions
      : [];
    setBusy(true);
    setAgentSessionsLoading(true);
    setAutoRefresh(false);
    setAgentQuestions([]);
    setAgentQuestionOptions([]);
    setAgentPendingApproval(null);
    setAgentReply(null);
    setAgentStreamEvents([]);
    setError(null);
    setSelectedNode(null);
    const streamController = new AbortController();
    agentStreamAbortController.current = streamController;
    try {
      const currentWorkMode = job
        ? String(job.metadata?.work_mode || "pipeline")
        : "";
      if (
        jobId &&
        currentWorkMode &&
        currentWorkMode !== "agent" &&
        currentWorkMode !== "free"
      ) {
        throw new Error(
          "当前项目使用旧版流水线，暂不支持在原画布中启动 Agent；当前画布不会切换。",
        );
      }
      // Agent assists the active canvas; it is not a separate project mode.
      // Reuse every existing free/Agent canvas job so a conversation never
      // switches a manual (`free`) project to a new, empty Agent project.
      let targetJobId = jobId;
      if (!targetJobId && freeNodesRef.current.length > 0) {
        targetJobId = await ensureCanvasJob();
      }
      if (!targetJobId) {
        const hasProjectContext = Boolean(
          form.product_name.trim() ||
          form.images.trim() ||
          form.attachments.length > 0 ||
          form.selling_points.trim(),
        );
        const created = await createVideoJob({
          ...(hasProjectContext
            ? {
                product: {
                  product_id: form.product_id.trim() || `agent_${Date.now()}`,
                  product_name: form.product_name.trim(),
                  selling_points: lines(form.selling_points),
                  pain_points: lines(form.pain_points),
                  target_audience: lines(form.target_audience),
                  assets: {
                    images: lines(form.images),
                    files: form.attachments.map(({ uri, name, mime_type }) => ({
                      uri,
                      name,
                      mime_type,
                    })),
                  },
                  platform: form.platform.trim() || undefined,
                  style: form.template_id || form.style || undefined,
                  image_model: form.image_model || undefined,
                  video_model: form.video_model || undefined,
                  duration_sec: Number(form.duration_sec) || 20,
                },
              }
            : {}),
          platform: form.platform.trim() || undefined,
          image_model: form.image_model || undefined,
          video_model: form.video_model || undefined,
          llm_provider: agentLlmSelection?.provider,
          llm_model: agentLlmSelection?.model,
          duration_sec: Number(form.duration_sec) || undefined,
          variant_count: Number(form.variant_count) || 1,
          tts_enabled: Boolean(form.tts_enabled),
          agent_message: userMessage,
          agent_runtime: "react",
          work_mode: "agent",
        });
        targetJobId = created.job_id;
        const graph = {
          nodes: freeNodesRef.current,
          edges: freeEdgesRef.current,
          styleLock: freeNodesRef.current.find((node) => node.styleLock)
            ?.styleLock,
        };
        const saved = await saveFreeGraph(targetJobId, graph);
        setCanvasRevision(saved.revision);
        canvasPersistence.openProject(targetJobId, {
          graph,
          revision: saved.revision,
        });
        userEditedCanvasRef.current = false;
        activateProjectTarget(targetJobId);
        selectAgentProject(targetJobId);
        try {
          localStorage.setItem(FREE_KEY(targetJobId), JSON.stringify(graph));
        } catch {
          /* ignore */
        }
        setJobId(targetJobId);
        navigate(`/projects/${targetJobId}`, { replace: true });
      }

      const persistence = canvasPersistence.getSnapshot();
      if (
        persistence.projectId === targetJobId &&
        persistence.status !== "saved"
      ) {
        await canvasPersistence.retry();
        const latest = canvasPersistence.getSnapshot();
        if (latest.status === "conflict") {
          message.warning(
            "画布存在版本冲突：请先在顶部横幅选择保留本地或加载服务器，再发送 Agent",
          );
          return;
        }
        if (latest.status === "failed") {
          message.error(
            `画布尚未保存，Agent 未启动：${latest.error || "请稍后重试"}`,
          );
          return;
        }
      }

      selectAgentProject(targetJobId);
      beginAgentStream();
      let streamedSessionId = activeAgentSessionIdRef.current;
      await streamAgentMessage(
        targetJobId,
        userMessage,
        streamedSessionId,
        (event) => {
          agentStreamSequence.current += 1;
          const envelope = {
            sequence: agentStreamSequence.current,
            event,
          };
          setAgentStreamEvents((current) => [...current, envelope]);
          applyAgentStreamEvent(event);
          if (event.type === "session") {
            streamedSessionId = event.session_id || streamedSessionId;
            if (streamedSessionId) setActiveAgentSessionId(streamedSessionId);
          } else if (event.type === "tool.result") {
            const continuation = executionContinuationForEvent(
              event,
              turnOptions.executionMode,
              userMessage,
            );
            if (continuation) setAgentExecutionContinuation(continuation);
            // canvas_add_node/connect/query/run all return the authoritative
            // graph. Apply it immediately so nodes appear while Agent is still
            // talking, rather than only after a page refresh.
            applyServerFreeGraph(targetJobId, event.output, undefined, {
              runtimeUpdate: true,
            });
            if (event.artifact_ids?.length) {
              materializeReactMediaNode(targetJobId, event);
              void refreshAssets();
            }
          } else if (event.type === "question") {
            setAgentQuestions(event.message ? [event.message] : []);
            setAgentQuestionOptions(
              normalizeAgentQuestionOptions(event.message, event.options),
            );
            setAgentPendingApproval(event.approval || null);
          } else if (event.type === "message.done") {
            setAgentReply(event.message || "");
          } else if (event.type === "error") {
            setError(event.message || "Agent 执行失败");
          }
        },
        agentLlmSelection || undefined,
        {
          signal: streamController.signal,
          executionMode: turnOptions.executionMode,
          approval: turnOptions.approval,
          clientRequestId:
            typeof crypto !== "undefined" && crypto.randomUUID
              ? crypto.randomUUID()
              : `agent-${Date.now()}-${Math.random().toString(16).slice(2)}`,
          referenceImages: lines(form.images),
          attachments: form.attachments,
        },
      );
      await refreshJob(targetJobId);
      await loadAgentSessions(targetJobId, streamedSessionId);
      await refreshAgentRunStatus(targetJobId);
      void refreshProjects();
    } catch (e) {
      const stopped = streamController.signal.aborted;
      const errText = e instanceof Error ? e.message : String(e);
      const conflict = /已有 Agent|未结束的 Agent|agent_run_conflict/i.test(
        errText,
      );
      markAgentTransportFailure(stopped, conflict);
      setAgentQuestions(submittedApproval ? submittedApprovalQuestions : []);
      setAgentQuestionOptions(
        submittedApproval ? submittedApprovalOptions : [],
      );
      setAgentPendingApproval(submittedApproval);
      setAgentReply(null);
      setError(stopped ? null : errText);
      if (jobId) void refreshAgentRunStatus(jobId);
    } finally {
      if (agentStreamAbortController.current === streamController) {
        agentStreamAbortController.current = null;
      }
      setBusy(false);
      setAutoRefresh(true);
      setAgentSessionsLoading(false);
      finishAgentStream();
    }
  }

  function continueAgentInExecuteMode() {
    if (busy || !agentExecutionContinuation) return;
    const goal = agentExecutionContinuation.goal;
    setAgentExecutionMode("execute");
    setAgentExecutionContinuation(null);
    void onSend(goal, { executionMode: "execute" });
  }

  function stopAgent() {
    const localStream = agentStreamAbortController.current;
    // Support terminating background/durable runs too: no local stream is
    // attached when the slot is held by a previous tab or a resumed run.
    if (!localStream && !agentSlotActive) return;
    setAgentStatus("正在终止 Agent 执行…");
    localStream?.abort();
    // Aborting the browser stream does not cancel the durable server-side
    // run. Release it as part of Stop so the project slot frees up and the
    // user can immediately send a new request.
    void releaseStuckAgent();
  }

  function openProject(id: string) {
    activateProjectTarget(id);
    selectAgentProject(id);
    projectAgentLlmSelectionRef.current = null;
    setAgentLlmSelection(defaultAgentLlmSelectionRef.current);
    setError(null);
    setAgentQuestions([]);
    setAgentQuestionOptions([]);
    setAgentPendingApproval(null);
    setAgentReply(null);
    setAgentSessions([]);
    setActiveAgentSessionId(null);
    setAgentSessionMessages([]);
    setAgentSessionRuns([]);
    setAgentSessionHistoryVersion((value) => value + 1);
    setSkillBinding(null);
    setAutoRefresh(true);
    setSelectedNode(null);
    navigate(`/projects/${id}`);
    void refreshAgentRunStatus(id);
  }

  function newProject() {
    activateProjectTarget("");
    selectAgentProject("");
    projectAgentLlmSelectionRef.current = null;
    setAgentLlmSelection(defaultAgentLlmSelectionRef.current);
    // Fresh draft key → the canvas switches to an empty project.
    setDraftKey(`draft-${Date.now()}`);
    setJob(null);
    setJobId("");
    setCanvasTitle("未命名项目");
    setArtifacts([]);
    setSelectedNode(null);
    setError(null);
    setAgentQuestions([]);
    setAgentQuestionOptions([]);
    setAgentPendingApproval(null);
    setAgentReply(null);
    setAgentSessions([]);
    setActiveAgentSessionId(null);
    setAgentSessionMessages([]);
    setAgentSessionRuns([]);
    setAgentSessionHistoryVersion((value) => value + 1);
    setSkillBinding(null);
    navigate("/projects/new");
  }

  async function onRegenerateMedia(payload: {
    kind: "image" | "video";
    image_prompt?: string;
    image_prompts?: Record<string, string>;
    video_prompt?: string;
    video_prompts?: Record<string, string>;
  }) {
    if (!jobId) return;
    setBusy(true);
    setError(null);
    try {
      const j = await rerunVideoJob(jobId, {
        note:
          payload.kind === "image"
            ? "regenerate images with prompt"
            : "regenerate video with prompt",
        from_status:
          payload.kind === "image" ? "ASSET_PROCESSING" : "VIDEO_RENDERING",
        image_prompt: payload.image_prompt,
        image_prompts: payload.image_prompts,
        video_prompt: payload.video_prompt,
        video_prompts: payload.video_prompts,
      });
      setJob(j);
      setAutoRefresh(true);
      await refreshJob(j.job_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  function shortModel(id: string | undefined | null): string {
    if (!id) return "";
    // doubao-seedream-5-0-lite-260128 → Seedream 5.0 lite
    const m = id.match(/seedream|seedance/i);
    if (!m) return id.slice(0, 22);
    const parts = id.replace(/^doubao-/, "").split("-");
    return parts.slice(0, 4).join(" ");
  }

  function nodeMessage(nodeId: string): string | null {
    if (nodeId === "input") {
      if (!job) return "在底部对话框填写后发送";
      return `${form.product_name || job.product_id} · ${job.duration_sec}s`;
    }
    if (nodeId === "output") {
      if (!job) return null;
      if (job.status === "READY") return "成片已就绪，点击查看";
      if (job.status === "PLANNED") return "流程已规划，等待能力接入";
      return job.status;
    }
    const taskMsg =
      taskMap.get(nodeId)?.message || taskMap.get(nodeId)?.error || null;
    if (taskMsg) return taskMsg;
    // Idle: show selected models on media nodes
    const meta = (job?.metadata || {}) as Record<string, unknown>;
    if (nodeId === "process_assets") {
      const mid =
        (meta.image_model as string) ||
        form.image_model ||
        imageModelOptions.find((m) => m.is_default)?.id;
      return mid ? `模型 · ${shortModel(mid)}` : "选择图片模型后运行";
    }
    if (nodeId === "compose_video") {
      const mid =
        (meta.video_model as string) ||
        form.video_model ||
        videoModelOptions.find((m) => m.is_default)?.id;
      return mid ? `模型 · ${shortModel(mid)}` : "选择视频模型后运行";
    }
    return null;
  }

  function nodeThumb(nodeId: string): string | null {
    if (!jobId) return null;
    const related = taskArtifacts(nodeId, artifacts);
    const media = related.find((a) => isPreviewableMedia(a as ArtifactOut));
    if (!media) {
      // fallback: for output / compose show any video
      if (nodeId === "output" || nodeId === "compose_video") {
        const v = artifacts.find((a) => isPreviewableMedia(a) === "video");
        if (v) return artifactContentUrl(jobId, v.id);
      }
      if (nodeId === "process_assets" || nodeId === "input") {
        const img = artifacts.find((a) => isPreviewableMedia(a) === "image");
        if (img) return artifactContentUrl(jobId, img.id);
      }
      return null;
    }
    if (isPreviewableMedia(media as ArtifactOut) === "image") {
      return artifactContentUrl(jobId, (media as ArtifactOut).id);
    }
    return null;
  }

  /** Inline preview for 素材生图 / 视频合成 cards */
  function nodeMedia(nodeId: string): NodeMediaPreview | null {
    if (nodeId === "process_assets") {
      if (!jobId) return { kind: "image", urls: [] };
      const related = taskArtifacts(nodeId, artifacts) as ArtifactOut[];
      let imgs = related.filter((a) => isPreviewableMedia(a) === "image");
      if (!imgs.length) {
        imgs = artifacts.filter((a) => isPreviewableMedia(a) === "image");
      }
      return {
        kind: "image",
        urls: imgs.slice(0, 3).map((a) => artifactContentUrl(jobId, a.id)),
      };
    }
    if (nodeId === "compose_video" || nodeId === "output") {
      if (!jobId) return { kind: "video", urls: [] };
      const related = taskArtifacts(nodeId, artifacts) as ArtifactOut[];
      let vids = related.filter((a) => isPreviewableMedia(a) === "video");
      if (!vids.length) {
        vids = artifacts.filter((a) => isPreviewableMedia(a) === "video");
      }
      // Prefer final / compose output by uri or type
      const preferred =
        vids.find((a) =>
          /final|compose|output/i.test(
            `${a.uri} ${a.artifact_type} ${JSON.stringify(a.metadata || {})}`,
          ),
        ) || vids[0];
      return {
        kind: "video",
        urls: preferred ? [artifactContentUrl(jobId, preferred.id)] : [],
      };
    }
    return null;
  }

  const selectedDef = plannedCanvasNodes.find((n) => n.id === selectedNode);
  const selectedTask =
    selectedNode && taskMap.has(selectedNode)
      ? taskMap.get(selectedNode)!
      : null;
  const inspectorArts = useMemo(() => {
    if (!selectedNode || !jobId) return [] as ArtifactOut[];
    if (selectedNode === "output" || selectedNode === "compose_video") {
      return artifacts.filter((a) => isPreviewableMedia(a));
    }
    if (selectedNode === "input" || selectedNode === "process_assets") {
      return artifacts.filter((a) => isPreviewableMedia(a) === "image");
    }
    if (selectedNode === "synthesize_voice") {
      return artifacts.filter((a) => isPreviewableMedia(a) === "audio");
    }
    const related = taskArtifacts(selectedNode, artifacts) as ArtifactOut[];
    if (related.length) return related;
    return [];
  }, [selectedNode, artifacts, jobId]);

  const showCanvas = nav === "canvas" && !isTimelineEditor;
  const showComposer = showCanvas;

  const timelineNode = freeNodes.find((node) => node.kind === "timeline") ?? null;
  const timelineUpstreamSources = timelineNode
    ? freeEdges
        .filter((edge) => edge.to === timelineNode.id)
        .map((edge) => freeNodes.find((item) => item.id === edge.from))
        .filter((item): item is FreeNode => Boolean(item))
    : [];
  const timelineEditorClips = timelineNode
    ? buildTimelineEditorClips(timelineUpstreamSources, timelineNode.operationConfig?.clip_order)
    : [];
  const timelineEditorAudioClips = timelineNode
    ? buildTimelineEditorAudioClips(timelineUpstreamSources)
    : [];

  // Latest server task for the timeline node drives the editor export flow.
  // Tasks are sorted newest-first, so the first match is the most recent run.
  const timelineExportTask = timelineNode
    ? canvasTaskState.tasks.find((task) => task.node_id === timelineNode.id)
    : undefined;
  const timelineExportState: TimelineExportState | null = timelineNode
    ? {
        status: !timelineExportTask
          ? "idle"
          : timelineExportTask.status === "cached"
            ? "success"
            : timelineExportTask.status,
        stage: timelineExportTask?.stage ?? null,
        progress: timelineExportTask?.progress ?? null,
        error:
          timelineExportTask?.status === "failed"
            ? canvasTaskFailureText(timelineExportTask)
            : null,
        outputUrl:
          timelineNode.previewUrl ||
          timelineNode.outputUri ||
          timelineNode.remoteUrl ||
          null,
      }
    : null;

  const renameCanvas = useCallback(
    async (nextTitle: string) => {
      const previousTitle = canvasTitle;
      const title = nextTitle.trim() || "未命名项目";
      setCanvasTitle(title);
      if (!jobId) return;
      try {
        const renamed = await renameVideoJob(jobId, title);
        setJob((current) =>
          current ? { ...current, project_name: renamed.project_name } : current,
        );
        void refreshProjects();
      } catch (renameError) {
        setCanvasTitle(previousTitle);
        setError(
          renameError instanceof Error
            ? `项目重命名失败：${renameError.message}`
            : "项目重命名失败",
        );
      }
    },
    [canvasTitle, jobId, refreshProjects],
  );

  function setAgentPanelVisibility(open: boolean) {
    if (open) setAgentComposerLoaded(true);
    setAgentPanelOpen(open);
    try {
      localStorage.setItem(AGENT_PANEL_OPEN_STORAGE_KEY, open ? "1" : "0");
    } catch {
      /* ignore unavailable storage */
    }
  }

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await logout();
    } finally {
      navigate("/login", { replace: true });
      setLoggingOut(false);
    }
  }

  return (
    <div className="app-shell relative h-svh w-full overflow-hidden">
      {/* Ambient frosted backdrop */}
      <div
        className="app-ambient pointer-events-none absolute inset-0"
        aria-hidden
      />
      <div
        className="canvas-dot-grid pointer-events-none absolute inset-0 opacity-40"
        aria-hidden
      />

      {!showCanvas && !isTimelineEditor && (
        <AppSidebar
          active={nav}
          loggingOut={loggingOut}
          onLogout={() => void handleLogout()}
          showSettings={currentUserRole === "admin"}
          onSelect={(key) => {
            if (key === "projects") {
              navigate("/projects");
            } else if (key === "assets") {
              navigate("/assets");
            } else if (key === "skills") {
              navigate("/skills");
            } else if (key === "settings") {
              navigate("/settings/providers");
            }
          }}
        />
      )}

      {/* Projects / Assets — frosted content shell */}
      {nav === "projects" && (
        <div className="absolute bottom-0 left-16 right-0 top-0 z-20 p-3">
          <div className="glass h-full overflow-hidden rounded-lg">
            <ProjectsPanel
              projects={projects}
              total={projectsTotal}
              loading={projectsLoading}
              activeJobId={jobId || undefined}
              onRefresh={() => void refreshProjects()}
              onOpen={(id) => void openProject(id)}
              onNew={newProject}
              onDelete={handleDeleteProject}
            />
          </div>
        </div>
      )}
      {nav === "assets" && (
        <div className="absolute bottom-0 left-16 right-0 top-0 z-20 p-3">
          <div className="glass h-full overflow-hidden rounded-lg">
            <LazyChunkBoundary label="资产面板">
              <Suspense fallback={<PanelLoadingFallback />}>
                <AssetsPanel
                  assets={assets}
                  total={assetsTotal}
                  videoCount={assetsVideoCount}
                  imageCount={assetsImageCount}
                  loading={assetsLoading}
                  onRefresh={() => void refreshAssets()}
                  onOpenProject={(id) => void openProject(id)}
                  onDelete={handleDeleteAsset}
                  onDeleteMany={handleDeleteAssets}
                />
              </Suspense>
            </LazyChunkBoundary>
          </div>
        </div>
      )}
      {nav === "skills" && (
        <div className="absolute bottom-0 left-16 right-0 top-0 z-20 p-3">
          <div className="glass h-full overflow-hidden rounded-lg">
            <LazyChunkBoundary label="Skill 面板">
              <Suspense fallback={<PanelLoadingFallback />}>
                <SkillsPanel
                  assets={assets}
                  onAssetsChanged={() => void refreshAssets()}
                />
              </Suspense>
            </LazyChunkBoundary>
          </div>
        </div>
      )}
      {nav === "settings" && (
        <div className="absolute bottom-0 left-16 right-0 top-0 z-20 p-3">
          <div className="glass h-full overflow-hidden rounded-lg">
            <LazyChunkBoundary label="Provider 设置">
              <Suspense fallback={<PanelLoadingFallback />}>
                <ProviderSettingsPanel
                  items={providerConfigs}
                  loading={providerConfigsLoading}
                  onReload={refreshProviderConfigs}
                />
              </Suspense>
            </LazyChunkBoundary>
          </div>
        </div>
      )}

      {isTimelineEditor && (
        <TimelineEditorPage
          projectTitle={canvasTitle}
          node={timelineNode}
          clips={timelineEditorClips}
          audioClips={timelineEditorAudioClips}
          exportState={timelineExportState}
          uploadingFiles={timelineUploading}
          onUploadFiles={(files) => void handleTimelineUploadFiles(files)}
          onRemoveClip={removeTimelineClip}
          onBack={() => navigate(`/projects/${jobId || routeJobId}`)}
          onApply={(operationConfig) => {
            if (timelineNode) updateFreeNode(timelineNode.id, { operationConfig });
          }}
          onApplyAndRun={(operationConfig) => {
            if (!timelineNode) return;
            updateFreeNode(timelineNode.id, { operationConfig });
            void enqueueCanvasRun([timelineNode.id], true, "selected");
          }}
        />
      )}

      {showCanvas && (
        <div className="pointer-events-none absolute inset-x-0 top-0 z-[100] flex items-center px-3 py-3 sm:px-5">
          <div className="pointer-events-auto flex max-w-full items-center gap-2">
            <button
              type="button"
              aria-label="返回项目列表"
              title="返回项目列表"
              onClick={() => navigate("/projects")}
              className="inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 focus-visible:ring-offset-2 focus-visible:ring-offset-background"
            >
              <ArrowLeft className="size-4" strokeWidth={1.8} />
            </button>
            <InlineTitle
              value={canvasTitle}
              onRename={(title) => void renameCanvas(title)}
              renameLabel="编辑项目名称"
              inputClassName="h-8 rounded-none border-0 bg-transparent px-2 text-sm font-semibold leading-8 shadow-none outline-none ring-0 [appearance:none] [border:none] selection:bg-primary/20 selection:text-foreground focus-visible:border-0 focus-visible:outline-none focus-visible:ring-0"
              className="max-w-[min(42vw,20rem)] px-2 text-sm font-semibold leading-8 text-foreground"
            />
          </div>
        </div>
      )}

      {/* Agent plan canvas viewport */}
      <div
        ref={viewportRef}
        data-canvas-viewport
        className={cn(
          "absolute inset-0 touch-none select-none cursor-grab active:cursor-grabbing",
          !showCanvas && "pointer-events-none invisible",
        )}
        onDragEnter={(event) => {
          if (!projectCanWriteRef.current) return;
          if (!Array.from(event.dataTransfer.types).includes("Files")) return;
          event.preventDefault();
          canvasFileDragDepth.current += 1;
          setCanvasFileDragActive(true);
        }}
        onDragOver={(event) => {
          if (!projectCanWriteRef.current) return;
          if (!Array.from(event.dataTransfer.types).includes("Files")) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = "copy";
        }}
        onDragLeave={(event) => {
          if (!Array.from(event.dataTransfer.types).includes("Files")) return;
          canvasFileDragDepth.current = Math.max(
            0,
            canvasFileDragDepth.current - 1,
          );
          if (canvasFileDragDepth.current === 0) setCanvasFileDragActive(false);
        }}
        onDrop={(event) => {
          if (!projectCanWriteRef.current) {
            event.preventDefault();
            return;
          }
          void importDroppedMedia(event);
        }}
        onContextMenu={(event) => {
          if (!projectCanWriteRef.current) return;
          const target = event.target as HTMLElement;
          if (
            target.closest(
              "[data-pipeline-node], [data-free-node], [data-free-inspector], [data-node-inspector], a, input, textarea, video, audio, button, select",
            )
          ) {
            return;
          }
          event.preventDefault();
          const point = toCanvasPoint(event.clientX, event.clientY);
          setSpawnMenu(null);
          setNodePaletteMenu(null);
          setCanvasContextMenuHover(null);
          setCanvasContextMenu({
            x: Math.max(16, point.x - FREE_NODE_W / 2),
            y: Math.max(16, point.y - FREE_NODE_H / 2),
            sx: Math.max(8, Math.min(event.clientX, window.innerWidth - 232)),
            sy: Math.max(8, Math.min(event.clientY, window.innerHeight - 360)),
          });
        }}
        onPointerDown={(e) => {
          if (nodeDrag.current) return;
          if (
            (e.target as HTMLElement).closest(
              "[data-pipeline-node], [data-free-node], [data-free-inspector], [data-node-inspector], a, input, textarea, video, audio, button, select",
            )
          )
            return;
          // Blank canvas: deselect node (LoveArt / TapNow style)
          if (selectedNode) setSelectedNode(null);
          if (selectedFreeNode) setSelectedFreeNode(null);
          if (selectedEdge) setSelectedEdge(null);
          if (spawnMenu) setSpawnMenu(null);
          if (canvasContextMenu) setCanvasContextMenu(null);
          setMarqueeIds([]);
          // Shift + drag = marquee multi-select (no canvas text selection)
          if (e.shiftKey) {
            e.preventDefault();
            const p = toCanvasPoint(e.clientX, e.clientY);
            marqueeDrag.current = { x: p.x, y: p.y };
            setMarquee({ x0: p.x, y0: p.y, x1: p.x, y1: p.y });
            (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
            return;
          }
          panDrag.current = {
            x: e.clientX,
            y: e.clientY,
            px: pan.x,
            py: pan.y,
          };
          (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
        }}
        onPointerMove={onCanvasPointerMove}
        onPointerUp={onCanvasPointerUp}
        onPointerCancel={onCanvasPointerUp}
        onWheel={onCanvasWheel}
      >
        <div
          className="canvas-dot-grid absolute inset-0 opacity-80"
          aria-hidden
        />
        {canvasFileDragActive && (
          <div className="pointer-events-none absolute inset-3 top-14 z-[90] flex items-center justify-center rounded-xl border border-dashed border-primary/55 bg-background/80 backdrop-blur-sm">
            <div className="flex items-center gap-3 rounded-xl border border-border bg-popover text-popover-foreground px-5 py-4 shadow-[0_18px_50px_oklch(0_0_0/0.5)]">
              <span className="flex size-10 items-center justify-center rounded-lg bg-primary/12 text-primary">
                <ImageIcon className="size-5" />
              </span>
              <span>
                <strong className="block text-sm font-semibold text-foreground">
                  松开即可创建素材节点
                </strong>
                <span className="mt-0.5 block text-[11px] text-muted-foreground">
                  支持图片与视频，节点会落在当前指针位置
                </span>
              </span>
            </div>
          </div>
        )}
        {canvasMediaUploading && (
          <div
            role="status"
            className="pointer-events-none absolute left-1/2 top-16 z-[91] flex -translate-x-1/2 items-center gap-2 rounded-lg border border-border bg-popover text-popover-foreground px-3 py-2 text-[11px] text-foreground shadow-xl backdrop-blur-xl"
          >
            <Loader2 className="size-3.5 animate-spin text-primary" />
            正在导入画布素材…
          </div>
        )}
        {canvasPersistenceState.status === "conflict" && (
          <CanvasConflictBanner
            onKeepLocal={keepLocalCanvas}
            onLoadServer={loadServerCanvas}
          />
        )}
        {!projectCanWrite && jobId && (
          <div
            role="status"
            aria-label="当前项目为查看者只读模式"
            className="pointer-events-none absolute left-1/2 top-14 z-[110] flex max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-2 rounded-lg border border-primary/20 bg-[color:var(--panel)]/95 px-3 py-2 text-[11px] shadow-[0_12px_32px_oklch(0_0_0/0.38)] backdrop-blur-xl sm:top-3"
          >
            <span className="flex size-6 shrink-0 items-center justify-center rounded-md bg-primary/12 text-primary">
              <Eye className="size-3.5" strokeWidth={1.9} aria-hidden />
            </span>
            <span className="flex min-w-0 items-baseline gap-1.5 whitespace-nowrap">
              <strong className="font-semibold text-foreground">
                {projectAccessRole === "viewer" ? "查看者模式" : "只读模式"}
              </strong>
              <span className="text-muted-foreground sm:hidden">项目只读</span>
              <span className="hidden truncate text-muted-foreground sm:inline">
                当前项目只读，可浏览画布与素材，无法编辑或运行节点
              </span>
            </span>
          </div>
        )}
        {showCanvas && agentCanvasView === "legacy_pipeline" && (
          <div
            role="status"
            className="pointer-events-none absolute left-1/2 top-16 z-20 -translate-x-1/2 rounded-lg border border-warning/20 bg-card text-card-foreground px-3 py-2 text-[10px] text-warning shadow-lg backdrop-blur-xl"
          >
            旧版流水线兼容视图 · 计划节点仅供查看，不属于当前 ReAct 画布工具
          </div>
        )}
        <div
          className={cn(
            !projectCanWrite && "pointer-events-none opacity-55",
          )}
          aria-disabled={!projectCanWrite}
        >
          <CanvasP0Controls
            canUndo={historyTick >= 0 && undoStackRef.current.length > 0}
            canRedo={historyTick >= 0 && redoStackRef.current.length > 0}
            selectedNode={freeNodes.find(
              (node) => node.id === selectedFreeNode,
            )}
            selectedCount={selectedFreeNodeIds().length}
            tasks={canvasTaskState.tasks}
            taskTitles={Object.fromEntries(
              freeNodes.map((node) => [node.id, node.title]),
            )}
            activityConnection={canvasTaskState.connection}
            activityLoaded={canvasTaskState.loaded}
            paused={queuePaused}
            versions={canvasVersions}
            saveStatus={canvasPersistenceState.status}
            onUndo={undoCanvasEdit}
            onRedo={redoCanvasEdit}
            onRunAll={() => void prepareCanvasRun("all")}
            onRunDownstream={() => void prepareCanvasRun("downstream")}
            onRunSelected={() => void prepareCanvasRun("selected")}
            onTogglePause={toggleCanvasQueuePause}
            onCancelTask={(taskId) => void cancelCanvasRun(taskId)}
            onRetryTask={(taskId) => void retryCanvasRun(taskId)}
            onToggleLock={toggleSelectedNodeLock}
            onRestoreRun={(record) => void restoreNodeRun(record)}
            onRerunFromHistory={(record) => void rerunNodeFromHistory(record)}
            onRestoreVersion={(version) => void restoreCanvasVersion(version)}
            onRefreshVersions={() => void refreshCanvasVersions()}
            onRetrySave={retryCanvasSave}
            onKeepLocal={keepLocalCanvas}
            onLoadServer={loadServerCanvas}
          />
        </div>
        <div
          ref={canvasLayerRef}
          className="absolute origin-top-left will-change-transform"
          style={{
            width: size.width,
            height: size.height,
            transform: `translate(${pan.x}px, ${pan.y + 52}px) scale(${zoom})`,
          }}
        >
          {(() => {
            // Agent-planned nodes → the SAME FreeNodeCard component as free
            // nodes; edges are read-only plan dependencies.
            const agentNodes: FreeNode[] = visibleCanvasNodes.map((n) => {
              const pos = positionForNode(n.id);
              const st = statusMap[n.id] || "idle";
              const media = nodeMedia(n.id);
              const thumb = nodeThumb(n.id);
              return {
                id: n.id,
                kind: "task",
                taskName: n.id,
                title: nodeTitles[n.id] || n.title,
                subtitle: n.subtitle,
                x: pos.x,
                y: pos.y,
                prompt: "",
                content: undefined,
                status:
                  st === "running" || st === "active"
                    ? "running"
                    : st === "success" || st === "ready"
                      ? "success"
                      : st === "failed"
                        ? "failed"
                        : "idle",
                message: nodeMessage(n.id) || undefined,
                previewUrl: thumb || media?.urls?.[0] || null,
                previewKind:
                  media?.kind === "video"
                    ? "video"
                    : thumb || media?.urls?.length
                      ? "image"
                      : null,
              } satisfies FreeNode;
            });
            const agentEdges: { from: string; to: string }[] = [];
            {
              const plan = job?.metadata?.workflow_plan as
                | {
                    nodes?: Array<{
                      task_name?: unknown;
                      depends_on?: unknown;
                    }>;
                  }
                | undefined;
              const visible = new Set(visibleCanvasNodes.map((n) => n.id));
              for (const node of plan?.nodes || []) {
                const to = String(node.task_name || "");
                if (!visible.has(to)) continue;
                for (const dep of (node.depends_on || []) as unknown[]) {
                  const from = String(dep);
                  if (visible.has(from)) agentEdges.push({ from, to });
                }
              }
            }
            return (
              <AgentCanvasNodes
                nodes={agentNodes}
                edges={agentEdges}
                selectedNode={selectedNode}
                marqueeIds={marqueeIds}
                nodeHeights={nodeHeights}
                onSelectNode={(id) => {
                  if (suppressNodeClick.current) {
                    suppressNodeClick.current = false;
                    return;
                  }
                  setMarqueeIds([]);
                  setSelectedFreeNode(null);
                  setSelectedNode((cur) => (cur === id ? null : id));
                }}
                onDragStart={onNodeDragStart}
                onDeleteNode={(id, title) =>
                  setDeleteTarget({
                    title,
                    onConfirm: () => hideNode(id),
                  })
                }
                onRenameNode={(id, title) =>
                  setNodeTitles((prev) =>
                    prev[id] === title ? prev : { ...prev, [id]: title },
                  )
                }
                onMeasureNode={(id, h) =>
                  setNodeHeights((prev) =>
                    prev[id] === h ? prev : { ...prev, [id]: h },
                  )
                }
                onPreview={(n) =>
                  n.previewUrl
                    ? setMediaPreview({
                        url: n.previewUrl,
                        kind: n.previewKind === "video" ? "video" : "image",
                        title: n.title,
                      })
                    : undefined
                }
              />
            );
          })()}
          {/* Marquee selection rectangle (canvas world coords) */}
          {marquee && (
            <div
              className="pointer-events-none absolute rounded-md border border-primary/70 bg-primary/10"
              style={{
                left: marquee.x0,
                top: marquee.y0,
                width: marquee.x1 - marquee.x0,
                height: marquee.y1 - marquee.y0,
              }}
            />
          )}
          {/* Node popover — anchored under selected card (canvas space) */}
          {selectedDef &&
            (() => {
              const pos = positionForNode(selectedDef.id);
              const sz = nodeSize(selectedDef.id);
              const panelW = Math.max(INSPECTOR_W, sz.w);
              // Center under node; keep a bit of room from canvas left
              let px = pos.x + sz.w / 2 - panelW / 2;
              px = Math.max(8, px);
              const py = pos.y + sz.h + INSPECTOR_GAP;
              return (
                <NodeInspector
                  title={selectedDef.title}
                  status={statusMap[selectedDef.id] || (job ? "ready" : "idle")}
                  task={selectedTask}
                  jobId={jobId || undefined}
                  artifacts={inspectorArts}
                  allArtifacts={artifacts}
                  nodeId={selectedDef.id}
                  imageModel={form.image_model}
                  videoModel={form.video_model}
                  imageModels={imageModelOptions}
                  videoModels={videoModelOptions}
                  onImageModelChange={(id) => updateField("image_model", id)}
                  onVideoModelChange={(id) => updateField("video_model", id)}
                  onRegenerate={(p) => void onRegenerateMedia(p)}
                  regenerating={busy}
                  onPreviewReference={(url, title) =>
                    setMediaPreview({
                      url,
                      kind: "image",
                      title,
                    })
                  }
                  onDeleteNode={() =>
                    setDeleteTarget({
                      title: selectedDef.title,
                      onConfirm: () => hideNode(selectedDef.id),
                    })
                  }
                  onClose={() => setSelectedNode(null)}
                  x={px}
                  y={py}
                  width={Math.max(panelW, INSPECTOR_W)}
                />
              );
            })()}
          {/* Free-node wiring — edges rendered under the cards, click to select, click again to delete */}
          <svg className="pointer-events-none absolute inset-0 size-full overflow-visible">
            <style>{`
              @keyframes free-pipeline-flow {
                to { stroke-dashoffset: -32; }
              }
              .free-pipeline-flow {
                animation: free-pipeline-flow 1.8s linear infinite;
              }
              @media (prefers-reduced-motion: reduce) {
                .free-pipeline-flow { animation: none; }
              }
            `}</style>
            {freeEdges.map((edge) => {
              const a = freeNodes.find((n) => n.id === edge.from);
              const b = freeNodes.find((n) => n.id === edge.to);
              if (!a || !b) return null;
              const from = freeNodePortPosition(a, nodeHeights[a.id], "out");
              const to = freeNodePortPosition(b, nodeHeights[b.id], "in");
              const x1 = from.x;
              const y1 = from.y;
              const x2 = to.x;
              const y2 = to.y;
              const mx = (x1 + x2) / 2;
              const d = `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`;
              const selected = selectedEdge === edge.id;
              const relatedToSelectedNode = Boolean(
                selectedFreeNode &&
                (edge.from === selectedFreeNode ||
                  edge.to === selectedFreeNode),
              );
              const dimmedByNodeSelection = Boolean(
                selectedFreeNode && !relatedToSelectedNode,
              );
              const midX = (x1 + x2) / 2;
              const midY = (y1 + y2) / 2;
              return (
                <g
                  key={edge.id}
                  data-free-edge={`${edge.from}:${edge.to}`}
                  className="group cursor-pointer"
                >
                  <path
                    d={d}
                    fill="none"
                    stroke="transparent"
                    strokeWidth={14}
                    className="pointer-events-auto"
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedFreeNode(null);
                      setSelectedNode(null);
                      setMarqueeIds([]);
                      // First click selects; use the delete chip or Delete key to remove.
                      setSelectedEdge(selected ? null : edge.id);
                    }}
                  />
                  {relatedToSelectedNode && !selected && (
                    <path
                      d={d}
                      fill="none"
                      stroke="oklch(0.86 0.04 95 / 0.12)"
                      strokeWidth={7}
                      strokeLinecap="round"
                      className="pointer-events-none"
                    />
                  )}
                  <path
                    d={d}
                    fill="none"
                    stroke={
                      selected
                        ? "oklch(0.62 0.18 25 / 0.9)"
                        : relatedToSelectedNode
                          ? "oklch(0.86 0.04 95 / 0.95)"
                          : "oklch(0.86 0.04 95 / 0.5)"
                    }
                    strokeWidth={
                      selected ? 2.5 : relatedToSelectedNode ? 2 : 1.5
                    }
                    strokeLinecap="round"
                    className={cn(
                      "pointer-events-none transition-[opacity,stroke,stroke-width] duration-200 ease-out",
                      selected || relatedToSelectedNode
                        ? "opacity-100"
                        : dimmedByNodeSelection
                          ? "opacity-25 group-hover:opacity-100"
                          : "opacity-75 group-hover:opacity-100",
                    )}
                  />
                  {relatedToSelectedNode && !selected && (
                    <path
                      d={d}
                      fill="none"
                      stroke="oklch(0.92 0.045 95 / 0.92)"
                      strokeWidth={1.75}
                      strokeDasharray="2 14"
                      strokeLinecap="round"
                      className="free-pipeline-flow pointer-events-none"
                    />
                  )}
                  {selected && (
                    <g
                      className="pointer-events-auto"
                      transform={`translate(${midX}, ${midY})`}
                      onClick={(e) => {
                        e.stopPropagation();
                        deleteFreeEdge(edge.id);
                      }}
                      onPointerDown={(e) => e.stopPropagation()}
                      role="button"
                      tabIndex={0}
                      aria-label="删除连线"
                    >
                      <title>删除连线（或按 Delete）</title>
                      <circle
                        r={11}
                        fill="oklch(0.18 0.02 25 / 0.95)"
                        stroke="oklch(0.7 0.16 25 / 0.9)"
                        strokeWidth={1.25}
                        className="cursor-pointer"
                      />
                      <path
                        d="M -3.5 -3.5 L 3.5 3.5 M 3.5 -3.5 L -3.5 3.5"
                        stroke="oklch(0.82 0.12 25)"
                        strokeWidth={1.6}
                        strokeLinecap="round"
                        className="pointer-events-none"
                      />
                    </g>
                  )}
                </g>
              );
            })}
            {wire &&
              (() => {
                const a = freeNodes.find((n) => n.id === wire.from);
                if (!a) return null;
                const from = freeNodePortPosition(a, nodeHeights[a.id], "out");
                const x1 = from.x;
                const y1 = from.y;
                const mx = (x1 + wire.x) / 2;
                const stroke =
                  wire.hoverTarget == null
                    ? "oklch(0.86 0.04 95 / 0.85)"
                    : wire.hoverValid
                      ? "oklch(0.72 0.14 155 / 0.95)"
                      : "oklch(0.65 0.18 25 / 0.95)";
                return (
                  <path
                    d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${wire.y}, ${wire.x} ${wire.y}`}
                    fill="none"
                    stroke={stroke}
                    strokeWidth={2}
                    strokeDasharray="5 4"
                    className="pointer-events-none"
                  />
                );
              })()}
          </svg>

          {/* Free nodes added from the bottom palette */}
          {freeNodes.map((node) => (
            <FreeNodeCard
              key={node.id}
              node={node}
              readOnly={!projectCanWrite}
              selected={
                selectedFreeNode === node.id || marqueeIds.includes(node.id)
              }
              marqueeSelected={
                marqueeIds.includes(node.id) && selectedFreeNode !== node.id
              }
              onSelect={() => {
                // Drag-and-release emits a synthetic click — consume the
                // suppress flag so moving a node never opens the inspector.
                if (suppressFreeNodeClick.current) {
                  suppressFreeNodeClick.current = false;
                  return;
                }
                setSelectedNode(null);
                setSelectedEdge(null);
                // Single-click enters the unified selection set so
                // "运行已选" / Delete / batch bar all see this node.
                setMarqueeIds([node.id]);
                setSelectedFreeNode(node.id);
              }}
              onDragStart={(e) => {
                if (projectCanWrite) onFreeNodeDragStart(e, node.id);
              }}
              onDelete={() => {
                if (!projectCanWrite) return;
                setDeleteTarget({
                  title: node.title,
                  onConfirm: () => deleteFreeNode(node.id),
                });
              }}
              onWireStart={
                projectCanWrite ? (e) => onWireStart(e, node.id) : undefined
              }
              wireHighlight={
                wire?.hoverTarget === node.id
                  ? wire.hoverValid
                    ? "valid"
                    : "invalid"
                  : null
              }
              onMeasure={(h) =>
                setNodeHeights((prev) =>
                  prev[node.id] === h ? prev : { ...prev, [node.id]: h },
                )
              }
              onResize={
                projectCanWrite && node.kind === "text"
                  ? (size) => updateFreeNode(node.id, size)
                  : undefined
              }
              timelineClipCount={
                node.kind === "timeline"
                  ? freeEdges.filter((edge) => edge.to === node.id).length
                  : undefined
              }
              onOpenTimelineEditor={
                projectCanWrite && node.kind === "timeline" && jobId
                  ? () => navigate(`/projects/${jobId}/edit`)
                  : undefined
              }
              onPreview={
                node.previewUrl
                  ? () =>
                      setMediaPreview({
                        url: node.previewUrl!,
                        kind: node.previewKind === "video" ? "video" : "image",
                        title: node.title,
                      })
                  : undefined
              }
              onRename={(title) => {
                if (projectCanWrite) updateFreeNode(node.id, { title });
              }}
              onContentChange={
                projectCanWrite && node.kind === "text"
                  ? (content) =>
                      updateFreeNode(node.id, { content, prompt: content })
                  : undefined
              }
              onUploadAudio={
                projectCanWrite && node.kind === "tts"
                  ? (file) => void uploadTtsAudio(node.id, file)
                  : undefined
              }
            />
          ))}
          {projectCanWrite && selectedFreeNode &&
            (() => {
              const node = freeNodes.find(
                (item) => item.id === selectedFreeNode,
              );
              return node ? (
                <NodeContextToolbar
                  node={node}
                  disabled={node.locked}
                  busyAction={
                    extractingKeyframeNodeId === node.id
                      ? "extract_keyframes"
                      : null
                  }
                  onAction={(action) => onNodeContextAction(node.id, action)}
                />
              ) : null;
            })()}
          {freeNodes.map((node) => (
            <NodeGenerationOverlay
              key={`generation-state-${node.id}`}
              node={node}
              height={nodeHeights[node.id]}
              onOpenConfig={() => {
                if (suppressFreeNodeClick.current) {
                  suppressFreeNodeClick.current = false;
                  return;
                }
                setSelectedNode(null);
                setSelectedEdge(null);
                setMarqueeIds([node.id]);
                setSelectedFreeNode(node.id);
              }}
              onDelete={() => {
                if (!projectCanWrite) return;
                setDeleteTarget({
                  title: node.title,
                  onConfirm: () => deleteFreeNode(node.id),
                });
              }}
              onDragStart={(event) => {
                if (projectCanWrite) onFreeNodeDragStart(event, node.id);
              }}
            />
          ))}
          {freeNodes.map((node) => (
            <VariantStackOverlay
              key={`variants-${node.id}`}
              node={node}
              height={nodeHeights[node.id]}
              open={expandedVariantNode === node.id}
              onOpenChange={(open) =>
                setExpandedVariantNode(open ? node.id : null)
              }
              onSelectVariant={(selectedVariantId) => {
                if (!projectCanWrite) return;
                updateFreeNode(
                  node.id,
                  { selectedVariantId },
                  { runtime: true },
                );
              }}
            />
          ))}
          {freeNodes
            .filter((node) => node.locked || node.cacheHit)
            .map((node) => (
              <div
                key={`p0-state-${node.id}`}
                aria-label={node.locked ? "节点已锁定" : "已复用缓存结果"}
                className="pointer-events-none absolute z-20 flex items-center gap-1 rounded-full border border-border bg-popover text-popover-foreground px-1.5 py-0.5 text-[8px] font-medium text-primary shadow-lg backdrop-blur"
                style={{
                  left: node.x + freeNodeWidth(node) - 46,
                  top: node.y - 8,
                }}
              >
                {node.locked && <Lock className="size-2.5" />}
                {node.locked ? "已锁" : "缓存"}
              </div>
            ))}
          {/* Free-node config inspector — anchored under the selected card.
              Timeline nodes edit inline on the card; no floating panel. */}
          {projectCanWrite && selectedFreeNode &&
            (() => {
              const node = freeNodes.find((n) => n.id === selectedFreeNode);
              if (!node) return null;
              if (isMediaAssetNode(node.kind)) return null;
              if (node.kind === "timeline") return null;
              const preferredPanelW =
                node.kind === "text" || isDocumentNodeKind(node.kind)
                  ? 420
                  : 520;
              const attachedReferences = new Set(node.referenceUris || []);
              const projectReferences: FreeNodeReference[] =
                node.kind === "gen_image" || node.kind === "gen_video"
                  ? lines(form.images)
                      .filter((uri) => !attachedReferences.has(uri))
                      .map((uri, index) => ({
                        id: `project:${index}:${uri}`,
                        label: `项目参考图 ${index + 1}`,
                        source: uri,
                        url: mediaUriUrl(uri),
                        removable: true,
                      }))
                  : [];
              const wiredReferences: FreeNodeReference[] =
                node.kind === "gen_image" || node.kind === "gen_video"
                  ? freeEdges
                      .filter((edge) => edge.to === node.id)
                      .map((edge) =>
                        freeNodes.find((item) => item.id === edge.from),
                      )
                      .filter((parent): parent is FreeNode =>
                        Boolean(
                          parent &&
                          [
                            "gen_image",
                            "image_asset",
                            "remove_background",
                            "outpaint",
                            "upscale",
                            "inpaint",
                          ].includes(parent.kind),
                        ),
                      )
                      .map((parent) => ({
                        id: `upstream:${parent.id}`,
                        label: parent.title,
                        url:
                          parent.previewUrl ||
                          parent.remoteUrl ||
                          (parent.outputUri
                            ? mediaUriUrl(parent.outputUri)
                            : null),
                        removable: true,
                        pending:
                          !parent.previewUrl &&
                          !parent.remoteUrl &&
                          !parent.outputUri,
                      }))
                  : [];
              const upstreamReferences = [
                ...projectReferences,
                ...wiredReferences,
              ];
              const nodeCenterX = node.x + freeNodeWidth(node) / 2;
              const viewportWidth =
                viewportRef.current?.clientWidth ?? window.innerWidth;
              const margin = 12 / zoom;
              const visibleLeft = -pan.x / zoom + margin;
              const visibleRight = (viewportWidth - pan.x) / zoom - margin;
              const panelW = preferredPanelW;
              const desiredPx = nodeCenterX - panelW / 2;
              const maxPx = visibleRight - panelW;
              const px =
                maxPx >= visibleLeft
                  ? Math.min(maxPx, Math.max(visibleLeft, desiredPx))
                  : visibleLeft;
              const anchorX = Math.min(
                panelW - 16,
                Math.max(16, nodeCenterX - px),
              );
              const py = node.y + (nodeHeights[node.id] ?? FREE_NODE_H) + 12;
              return (
                <>
                  {node.kind === "text" && jobId && (
                    <TextNodeAiAssistant
                      node={node}
                      jobId={jobId}
                      projectId={job?.project_id}
                      llmChannels={agentLlmChannels}
                      llmSelection={agentLlmSelection}
                      x={px}
                      y={py}
                      width={panelW}
                      anchorX={anchorX}
                      onChange={(patch) => updateFreeNode(node.id, patch)}
                      onClose={() => setSelectedFreeNode(null)}
                    />
                  )}
                  {node.kind !== "text" && (
                    <FreeNodeInspector
                      node={node}
                      imageModels={imageModelOptions}
                      videoModels={videoModelOptions}
                      imageChannels={imageChannelOptions}
                      videoChannels={videoChannelOptions}
                      processingChannels={processingChannelOptions}
                      ugcTemplates={ugcTemplates}
                      ugcSlots={{
                        productName: form.product_name || undefined,
                        painPoint:
                          form.pain_points
                            ?.split(/[,，\n]/)
                            .map((s) => s.trim())
                            .find(Boolean) || undefined,
                        mainBenefit:
                          form.selling_points
                            ?.split(/[,，\n]/)
                            .map((s) => s.trim())
                            .find(Boolean) || undefined,
                      }}
                      x={px}
                      y={py}
                      width={panelW}
                      anchorX={anchorX}
                      upstreamReferences={upstreamReferences}
                      upstreamText={wiredUpstreamText(
                        freeNodes,
                        freeEdges,
                        node.id,
                      )}
                      onChange={(patch) => updateFreeNode(node.id, patch)}
                      onAddReferences={async (files) => {
                        const result = await uploadProductImages(files);
                        return result.uris;
                      }}
                      onPreview={(reference: ReferenceStackItem) =>
                        setMediaPreview({
                          url: reference.url,
                          kind: "image",
                          title: reference.label,
                        })
                      }
                      onRemoveReference={(reference) => {
                        if (reference.id.startsWith("upstream:")) {
                          const parentId = reference.id.slice("upstream:".length);
                          rememberCanvasEdit(
                            `remove-reference:${parentId}:${node.id}`,
                          );
                          setFreeEdgesSync((edges) =>
                            edges.filter(
                              (edge) =>
                                !(edge.from === parentId && edge.to === node.id),
                            ),
                          );
                          return;
                        }
                        if (reference.source) {
                          updateField(
                            "images",
                            lines(form.images)
                              .filter((uri) => uri !== reference.source)
                              .join("\n"),
                          );
                        }
                      }}
                      onRun={(id, patch) => {
                        if (patch) updateFreeNode(id, patch);
                        void enqueueCanvasRun([id], true, "selected");
                      }}
                      onClose={() => setSelectedFreeNode(null)}
                    />
                  )}
                </>
              );
            })()}
        </div>

        {showCanvas && (
          <div className="absolute bottom-4 left-18 z-20 hidden flex-col items-start gap-2 sm:flex">
            <CanvasMinimap
              nodes={minimapNodes}
              edges={minimapEdges}
              pan={pan}
              zoom={zoom}
              viewportRef={viewportRef}
              onNavigate={navigateCanvasTo}
              collapsed={minimapCollapsed}
            />
            <div className="flex w-[220px] items-center gap-2">
              <div className="glass-soft flex min-w-0 flex-1 flex-row items-center justify-between gap-0.5 rounded-xl border border-border p-1 shadow-[0_12px_36px_oklch(0_0_0/0.42)]">
                <button
                  type="button"
                  title="缩小"
                  onClick={() => setZoom((z) => clampZoom(z - ZOOM_STEP))}
                  className="flex size-9 items-center justify-center rounded-md text-foreground transition hover:bg-accent hover:text-accent-foreground"
                >
                  <Minus className="size-4" />
                </button>
                <span className="min-w-[2.5rem] text-center text-[10px] font-medium tabular-nums text-muted-foreground">
                  {Math.round(zoom * 100)}%
                </span>
                <button
                  type="button"
                  title="放大"
                  onClick={() => setZoom((z) => clampZoom(z + ZOOM_STEP))}
                  className="flex size-9 items-center justify-center rounded-md text-foreground transition hover:bg-accent hover:text-accent-foreground"
                >
                  <Plus className="size-4" />
                </button>
                <span className="mx-0.5 h-4 w-px bg-border" />
                <button
                  type="button"
                  title="重置布局与缩放"
                  onClick={resetLayout}
                  className="flex size-9 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground"
                >
                  <RotateCcw className="size-3.5" />
                </button>
              </div>
              <button
                type="button"
                title={minimapCollapsed ? "展开画布小地图" : "收起画布小地图"}
                aria-label={
                  minimapCollapsed ? "展开画布小地图" : "收起画布小地图"
                }
                aria-expanded={!minimapCollapsed}
                onClick={() => setMinimapCollapsed((value) => !value)}
                className={cn(
                  "flex size-10 items-center justify-center rounded-full border shadow-[0_12px_36px_oklch(0_0_0/0.42)] backdrop-blur-xl transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60",
                  minimapCollapsed
                    ? "border-border bg-muted text-muted-foreground hover:border-primary/45 hover:text-primary"
                    : "border-primary/45 bg-primary/10 text-primary hover:bg-primary/15",
                )}
              >
                <MapIcon className="size-4" />
              </button>
            </div>
          </div>
        )}

        {/* Selection toolbar — multi-select always; single-select when marquee/agent mix */}
        {(() => {
          const freeCount = selectedFreeNodeIds().length;
          const agentCount = marqueeIds.filter((id) =>
            visibleCanvasNodes.some((node) => node.id === id),
          ).length;
          const total = freeCount + agentCount;
          // Avoid stacking a 1-node bar over the palette; card delete is enough.
          if (!projectCanWrite || (total < 2 && agentCount === 0)) return null;
          return (
            <div className="absolute bottom-20 left-1/2 z-30 -translate-x-1/2">
              <div className="glass-deep flex items-center gap-2 rounded-lg border border-border px-3.5 py-2 shadow-lg shadow-black/30">
                <span className="text-[11px] text-foreground/90">
                  已选 {total} 个节点
                </span>
                <span className="text-[10px] text-muted-foreground">
                  Delete 删除
                </span>
                <span className="h-3 w-px bg-border" />
                <button
                  type="button"
                  onClick={() =>
                    setDeleteTarget({
                      title: `已选 ${total} 个节点`,
                      onConfirm: deleteMarqueeSelection,
                    })
                  }
                  className="text-[11px] font-medium text-destructive transition hover:text-destructive/80"
                >
                  删除
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMarqueeIds([]);
                    setSelectedFreeNode(null);
                    setSelectedNode(null);
                  }}
                  className="text-[11px] text-muted-foreground transition hover:text-foreground"
                >
                  取消
                </button>
              </div>
            </div>
          );
        })()}

        {/* First-run canvas — real creation actions, not a separate tutorial */}
        {showCanvas &&
          projectCanWrite &&
          shouldShowCanvasEmptyState(
            freeNodes.length,
            visibleCanvasNodes.length,
          ) && (
            <div className="pointer-events-none absolute inset-0 z-[15] flex items-center justify-center px-6">
              <div className="canvas-empty-hint pointer-events-auto w-full max-w-xl rounded-xl px-5 py-6 text-center sm:px-7 sm:py-7">
                <p className="text-[17px] font-semibold tracking-tight text-foreground">
                  先做出第一份素材
                </p>
                <p className="mx-auto mt-1.5 max-w-md text-[12px] leading-relaxed text-muted-foreground">
                  选择一个起点，节点会直接出现在画布上。之后可以继续连接、调整和重跑。
                </p>
                <div className="mt-5 grid gap-2 sm:grid-cols-3">
                  <button
                    type="button"
                    onClick={() => addFreeNode("gen_image")}
                    className="canvas-first-action group flex min-h-20 flex-col items-start justify-between rounded-xl border border-primary/35 bg-primary/10 p-3 text-left transition hover:border-primary/65 hover:bg-primary/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
                  >
                    <ImageIcon className="size-4 text-primary" />
                    <span>
                      <span className="block text-[12px] font-semibold text-foreground">生成图片</span>
                      <span className="mt-0.5 block text-[10px] text-muted-foreground">从提示词开始</span>
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => addFreeNode("gen_video")}
                    className="canvas-first-action group flex min-h-20 flex-col items-start justify-between rounded-xl border border-border bg-muted/70 p-3 text-left transition hover:border-primary/45 hover:bg-primary/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
                  >
                    <Film className="size-4 text-primary" />
                    <span>
                      <span className="block text-[12px] font-semibold text-foreground">生成视频</span>
                      <span className="mt-0.5 block text-[10px] text-muted-foreground">从画面或描述开始</span>
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => canvasImportInputRef.current?.click()}
                    className="canvas-first-action group flex min-h-20 flex-col items-start justify-between rounded-xl border border-border bg-muted/70 p-3 text-left transition hover:border-primary/45 hover:bg-primary/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
                  >
                    <Upload className="size-4 text-primary" />
                    <span>
                      <span className="block text-[12px] font-semibold text-foreground">导入素材</span>
                      <span className="mt-0.5 block text-[10px] text-muted-foreground">图片或视频都可以</span>
                    </span>
                  </button>
                </div>
                <p className="mt-4 text-[10px] text-muted-foreground/80">
                  也可以直接把图片或视频拖到画布
                </p>
              </div>
            </div>
          )}

        <input
          ref={canvasImportInputRef}
          type="file"
          accept="image/*,video/*,.mov"
          multiple
          disabled={!projectCanWrite}
          className="sr-only"
          onChange={(event) => {
            if (!projectCanWrite) return;
            const files = Array.from(event.target.files ?? []);
            event.target.value = "";
            void importCanvasFiles(files);
          }}
        />

        {/* Node palette — full controls appear after the first creation */}
        {showCanvas &&
          projectCanWrite &&
          !shouldShowCanvasEmptyState(
            freeNodes.length,
            visibleCanvasNodes.length,
          ) && (
          <div className="absolute bottom-4 left-1/2 z-20 -translate-x-1/2">
            <div className="canvas-palette-dock flex items-center gap-0.5 rounded-xl p-1.5">
              <button
                type="button"
                onClick={() => addFreeNode("gen_image")}
                className="flex h-9 items-center gap-1.5 rounded-xl px-3 text-[11px] font-medium text-foreground/90 transition hover:bg-accent hover:text-accent-foreground"
                title="添加生图节点"
                aria-label="添加生图节点"
              >
                <ImageIcon className="size-3.5 text-primary" />
                <span className="hidden sm:inline">生图</span>
              </button>
              <button
                type="button"
                onClick={() => addFreeNode("gen_video")}
                className="flex h-9 items-center gap-1.5 rounded-xl px-3 text-[11px] font-medium text-foreground/90 transition hover:bg-accent hover:text-accent-foreground"
                title="添加生视频节点"
                aria-label="添加生视频节点"
              >
                <Film className="size-3.5 text-primary" />
                <span className="hidden sm:inline">生视频</span>
              </button>
              <button
                type="button"
                onClick={() => addFreeNode("tts")}
                className="flex h-9 items-center gap-1.5 rounded-xl px-3 text-[11px] font-medium text-foreground/90 transition hover:bg-accent hover:text-accent-foreground"
                title="添加 TTS 配音节点"
                aria-label="添加 TTS 配音节点"
              >
                <AudioLines className="size-3.5 text-primary" />
                <span className="hidden sm:inline">TTS</span>
              </button>
              <button
                type="button"
                onClick={() => addFreeNode("text")}
                className="flex h-9 items-center gap-1.5 rounded-xl px-3 text-[11px] font-medium text-foreground/90 transition hover:bg-accent hover:text-accent-foreground"
                title="添加文本节点"
                aria-label="添加文本节点"
              >
                <FileText className="size-3.5 text-primary" />
                <span className="hidden sm:inline">文本</span>
              </button>
              <button
                type="button"
                onClick={() => addFreeNode("timeline")}
                className="flex h-9 items-center gap-1.5 rounded-xl px-3 text-[11px] font-medium text-foreground/90 transition hover:bg-accent hover:text-accent-foreground"
                title="添加时间线成片节点"
                aria-label="添加时间线成片节点"
              >
                <Scissors className="size-3.5 text-primary" />
                <span className="hidden sm:inline">时间线</span>
              </button>
              <div
                className="relative"
                data-node-palette-menu
                onPointerDown={(event) => event.stopPropagation()}
              >
                <button
                  type="button"
                  aria-label="打开素材处理节点菜单"
                  aria-expanded={nodePaletteMenu === "processing"}
                  onClick={() =>
                    setNodePaletteMenu((current) =>
                      current === "processing" ? null : "processing",
                    )
                  }
                  className="flex h-9 items-center gap-1.5 rounded-xl px-3 text-[11px] font-medium text-foreground/90 transition hover:bg-accent hover:text-accent-foreground"
                >
                  <Layers3 className="size-3.5 text-primary" />
                  <span className="hidden sm:inline">素材处理</span>
                </button>
                {nodePaletteMenu === "processing" && (
                  <div className="animate-spawn-pop glass-deep absolute bottom-full left-1/2 mb-2 w-48 -translate-x-1/2 rounded-xl border border-border p-1 shadow-xl">
                    {(
                      [
                        ["remove_background", "抠图", "本地处理"],
                        ["outpaint", "扩图", "本地 / RunningHub"],
                        ["upscale", "超分", "本地 / RunningHub"],
                        ["inpaint", "局部重绘", "本地 / RunningHub"],
                      ] as const
                    ).map(([kind, label, hint]) => (
                      <button
                        key={kind}
                        type="button"
                        onClick={() => {
                          addFreeNode(kind);
                          setNodePaletteMenu(null);
                        }}
                        className="block w-full rounded-md px-2.5 py-2 text-left transition hover:bg-accent hover:text-accent-foreground"
                      >
                        <span className="block text-[11px] text-foreground">
                          {label}
                        </span>
                        <span className="block text-[9px] text-muted-foreground">
                          {hint}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <div
                className="relative"
                data-node-palette-menu
                onPointerDown={(event) => event.stopPropagation()}
              >
                <button
                  type="button"
                  aria-label="打开专业制作节点菜单"
                  aria-expanded={nodePaletteMenu === "professional"}
                  onClick={() =>
                    setNodePaletteMenu((current) =>
                      current === "professional" ? null : "professional",
                    )
                  }
                  className="flex h-9 items-center gap-1.5 rounded-xl px-3 text-[11px] font-medium text-foreground/90 transition hover:bg-accent hover:text-accent-foreground"
                >
                  <MapIcon className="size-3.5 text-primary" />
                  <span className="hidden sm:inline">专业制作</span>
                </button>
                {nodePaletteMenu === "professional" && (
                  <div className="animate-spawn-pop glass-deep absolute bottom-full right-0 mb-2 w-52 rounded-xl border border-border p-1 shadow-xl">
                    {(
                      [
                        ["media_qa", "媒体质检", "实测时长 / 画幅 / 音轨"],
                        [
                          "variant_experiment",
                          "变体实验",
                          "绑定真实候选与指标",
                        ],
                        ["publish_video", "发布交付", "QA 门禁的项目内下载"],
                      ] as const
                    ).map(([kind, label, hint]) => (
                      <button
                        key={kind}
                        type="button"
                        onClick={() => {
                          addFreeNode(kind);
                          setNodePaletteMenu(null);
                        }}
                        className="block w-full rounded-md px-2.5 py-2 text-left transition hover:bg-accent hover:text-accent-foreground"
                      >
                        <span className="block text-[11px] text-foreground">
                          {label}
                        </span>
                        <span className="block text-[9px] text-muted-foreground">
                          {hint}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {pendingCanvasRun && (
        <CanvasExecutionConfirm
          estimate={pendingCanvasRun.estimate}
          onCancel={() => setPendingCanvasRun(null)}
          onConfirm={() => {
            const nodeIds = pendingCanvasRun.nodeIds;
            const rootNodeIds = pendingCanvasRun.rootNodeIds;
            const scope = pendingCanvasRun.scope;
            setPendingCanvasRun(null);
            void enqueueCanvasRun(nodeIds, false, scope, rootNodeIds);
          }}
        />
      )}

      {showComposer && !agentComposerLoaded && (
        <button
          type="button"
          onClick={() => setAgentPanelVisibility(true)}
          className="fixed bottom-5 right-5 z-[70] inline-flex size-11 items-center justify-center rounded-full border border-border bg-[color:var(--panel)] text-foreground shadow-xl backdrop-blur-xl transition hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50"
          title={
            agentStatus ? `展开创作 Agent：${agentStatus}` : "展开创作 Agent"
          }
          aria-label={
            agentStatus ? `展开创作 Agent，${agentStatus}` : "展开创作 Agent"
          }
        >
          <Bot className="size-5" />
          {(agentSlotActive ||
            agentRunLifecycleStatus === "resume_pending") && (
            <span className="absolute right-0 top-0 size-2.5 rounded-full bg-[color:var(--warning)] ring-2 ring-[color:var(--panel)]" />
          )}
        </button>
      )}

      {showComposer && agentComposerLoaded && (
        <LazyChunkBoundary
          label="创作 Agent"
          className="fixed bottom-5 right-5 z-[70] flex min-h-24 w-64 flex-col items-center justify-center gap-2 rounded-xl border border-border bg-[color:var(--panel)] p-4 text-center shadow-xl backdrop-blur-xl"
        >
          <Suspense
            fallback={
              <div className="fixed bottom-5 right-5 z-[70] inline-flex h-11 items-center gap-2 rounded-full border border-border bg-[color:var(--panel)] px-4 text-xs text-muted-foreground shadow-xl backdrop-blur-xl">
                <Loader2 className="size-4 animate-spin" />
                正在载入 Agent
              </div>
            }
          >
            <ComposerBar
              open={agentPanelOpen}
              form={form}
              readOnly={Boolean(jobId) && !projectCanWrite}
              onChange={updateField}
              onSend={(message, options) => void onSend(message, options)}
              onStop={stopAgent}
              onReleaseStuckAgent={
                jobId ? () => void releaseStuckAgent() : undefined
              }
              agentSlotActive={agentSlotActive}
              agentRunStatus={agentRunLifecycleStatus}
              agentTransportDisconnected={agentTransportDisconnected}
              agentReleaseBusy={agentReleaseBusy}
              agentUsage={agentUsage}
              agentFailureStage={agentFailureStage}
              skillBinding={skillBinding}
              skillOptions={skillOptions}
              skillLoading={skillOptionsLoading}
              skillBusy={skillBusy || agentSessionsLoading}
              skillProjectReady={Boolean(jobId)}
              onPrepareSkillMenu={() => void prepareSkillMenu()}
              onSelectSkill={(skillId) => void selectSkillForSession(skillId)}
              onClearSkill={() => void clearSkillForSession()}
              onUpload={(f) => void onUpload(f)}
              busy={busy}
              uploading={uploading}
              error={error}
              agentStatus={agentStatus}
              agentReply={agentReply}
              agentQuestions={agentQuestions}
              agentQuestionOptions={agentQuestionOptions}
              pendingApproval={agentPendingApproval}
              executionMode={agentExecutionMode}
              onExecutionModeChange={setAgentExecutionMode}
              executionContinuation={agentExecutionContinuation}
              onContinueExecution={continueAgentInExecuteMode}
              onOpenChange={setAgentPanelVisibility}
              sessions={agentSessions}
              activeSessionId={activeAgentSessionId}
              sessionsLoading={agentSessionsLoading}
              historyMessages={agentSessionMessages}
              historyRuns={agentSessionRuns}
              historyVersion={agentSessionHistoryVersion}
              onSelectSession={(sessionId) =>
                void selectAgentSession(sessionId)
              }
              onNewSession={() => void startAgentSession()}
              llmChannels={agentLlmChannels}
              llmSelection={agentLlmSelection}
              onLlmSelectionChange={(selection) => {
                projectAgentLlmSelectionRef.current = selection;
                setAgentLlmSelection(selection);
              }}
              streamEvents={agentStreamEvents}
              toolCalls={agentToolCalls}
            />
          </Suspense>
        </LazyChunkBoundary>
      )}

      {canvasContextMenu && projectCanWrite && (
        <div
          className="canvas-context-menu animate-spawn-pop fixed z-[120] w-52 rounded-lg border border-border bg-popover p-1 text-popover-foreground shadow-2xl shadow-black/50 backdrop-blur-xl"
          style={{ left: canvasContextMenu.sx, top: canvasContextMenu.sy }}
          onPointerDown={(event) => event.stopPropagation()}
          onClick={(event) => event.stopPropagation()}
          role="menu"
          aria-label="添加节点"
        >
          <p className="px-2.5 py-1.5 text-[10px] text-muted-foreground">
            在此处添加节点
          </p>
          <div
            className="select-menu-content relative"
            onPointerLeave={() => setCanvasContextMenuHover(null)}
          >
            {canvasContextMenuHover && (
              <span
                aria-hidden="true"
                className="select-hover-indicator"
                style={{
                  height: canvasContextMenuHover.height,
                  transform: `translateY(${canvasContextMenuHover.top}px)`,
                }}
              />
            )}
            {(
              [
                ["gen_image", "生图", "从提示词生成图片"],
                ["gen_video", "生视频", "生成或连接视频"],
                ["tts", "TTS 配音", "生成语音"],
                ["text", "文本", "内容 / 提示词片段"],
                ["timeline", "时间线", "剪辑为最终视频"],
                ["remove_background", "抠图", "移除平面背景"],
                ["outpaint", "扩图", "扩展画布边缘"],
                ["upscale", "超分", "2× / 4× 放大"],
                ["inpaint", "局部重绘", "原图与遮罩输入"],
              ] as [FreeNodeKind, string, string][]
            ).map(([kind, label, hint]) => (
              <button
                key={kind}
                type="button"
                role="menuitem"
                onClick={() => {
                  addFreeNode(kind, {
                    x: canvasContextMenu.x,
                    y: canvasContextMenu.y,
                  });
                  setCanvasContextMenu(null);
                  setCanvasContextMenuHover(null);
                }}
                onPointerEnter={(event) =>
                  setCanvasContextMenuHover({
                    top: event.currentTarget.offsetTop,
                    height: event.currentTarget.offsetHeight,
                  })
                }
                onFocus={(event) =>
                  setCanvasContextMenuHover({
                    top: event.currentTarget.offsetTop,
                    height: event.currentTarget.offsetHeight,
                  })
                }
                className="group relative z-10 flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-[11px] text-foreground transition-colors duration-150 hover:text-accent-foreground focus-visible:text-accent-foreground focus-visible:outline-none"
              >
                <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/15 text-primary transition-colors duration-150 group-hover:bg-primary/25 group-focus-visible:bg-primary/25">
                  {kind === "gen_image" ? (
                    <ImageIcon className="size-3" />
                  ) : kind === "gen_video" ? (
                    <Film className="size-3" />
                  ) : kind === "tts" ? (
                    <AudioLines className="size-3" />
                  ) : kind === "text" ? (
                    <FileText className="size-3" />
                  ) : kind === "timeline" ? (
                    <Scissors className="size-3" />
                  ) : (
                    <Layers3 className="size-3" />
                  )}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block leading-tight">{label}</span>
                  <span className="block text-[9px] leading-tight text-muted-foreground/60">
                    {hint}
                  </span>
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {spawnMenu &&
        (() => {
          const fromNode = freeNodes.find((n) => n.id === spawnMenu.from);
          const fromKind = fromNode?.kind;
          const canSpawn = (kind: FreeNodeKind) =>
            Boolean(
              fromKind &&
              resolveCanvasPorts(fromKind, kind, freeEdges, "__new_node__"),
            );
          const items: {
            kind: FreeNodeKind;
            label: string;
            hint: string;
            disabled: boolean;
          }[] = [
            {
              kind: "gen_image",
              label: "生图",
              hint: "生成一张图片",
              disabled: !canSpawn("gen_image"),
            },
            {
              kind: "gen_video",
              label: "生视频",
              hint: "生成或连接视频",
              disabled: !canSpawn("gen_video"),
            },
            {
              kind: "tts",
              label: "TTS",
              hint: "配音文案",
              disabled: !canSpawn("tts"),
            },
            {
              kind: "text",
              label: "文本",
              hint: "内容 / 提示词片段",
              disabled: !canSpawn("text"),
            },
            {
              kind: "timeline",
              label: "时间线成片",
              hint: "剪辑为最终视频",
              disabled: !canSpawn("timeline"),
            },
            {
              kind: "media_qa",
              label: "媒体质检",
              hint: "实测视频规格",
              disabled: !canSpawn("media_qa"),
            },
            {
              kind: "variant_experiment",
              label: "变体实验",
              hint: "绑定真实候选",
              disabled: !canSpawn("variant_experiment"),
            },
            {
              kind: "publish_video",
              label: "发布交付",
              hint: "QA 门禁交付",
              disabled: !canSpawn("publish_video"),
            },
            {
              kind: "remove_background",
              label: "抠图",
              hint: "移除平面背景",
              disabled: !canSpawn("remove_background"),
            },
            {
              kind: "outpaint",
              label: "扩图",
              hint: "扩展画布边缘",
              disabled: !canSpawn("outpaint"),
            },
            {
              kind: "upscale",
              label: "超分",
              hint: "2× / 4× 放大",
              disabled: !canSpawn("upscale"),
            },
            {
              kind: "inpaint",
              label: "局部重绘",
              hint: "原图与遮罩输入",
              disabled: !canSpawn("inpaint"),
            },
          ];
          return (
            <div
              className="animate-spawn-pop fixed z-[120] max-h-96 w-48 overflow-y-auto rounded-lg border border-border bg-popover text-popover-foreground shadow-2xl shadow-black/50 backdrop-blur-xl"
              style={{ left: spawnMenu.sx, top: spawnMenu.sy }}
              onPointerDown={(e) => e.stopPropagation()}
              onClick={(e) => e.stopPropagation()}
            >
              <p className="border-b border-border px-2.5 py-1.5 text-[10px] text-muted-foreground">
                从「{fromNode?.title ?? "节点"}」连接新节点
              </p>
              {items.map((item) => (
                <button
                  key={item.kind}
                  type="button"
                  disabled={item.disabled}
                  onClick={() => spawnFromMenu(item.kind)}
                  className={cn(
                    "group flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-[11px] transition",
                    item.disabled
                      ? "cursor-not-allowed text-muted-foreground/50"
                      : "text-foreground hover:bg-accent hover:text-accent-foreground",
                  )}
                >
                  <span
                    className={cn(
                      "flex size-5 shrink-0 items-center justify-center rounded-full transition",
                      item.disabled
                        ? "bg-muted text-muted-foreground/40"
                        : "bg-primary/15 text-primary group-hover:bg-primary/25",
                    )}
                  >
                    {item.kind === "gen_image" ? (
                      <ImageIcon className="size-3" />
                    ) : item.kind === "gen_video" ? (
                      <Film className="size-3" />
                    ) : item.kind === "text" ? (
                      <FileText className="size-3" />
                    ) : item.kind === "tts" ? (
                      <AudioLines className="size-3" />
                    ) : item.kind === "timeline" ? (
                      <Scissors className="size-3" />
                    ) : (
                      <Layers3 className="size-3" />
                    )}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block leading-tight">{item.label}</span>
                    <span className="block text-[9px] leading-tight text-muted-foreground/60">
                      {item.hint}
                    </span>
                  </span>
                </button>
              ))}
              <button
                type="button"
                onClick={() => setSpawnMenu(null)}
                className="w-full border-t border-border px-2.5 py-1 text-left text-[10px] text-muted-foreground transition hover:bg-accent hover:text-accent-foreground"
              >
                取消
              </button>
            </div>
          );
        })()}

      {deleteTarget && (
        <div
          className="fixed inset-0 z-[300] flex items-center justify-center bg-black/60 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-label="删除节点"
          onClick={() => setDeleteTarget(null)}
        >
          <div
            className="animate-spawn-pop glass-deep w-80 overflow-hidden rounded-lg border border-border shadow-2xl shadow-black/50"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex h-9 shrink-0 items-center justify-between border-b border-border px-3">
              <span className="flex items-center gap-1.5 text-[11px] font-semibold">
                <Trash2 className="size-3.5 text-destructive" />
                删除节点
              </span>
              <button
                type="button"
                className="flex size-6 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground"
                onClick={() => setDeleteTarget(null)}
                aria-label="关闭"
              >
                <X className="size-3.5" />
              </button>
            </div>
            <div className="px-3 py-3">
              <p className="text-xs leading-relaxed text-foreground/90">
                确定要删除「{deleteTarget.title}」节点吗？
              </p>
              <p className="mt-1 text-[10px] leading-snug text-muted-foreground">
                关联的连线会一并移除；Agent 计划节点可通过「重置布局」恢复。
              </p>
            </div>
            <div className="flex justify-end gap-1.5 border-t border-border px-3 py-2">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setDeleteTarget(null)}
              >
                取消
              </Button>
              <Button
                size="sm"
                className="bg-destructive text-white hover:bg-destructive/90"
                onClick={() => {
                  deleteTarget.onConfirm();
                  setDeleteTarget(null);
                }}
              >
                确认删除
              </Button>
            </div>
          </div>
        </div>
      )}

      {mediaPreview && (
        <MediaLightbox
          url={mediaPreview.url}
          kind={mediaPreview.kind === "video" ? "video" : "image"}
          title={mediaPreview.title}
          onClose={() => setMediaPreview(null)}
        />
      )}
    </div>
  );
}
