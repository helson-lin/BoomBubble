import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Loader2,
  Minus,
  Plus,
  RefreshCw,
  RotateCcw,
  Server,
} from "lucide-react";
import {
  Navigate,
  Route,
  Routes,
  useNavigate,
  useParams,
  useLocation,
} from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import {
  ComposerBar,
  type ComposerForm,
} from "@/components/canvas/ComposerBar";
import {
  INSPECTOR_GAP,
  INSPECTOR_W,
  NodeInspector,
} from "@/components/canvas/NodeInspector";
import {
  PipelineNodeCard,
  type NodeMediaPreview,
  type NodeVisualStatus,
} from "@/components/canvas/PipelineNode";
import { PipelineEdges } from "@/components/canvas/PipelineEdges";
import { AppSidebar, type NavKey } from "@/components/shell/AppSidebar";
import { AssetsPanel } from "@/components/shell/AssetsPanel";
import { ProjectsPanel } from "@/components/shell/ProjectsPanel";
import {
  artifactContentUrl,
  createVideoJob,
  deleteAsset,
  deleteVideoJob,
  getJobArtifacts,
  getVideoJob,
  healthz,
  isPreviewableMedia,
  listAssets,
  listProjects,
  listMediaModels,
  listTemplates,
  rerunVideoJob,
  sendAgentMessage,
  uploadProductImages,
  type ArtifactOut,
  type AssetItem,
  type HookItem,
  type JobStatusResponse,
  type MediaModelItem,
  type ProjectSummary,
  type TaskSummary,
  type TemplateItem,
} from "@/lib/api";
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
// defaultNodeLayout used for drag + reset
import { cn } from "@/lib/utils";

const LAYOUT_KEY = (id: string) => `boombuble.canvas.layout.${id || "draft"}`;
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
  // /projects/:id or /projects/new → smart canvas
  if (/^\/projects\/[^/]+/.test(pathname)) return "canvas";
  return "projects";
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/projects" replace />} />
      <Route path="/projects" element={<DashboardShell />} />
      <Route path="/projects/new" element={<DashboardShell />} />
      <Route path="/projects/:projectId" element={<DashboardShell />} />
      <Route path="/assets" element={<DashboardShell />} />
      <Route path="*" element={<Navigate to="/projects" replace />} />
    </Routes>
  );
}

function DashboardShell() {
  const navigate = useNavigate();
  const location = useLocation();
  const { projectId: routeProjectId } = useParams<{ projectId?: string }>();
  const nav = navFromPath(location.pathname);
  const isNewProject = location.pathname === "/projects/new";
  const routeJobId =
    routeProjectId && routeProjectId !== "new" ? routeProjectId : "";

  const [form, setForm] = useState<ComposerForm>(DEFAULT_FORM);
  const [jobId, setJobId] = useState(routeJobId);
  const [job, setJob] = useState<JobStatusResponse | null>(null);
  const [artifacts, setArtifacts] = useState<ArtifactOut[]>([]);
  const [apiHealth, setApiHealth] = useState<{
    ok: boolean;
    version?: string;
    error?: string;
  }>({ ok: false });
  const [busy, setBusy] = useState(false);
  const [agentStatus, setAgentStatus] = useState<string | null>(null);
  const [agentQuestions, setAgentQuestions] = useState<string[]>([]);
  const [agentReply, setAgentReply] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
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
  const [templateOptions, setTemplateOptions] = useState<TemplateItem[]>([]);
  const [hookOptions, setHookOptions] = useState<HookItem[]>([]);
  const [imageModelOptions, setImageModelOptions] = useState<MediaModelItem[]>(
    [],
  );
  const [videoModelOptions, setVideoModelOptions] = useState<MediaModelItem[]>(
    [],
  );
  const [composerOpen, setComposerOpen] = useState(true);

  // pan / zoom / free node layout
  const viewportRef = useRef<HTMLDivElement>(null);
  const [pan, setPan] = useState({ x: 24, y: 16 });
  const [zoom, setZoom] = useState(loadZoom);
  const layoutKey = routeJobId || (isNewProject ? "draft" : "draft");
  const [layout, setLayout] = useState<Record<string, NodePos>>(() =>
    loadLayout(layoutKey),
  );
  const panDrag = useRef<{
    x: number;
    y: number;
    px: number;
    py: number;
  } | null>(null);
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

  const statusMap = useMemo(() => {
    const map: Record<string, NodeVisualStatus> = {};
    for (const n of CANVAS_NODES) {
      map[n.id] = resolveNodeStatus(n.id, job, taskMap);
    }
    return map;
  }, [job, taskMap]);

  const plannedCanvasNodes = useMemo(() => {
    const raw = job?.metadata?.workflow_plan;
    const inputNode = (generic: boolean): CanvasNodeDef => ({
      ...CANVAS_NODES.find((node) => node.id === "input")!,
      title: generic ? "任务输入" : "商品输入",
      subtitle: generic ? "目标 · 上下文 · 素材" : "图片 · 卖点 · 时长",
    });
    const outputNode = (generic: boolean): CanvasNodeDef => ({
      ...CANVAS_NODES.find((node) => node.id === "output")!,
      title: generic ? "任务结果" : "成片输出",
      subtitle: generic ? "交付 · 反馈 · 下一步" : "预览交付",
    });

    if (!raw || typeof raw !== "object") {
      // New Agent projects show no fixed product graph before the first turn.
      if (!job) return [];
      const workMode = String(job.metadata?.work_mode || "agent");
      if (workMode === "pipeline") return CANVAS_NODES;
      return [inputNode(true)];
    }
    const plan = raw as {
      nodes?: unknown;
      intent_type?: unknown;
      needs_input?: unknown;
    };
    const nodes = plan.nodes;
    if (!Array.isArray(nodes)) return [inputNode(true)];
    const planNodes = nodes.filter(
      (node): node is { task_name?: unknown; depends_on?: unknown } =>
        Boolean(node) && typeof node === "object",
    );
    const intentType = String(plan.intent_type || "general");
    const generic = ![
      "product_video",
      "video_marketing",
      "marketing_video",
      "short_video",
    ].includes(intentType);
    if (plan.needs_input || planNodes.length === 0) return [inputNode(generic)];

    const plannedNames = new Set(
      planNodes.map((node) => String(node.task_name || "")).filter(Boolean),
    );
    const visible = new Set(["input", "output", ...plannedNames]);
    const defs = planNodes.map((plannedNode, index): CanvasNodeDef => {
      const id = String(plannedNode.task_name || `step_${index + 1}`);
      const existing = CANVAS_NODES.find((node) => node.id === id);
      const proposedParents = Array.isArray(plannedNode.depends_on)
        ? plannedNode.depends_on.map(String).filter((parent) => visible.has(parent))
        : [];
      const parents = proposedParents.length ? proposedParents : ["input"];
      if (existing) return { ...existing, parents };
      const titleMap: Record<string, string> = {
        understand_request: "理解目标",
        gather_context: "补充上下文",
        research: "研究分析",
        create: "执行创作",
        review: "检查评审",
        deliver: "整理交付",
      };
      return {
        id,
        title: titleMap[id] || id.replaceAll("_", " "),
        subtitle: "Agent 计划步骤",
        col: index + 1,
        row: 0,
        parents,
      };
    });
    const last = defs.at(-1)?.id;
    return [inputNode(generic), ...defs, { ...outputNode(generic), parents: last ? [last] : ["input"] }];
  }, [job]);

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

  const progress = useMemo(() => {
    if (!job?.tasks?.length) return { done: 0, total: 0, pct: 0 };
    const total = job.tasks.length;
    const done = job.tasks.filter(
      (t) => t.status === "success" || t.status === "skipped",
    ).length;
    return { done, total, pct: Math.round((done / total) * 100) };
  }, [job]);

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

  function clampZoom(z: number) {
    return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round(z * 100) / 100));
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
    if (panDrag.current) {
      setPan({
        x: panDrag.current.px + (e.clientX - panDrag.current.x),
        y: panDrag.current.py + (e.clientY - panDrag.current.y),
      });
    }
  }

  function onCanvasPointerUp() {
    if (nodeDrag.current) return;
    panDrag.current = null;
  }

  function onWheelZoom(e: React.WheelEvent) {
    // Trackpad pinch often sends ctrlKey; also allow plain wheel over canvas
    e.preventDefault();
    const delta = e.deltaY > 0 ? -ZOOM_STEP : ZOOM_STEP;
    setZoom((z) => clampZoom(z + delta));
  }

  function resetLayout() {
    const base = defaultNodeLayout();
    setLayout(base);
    saveLayout(layoutKey, base);
    setZoom(1);
    setPan({ x: 24, y: 16 });
  }

  const refreshHealth = useCallback(async () => {
    try {
      const h = await healthz();
      setApiHealth({ ok: true, version: h.version });
    } catch (e) {
      setApiHealth({
        ok: false,
        error: e instanceof Error ? e.message : String(e),
      });
    }
  }, []);

  const refreshJob = useCallback(
    async (id?: string) => {
      const target = (id ?? jobId).trim();
      if (!target) return;
      try {
        const [j, a] = await Promise.all([
          getVideoJob(target),
          getJobArtifacts(target),
        ]);
        setJob(j);
        setArtifacts(a.artifacts);
        setJobId(j.job_id);
        const metadata = j.metadata || {};
        const plan = metadata.workflow_plan;
        const questions = Array.isArray(metadata.agent_questions)
          ? metadata.agent_questions.map(String).filter(Boolean)
          : [];
        setAgentQuestions(questions);
        setAgentReply(
          typeof metadata.agent_response === "string"
            ? metadata.agent_response
            : null,
        );
        if (plan && typeof plan === "object" && Array.isArray((plan as { nodes?: unknown }).nodes)) {
          const nodes = (plan as { nodes: unknown[] }).nodes;
          setAgentStatus(
            questions.length
              ? "Agent 需要少量补充信息"
              : metadata.agent_intent === "general"
                ? `Agent 已设计 ${nodes.length} 个通用步骤`
                : `Agent 已规划 ${nodes.length} 个节点`,
          );
        } else if (j.status === "PLANNING") {
          setAgentStatus("Agent 正在规划节点流程…");
        } else {
          setAgentStatus(null);
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      }
    },
    [jobId],
  );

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

  async function handleDeleteProject(targetJobId: string) {
    setError(null)
    try {
      await deleteVideoJob(targetJobId)
      if (targetJobId === jobId) {
        setJob(null)
        setJobId("")
        setArtifacts([])
        navigate("/projects")
      }
      await refreshProjects()
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error))
      throw error
    }
  }

  async function handleDeleteAsset(assetId: string) {
    setError(null)
    try {
      await deleteAsset(assetId)
      await refreshAssets()
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error))
      throw error
    }
  }

  useEffect(() => {
    void refreshHealth();
    const t = window.setInterval(() => void refreshHealth(), 10000);
    return () => window.clearInterval(t);
  }, [refreshHealth]);

  useEffect(() => {
    void listTemplates()
      .then((res) => {
        setTemplateOptions(res.templates || []);
        setHookOptions(res.hooks || []);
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
        setImageModelOptions(res.image_models || []);
        setVideoModelOptions(res.video_models || []);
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
  }, []);

  useEffect(() => {
    if (nav === "projects") void refreshProjects();
    if (nav === "assets") void refreshAssets();
  }, [nav, refreshProjects, refreshAssets]);

  // Sync job from URL — survives refresh
  useEffect(() => {
    if (isNewProject) {
      setJob(null);
      setJobId("");
      setArtifacts([]);
      return;
    }
    if (!routeJobId) return;
    if (routeJobId === jobId && job) return;
    setJobId(routeJobId);
    void refreshJob(routeJobId);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only re-load when route id changes
  }, [routeJobId, isNewProject]);

  useEffect(() => {
    if (!jobId || !autoRefresh || terminal || nav !== "canvas") return;
    const t = window.setInterval(() => void refreshJob(jobId), 900);
    return () => window.clearInterval(t);
  }, [jobId, autoRefresh, terminal, refreshJob, nav]);

  function updateField<K extends keyof ComposerForm>(
    key: K,
    value: ComposerForm[K],
  ) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  async function onUpload(files: FileList) {
    setUploading(true);
    setError(null);
    try {
      const res = await uploadProductImages(files);
      const uris = (res.uris || []) as string[];
      if (uris.length) {
        setForm((prev) => {
          const cur = lines(prev.images);
          return { ...prev, images: [...cur, ...uris].join("\n") };
        });
        void refreshAssets();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setUploading(false);
    }
  }

  async function onSend(agentMessage: string) {
    const message = agentMessage.trim();
    if (!message) return;
    setBusy(true);
    setAgentStatus("Agent 正在理解你的目标…");
    setError(null);
    setSelectedNode("input");
    try {
      if (jobId && job?.metadata?.work_mode === "agent") {
        await sendAgentMessage(jobId, message);
        setAutoRefresh(true);
        await refreshJob(jobId);
        return;
      }

      const hasProjectContext = Boolean(
        form.product_name.trim() ||
          form.product_id.trim() ||
          form.selling_points.trim() ||
          form.pain_points.trim() ||
          form.images.trim(),
      );
      const payload = {
        ...(hasProjectContext
          ? {
              product: {
                product_id: form.product_id.trim() || `agent_${Date.now()}`,
                product_name: form.product_name.trim(),
                category: form.category.trim() || undefined,
                price: form.price ? Number(form.price) : undefined,
                selling_points: lines(form.selling_points),
                pain_points: lines(form.pain_points),
                target_audience: lines(form.target_audience),
                assets: { images: lines(form.images) },
                promo: {
                  cta: form.cta.trim(),
                  discount_text: form.discount_text.trim() || undefined,
                },
                platform: form.platform.trim() || undefined,
                style: form.template_id || form.style || undefined,
                template_id: form.template_id || undefined,
                hook_type: form.hook_type || undefined,
                image_model: form.image_model || undefined,
                video_model: form.video_model || undefined,
                duration_sec: Number(form.duration_sec) || 20,
              },
            }
          : {}),
        platform: form.platform.trim() || undefined,
        style: form.template_id || form.style || undefined,
        template_id: form.template_id || undefined,
        hook_type: form.hook_type || undefined,
        image_model: form.image_model || undefined,
        video_model: form.video_model || undefined,
        duration_sec: Number(form.duration_sec) || undefined,
        variant_count: Number(form.variant_count) || 1,
        tts_enabled: Boolean(form.tts_enabled),
        agent_message: message,
        work_mode: "agent" as const,
      };
      const created = await createVideoJob(payload);
      setAutoRefresh(true);
      setSelectedNode("input");
      void refreshProjects();
      // URL carries project id so refresh keeps the canvas
      navigate(`/projects/${created.job_id}`, { replace: true });
      await refreshJob(created.job_id);
    } catch (e) {
      setAgentStatus(null);
      setAgentQuestions([]);
      setAgentReply(null);
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  function openProject(id: string) {
    setError(null);
    setAgentStatus(null);
    setAgentQuestions([]);
    setAgentReply(null);
    setAutoRefresh(true);
    setSelectedNode(null);
    navigate(`/projects/${id}`);
  }

  function newProject() {
    setJob(null);
    setJobId("");
    setArtifacts([]);
    setSelectedNode(null);
    setError(null);
    setAgentStatus(null);
    setAgentQuestions([]);
    setAgentReply(null);
    navigate("/projects/new");
  }

  async function onRerun() {
    if (!jobId) return;
    setBusy(true);
    setError(null);
    try {
      const j = await rerunVideoJob(jobId, {
        note: "canvas rerun",
        from_status: "SCRIPTING",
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

  const showCanvas = nav === "canvas";
  const showComposer = nav === "canvas";
  const waitingForPlan =
    showCanvas &&
    (!job ||
      !job.metadata?.workflow_plan ||
      Boolean((job.metadata.workflow_plan as { needs_input?: unknown })?.needs_input)) &&
    plannedCanvasNodes.length <= 1;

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

      <AppSidebar
        active={nav === "canvas" ? "projects" : nav}
        onSelect={(key) => {
          if (key === "projects") {
            navigate("/projects");
          } else if (key === "assets") {
            navigate("/assets");
          }
        }}
      />

      {/* top bar */}
      <header className="glass absolute inset-x-0 top-0 z-30 flex items-center justify-between gap-3 border-b border-white/10 py-2.5 pl-4 pr-4 sm:pl-5">
        <div className="flex items-center gap-2.5">
          {/*<div className="flex size-9 items-center justify-center rounded-full">
            <Sparkles className="size-4" />
          </div>*/}
          <div>
            <h1 className="text-sm font-semibold tracking-tight">
              BoomBuble ·{" "}
              {nav === "projects"
                ? "项目"
                : nav === "assets"
                  ? "资产"
                  : "智能画布"}
            </h1>
            <p className="text-[11px] text-muted-foreground">
              {nav === "projects"
                ? "管理全部成片任务"
                : nav === "assets"
                  ? "浏览上传的参考素材"
                  : "Agent 规划 → 节点执行 → 产物预览"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {showCanvas && jobId && (
            <Badge variant="outline" className="text-[10px]">
              智能画布
            </Badge>
          )}
          <Badge
            variant={apiHealth.ok ? "success" : "danger"}
            className="gap-1"
          >
            <Server className="size-3" />
            {apiHealth.ok ? `API ${apiHealth.version}` : "API 离线"}
          </Badge>
          {job && showCanvas && (
            <>
              <Badge variant="secondary" className="font-mono text-[10px]">
                {job.job_id.slice(0, 8)}…
              </Badge>
              <Badge
                variant={
                  job.status === "READY"
                    ? "success"
                    : job.status.startsWith("FAILED")
                      ? "danger"
                      : "warning"
                }
              >
                {job.status}
              </Badge>
              <span className="hidden text-[11px] text-muted-foreground sm:inline">
                {progress.done}/{progress.total} · {progress.pct}%
              </span>
            </>
          )}
          {showCanvas && (
            <>
              <button
                type="button"
                title="刷新任务"
                disabled={!jobId}
                onClick={() => void refreshJob()}
                className="glass-soft inline-flex size-9 items-center justify-center rounded-full text-foreground transition hover:bg-white/10 disabled:opacity-40"
              >
                <RefreshCw className="size-3.5" />
              </button>
              <button
                type="button"
                title="重跑当前计划"
                disabled={!jobId || busy}
                onClick={() => void onRerun()}
                className="glass-soft inline-flex size-9 items-center justify-center rounded-full px-3 text-[11px] font-medium text-foreground transition hover:bg-white/10 disabled:opacity-40 sm:w-auto sm:rounded-full sm:px-3"
              >
                重跑
              </button>
              <label className="glass-soft flex h-9 items-center gap-1.5 rounded-full px-3 text-[11px] text-muted-foreground">
                <input
                  type="checkbox"
                  checked={autoRefresh}
                  onChange={(e) => setAutoRefresh(e.target.checked)}
                  className="size-3.5 accent-primary"
                />
                自动
              </label>
            </>
          )}
        </div>
      </header>

      {/* Projects / Assets — frosted content shell */}
      {nav === "projects" && (
        <div className="absolute inset-0 top-[52px] z-20 px-3 pb-3">
          <div className="glass h-full overflow-hidden rounded-2xl">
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
        <div className="absolute inset-0 top-[52px] z-20 px-3 pb-3">
          <div className="glass h-full overflow-hidden rounded-2xl">
            <AssetsPanel
              assets={assets}
              total={assetsTotal}
              videoCount={assetsVideoCount}
              imageCount={assetsImageCount}
              loading={assetsLoading}
              onRefresh={() => void refreshAssets()}
              onOpenProject={(id) => void openProject(id)}
              onDelete={handleDeleteAsset}
            />
          </div>
        </div>
      )}

      {waitingForPlan && (
        <div className="pointer-events-none absolute inset-0 z-[5] flex items-center justify-center px-6 pb-24 pt-12">
          <div className="max-w-sm text-center text-muted-foreground">
            <p className="text-sm font-medium text-foreground/80">
              {job ? "Agent 正在理解并规划任务" : "告诉 Agent 你想完成什么"}
            </p>
            <p className="mt-2 text-[12px] leading-relaxed">
              {job
                ? agentQuestions.length
                  ? "请在底部对话中补充信息，Agent 会继续规划。"
                  : "规划完成后，智能画布会展示本次任务需要的节点。"
                : "先说目标即可；信息不足时 Agent 会主动追问。"}
            </p>
          </div>
        </div>
      )}

      {/* Agent plan canvas viewport */}
      <div
        ref={viewportRef}
        className={cn(
          "absolute inset-0 cursor-grab active:cursor-grabbing",
          !showCanvas && "pointer-events-none invisible",
        )}
        onPointerDown={(e) => {
          if (nodeDrag.current) return;
          if (
            (e.target as HTMLElement).closest(
              "[data-pipeline-node], [data-node-inspector], a, input, textarea, video, audio, button, select",
            )
          )
            return;
          // Blank canvas: deselect node (LoveArt / TapNow style)
          if (selectedNode) setSelectedNode(null);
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
        onWheel={onWheelZoom}
      >
        <div
          className="canvas-dot-grid absolute inset-0 opacity-80"
          aria-hidden
        />
        <div
          className="absolute origin-top-left will-change-transform"
          style={{
            width: size.width,
            height: size.height,
            transform: `translate(${pan.x}px, ${pan.y + 52}px) scale(${zoom})`,
          }}
        >
          <PipelineEdges
            statusMap={statusMap}
            layout={layout}
            nodes={plannedCanvasNodes}
          />
          {plannedCanvasNodes.map((n) => {
            const pos = positionForNode(n.id);
            return (
              <PipelineNodeCard
                key={n.id}
                id={n.id}
                title={n.title}
                subtitle={n.subtitle}
                status={statusMap[n.id] || (job ? "ready" : "idle")}
                message={nodeMessage(n.id)}
                selected={selectedNode === n.id}
                x={pos.x}
                y={pos.y}
                thumbUrl={nodeThumb(n.id)}
                media={nodeMedia(n.id)}
                onDragStart={onNodeDragStart}
                onClick={() => {
                  if (suppressNodeClick.current) {
                    suppressNodeClick.current = false;
                    return;
                  }
                  // Toggle: click same node again closes popover
                  setSelectedNode((cur) => (cur === n.id ? null : n.id));
                }}
              />
            );
          })}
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
                  onClose={() => setSelectedNode(null)}
                  x={px}
                  y={py}
                  width={Math.max(panelW, INSPECTOR_W)}
                />
              );
            })()}
        </div>

        {/* Zoom controls */}
        {showCanvas && (
          <div
            className={cn(
              "absolute right-4 z-20 flex flex-col items-center gap-1 transition-[bottom]",
              composerOpen ? "bottom-[168px] sm:bottom-[152px]" : "bottom-16",
            )}
          >
            <div className="glass-soft flex flex-col items-center gap-0.5 rounded-full p-1">
              <button
                type="button"
                title="放大"
                onClick={() => setZoom((z) => clampZoom(z + ZOOM_STEP))}
                className="flex size-9 items-center justify-center rounded-full text-foreground transition hover:bg-white/10"
              >
                <Plus className="size-4" />
              </button>
              <span className="min-w-[2.5rem] text-center text-[10px] font-medium tabular-nums text-muted-foreground">
                {Math.round(zoom * 100)}%
              </span>
              <button
                type="button"
                title="缩小"
                onClick={() => setZoom((z) => clampZoom(z - ZOOM_STEP))}
                className="flex size-9 items-center justify-center rounded-full text-foreground transition hover:bg-white/10"
              >
                <Minus className="size-4" />
              </button>
              <button
                type="button"
                title="重置布局与缩放"
                onClick={resetLayout}
                className="flex size-9 items-center justify-center rounded-full text-muted-foreground transition hover:bg-white/10 hover:text-foreground"
              >
                <RotateCcw className="size-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      {showComposer && (
        <ComposerBar
          form={form}
          onChange={updateField}
          onSend={(message) => void onSend(message)}
          onUpload={(f) => void onUpload(f)}
          busy={busy}
          uploading={uploading}
          error={error}
          templates={templateOptions}
          hooks={hookOptions}
          imageModels={imageModelOptions}
          videoModels={videoModelOptions}
          agentStatus={agentStatus}
          agentReply={agentReply}
          agentQuestions={agentQuestions}
          onDockOpenChange={setComposerOpen}
        />
      )}

      {busy && (
        <div className="pointer-events-none absolute left-1/2 top-16 z-40 -translate-x-1/2">
          <div className="flex items-center gap-2 rounded-full border bg-card px-3 py-1.5 text-xs shadow-md">
            <Loader2 className="size-3.5 animate-spin text-primary" />
            提交任务…
          </div>
        </div>
      )}
    </div>
  );
}
