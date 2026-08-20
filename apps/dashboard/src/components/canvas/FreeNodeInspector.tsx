import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  ChevronDown,
  Camera,
  FileText,
  ImagePlus,
  Loader2,
  Play,
  Check,
  Film,
  Image,
  Sparkles,
  Type,
  X,
} from "lucide-react";

import { DotMatrixLoader } from "@/components/ui/dot-matrix-loader";
import { AutoTextarea } from "@/components/ui/auto-textarea";
import { Button } from "@/components/ui/button";
import {
  ReferenceStack,
  type ReferenceStackItem,
} from "@/components/ui/reference-stack";
import {
  PromptEditor,
  type PromptEditorHandle,
} from "@/components/ui/prompt-editor";
import { Select, type SelectOption } from "@/components/ui/select";
import {
  mediaUriUrl,
  streamAgentMessage,
  uploadAgentAttachments,
  type AgentAttachment,
  type AgentLlmSelection,
  type AgentStreamEvent,
  type LlmChannelItem,
} from "@/lib/api";
import type { CanvasP0Node } from "@/lib/canvasP0";
import { message } from "@/lib/message";
import {
  CAMERA_PRESETS,
  DEFAULT_CAMERA_CONTROL,
  fillUgcMasterPrompt,
  type FreeNode,
  type FreeNodeVariant,
} from "@/lib/freeCanvas";
import type { MediaModelItem, TemplateItem } from "@/lib/api";
import {
  imageAspectRatios,
  preferredImageParameters,
} from "@/lib/imageModelCapabilities";
import { cn } from "@/lib/utils";
import {
  aspectRatioLabel,
  preferredVideoParameters,
  videoAspectRatios,
  videoDurationOptions,
  videoResolutionOptions,
} from "@/lib/videoModelCapabilities";

export type UgcPresetSlots = {
  productName?: string;
  painPoint?: string;
  mainBenefit?: string;
};

type ModelOption = MediaModelItem;

type ChannelOption = { id: string; label: string };
type ProcessingChannelOption = ChannelOption & {
  capabilities?: string[];
  configured?: boolean;
  available?: boolean;
};

export type FreeNodeReference = {
  id: string;
  url?: string | null;
  label: string;
  source?: string;
  pending?: boolean;
  removable?: boolean;
};

export function TextNodeAiAssistant({
  node,
  jobId,
  projectId,
  llmChannels = [],
  llmSelection,
  x,
  y,
  width = 420,
  onChange,
}: {
  node: CanvasP0Node;
  jobId?: string;
  projectId?: string;
  llmChannels?: LlmChannelItem[];
  llmSelection?: AgentLlmSelection | null;
  x: number;
  y: number;
  width?: number;
  onChange: (patch: Partial<FreeNode>) => void;
}) {
  const [request, setRequest] = useState("");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attachments, setAttachments] = useState<AgentAttachment[]>([]);
  const fileRef = useRef<HTMLInputElement>(null);
  const textValue = node.content ?? node.prompt;
  const availableChannels = llmChannels.filter(
    (channel) => channel.configured !== false && channel.available !== false,
  );
  const selectedProvider =
    availableChannels.find((channel) => channel.id === node.modelProvider)?.id ||
    availableChannels.find((channel) => channel.id === llmSelection?.provider)
      ?.id ||
    availableChannels.find((channel) => channel.is_default)?.id ||
    availableChannels[0]?.id ||
    "";
  const selectedChannel =
    availableChannels.find((channel) => channel.id === selectedProvider) ||
    availableChannels[0];
  const channelModels = selectedChannel?.models?.length
    ? selectedChannel.models
    : selectedChannel?.model
      ? [selectedChannel.model]
      : [];
  const selectedModel =
    channelModels.find((model) => model === node.model) ||
    channelModels.find((model) => model === llmSelection?.model) ||
    selectedChannel?.model ||
    channelModels[0] ||
    "";
  const channelOptions = availableChannels.map((channel) => ({
    value: channel.id,
    label: channel.label || channel.id,
  }));
  const modelOptions = channelModels.map((model) => ({
    value: model,
    label: model,
  }));
  const imageAttachments = attachments.filter(
    (attachment) => attachment.kind === "image",
  );
  const documentAttachments = attachments.filter(
    (attachment) => attachment.kind === "document",
  );
  const canGenerate = Boolean(
    jobId &&
      selectedProvider &&
      selectedModel &&
      !busy &&
      !uploading &&
      (request.trim() || attachments.length),
  );

  function persistModel(provider: string, model: string) {
    if (!provider || !model) return;
    if (node.modelProvider === provider && node.model === model) return;
    onChange({ modelProvider: provider, model });
  }

  async function addAttachments(files: File[]) {
    if (!files.length || uploading) return;
    setUploading(true);
    setError(null);
    try {
      const result = await uploadAgentAttachments(files, projectId);
      setAttachments((current) => {
        const known = new Set(current.map((item) => item.uri));
        return [
          ...current,
          ...result.items.filter((item) => !known.has(item.uri)),
        ];
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "附件上传失败");
    } finally {
      setUploading(false);
    }
  }

  async function generate() {
    const prompt = request.trim();
    if (!canGenerate || !jobId) return;
    persistModel(selectedProvider, selectedModel);
    setBusy(true);
    setError(null);
    setDraft("");
    let reply = "";
    const attachmentHint = attachments.length
      ? `\n附件：${attachments.map((item) => item.name).join("、")}`
      : "";
    try {
      await streamAgentMessage(
        jobId,
        `这是文本节点的内容编辑请求。仅生成可直接放入文本节点的最终文本，不要调用工具、不要修改画布、不要解释过程。\n当前文本：\n${textValue || "（空）"}\n用户要求：${prompt || "根据附件生成文本"}${attachmentHint}`,
        null,
        (event: AgentStreamEvent) => {
          if (event.type === "message.delta") {
            reply += event.delta || "";
            setDraft(reply);
          } else if (event.type === "message.done" && event.message) {
            reply = event.message;
            setDraft(reply);
          } else if (event.type === "error") {
            throw new Error(event.message || "模型生成失败");
          }
        },
        { provider: selectedProvider, model: selectedModel },
        {
          executionMode: "analyze",
          referenceImages: imageAttachments.map((item) => item.uri),
          attachments,
        },
      );
      if (!reply.trim()) throw new Error("模型没有返回可用文本");
      onChange({
        content: reply,
        prompt: reply,
        model: selectedModel,
        modelProvider: selectedProvider,
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "模型生成失败");
    } finally {
      setBusy(false);
    }
  }

  return (
    <aside
      role="dialog"
      aria-label="AI 填写文本"
      style={{ left: x, top: y, width }}
      onPointerDown={(event) => event.stopPropagation()}
      className="glass-deep absolute z-40 overflow-hidden rounded-2xl border border-border text-card-foreground shadow-2xl shadow-black/40"
    >
      <input
        ref={fileRef}
        data-text-node-attachments
        type="file"
        accept="image/jpeg,image/png,image/webp,application/pdf,text/html,text/markdown,text/plain,application/json,text/csv,.pdf,.html,.htm,.md,.markdown,.txt,.json,.csv"
        multiple
        className="sr-only"
        onChange={(event) => {
          void addAttachments(Array.from(event.target.files ?? []));
          event.target.value = "";
        }}
      />
      <div className="flex items-start gap-3 px-3 pb-2 pt-3">
        <div className="flex shrink-0 flex-col items-start gap-1.5">
          <button
            type="button"
            disabled={uploading || busy}
            onClick={() => fileRef.current?.click()}
            title="添加附件（图片、PDF、Markdown、文本）"
            aria-label="添加文本附件"
            className="flex size-12 items-center justify-center rounded-xl border border-dashed border-border bg-muted/40 text-muted-foreground transition hover:border-primary/45 hover:bg-primary/[0.06] hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-50"
          >
            {uploading ? (
              <Loader2 className="size-4 animate-spin" />
            ) : (
              <ImagePlus className="size-4" strokeWidth={1.7} />
            )}
          </button>
          <ReferenceStack
            size="sm"
            references={imageAttachments.map((item, index) => ({
              id: item.uri,
              source: item.uri,
              url: item.url || mediaUriUrl(item.uri),
              label: item.name || `参考图 ${index + 1}`,
              removable: true,
            }))}
            onRemove={(reference) => {
              if (!reference.source) return;
              setAttachments((current) =>
                current.filter((item) => item.uri !== reference.source),
              );
            }}
          />
        </div>
        <div className="min-w-0 flex-1">
          <AutoTextarea
            value={request}
            onChange={(event) => setRequest(event.target.value)}
            onKeyDown={(event) => {
              if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                event.preventDefault();
                void generate();
              }
            }}
            placeholder="描述你想生成的文本内容..."
            minRows={3}
            maxRows={6}
            disabled={busy}
            className="min-h-16 w-full resize-none rounded-none border-0 bg-transparent px-0 py-0.5 text-[13px] leading-relaxed shadow-none placeholder:text-muted-foreground/70 focus-visible:ring-0"
          />
          {documentAttachments.length > 0 && (
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {documentAttachments.map((attachment) => (
                <div
                  key={attachment.uri}
                  className="flex h-7 max-w-40 items-center gap-1 rounded-md bg-muted pl-1.5 pr-0.5 text-[10px] text-foreground/80"
                  title={attachment.name}
                >
                  <FileText className="size-3 shrink-0 text-primary" />
                  <span className="truncate">{attachment.name}</span>
                  <button
                    type="button"
                    className="flex size-5 items-center justify-center rounded text-muted-foreground hover:text-foreground"
                    onClick={() =>
                      setAttachments((current) =>
                        current.filter((item) => item.uri !== attachment.uri),
                      )
                    }
                    aria-label={`移除附件 ${attachment.name}`}
                  >
                    <X className="size-3" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
      <div className="flex items-center gap-1.5 px-2.5 pb-2.5 pt-1">
        <span className="flex h-8 shrink-0 items-center gap-1 rounded-md px-2 text-[11px] text-foreground/80">
          <Type className="size-3.5 text-muted-foreground" strokeWidth={1.8} />
          文本生成
        </span>
        {channelOptions.length > 1 && (
          <Select
            variant="toolbar"
            menuPlacement="top"
            className="w-[7rem] shrink-0"
            value={selectedProvider}
            onChange={(value) => {
              const nextChannel = availableChannels.find(
                (channel) => channel.id === value,
              );
              persistModel(
                value,
                nextChannel?.model || nextChannel?.models?.[0] || "",
              );
            }}
            options={channelOptions}
            placeholder="选择渠道"
            ariaLabel="选择 LLM 渠道"
          />
        )}
        <Select
          variant="toolbar"
          menuPlacement="top"
          className="min-w-[6.5rem] shrink-0"
          value={selectedModel}
          onChange={(value) => persistModel(selectedProvider, value)}
          options={
            modelOptions.length
              ? modelOptions
              : [{ value: "", label: "无模型", disabled: true }]
          }
          disabled={busy || modelOptions.length === 0}
          placeholder="无模型"
          title={
            selectedModel
              ? `${selectedChannel?.label || selectedProvider} · ${selectedModel}`
              : "没有已配置并可用的 LLM 模型"
          }
          ariaLabel="选择 LLM 模型"
        />
        <div className="min-w-0 flex-1" aria-hidden />
        <button
          type="button"
          disabled={!canGenerate}
          onClick={() => void generate()}
          title={busy ? "生成中" : "生成文本"}
          aria-label={busy ? "生成中" : "生成文本"}
          className="flex size-9 shrink-0 items-center justify-center rounded-full bg-foreground text-background transition hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-35"
        >
          {busy ? (
            <Loader2 className="size-4 animate-spin" />
          ) : (
            <ArrowUp className="size-4" strokeWidth={2.2} />
          )}
        </button>
      </div>
      {error && (
        <p className="px-3 pb-2.5 text-[10px] text-destructive">{error}</p>
      )}
      {draft && (
        <div className="border-t border-border px-3 py-2.5">
          <p className="mb-1 text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
            预览结果
          </p>
          <p className="max-h-28 overflow-y-auto whitespace-pre-wrap text-[11px] leading-relaxed text-foreground/80">
            {draft}
          </p>
        </div>
      )}
    </aside>
  );
}

const MODE_LABELS: Record<string, string> = {
  first_frame: "首帧",
  last_frame: "尾帧",
  reference: "参考生视频",
};
const DEFAULT_VIDEO_MODES: SelectOption[] = [
  { value: "first_frame", label: "首帧" },
  { value: "last_frame", label: "尾帧" },
  { value: "reference", label: "参考生视频" },
];

const RES_LABELS: Record<string, string> = {
  "480p": "480p",
  "720p": "720p",
  "1080p": "1080p",
  "1440p": "2K",
  "2160p": "4K",
  "512P": "512P",
  "720P": "720P",
  "768P": "768P",
  "1080P": "1080P",
  "4K": "4K",
};

const TTS_PROVIDERS: SelectOption[] = [{ value: "tencent", label: "腾讯云" }];
const TTS_VOICES: SelectOption[] = [
  { value: "101001", label: "智瑜" },
  { value: "101002", label: "智聆" },
  { value: "101003", label: "智美" },
  { value: "101004", label: "智云" },
  { value: "101005", label: "智莉" },
  { value: "101006", label: "智泽" },
  { value: "101007", label: "智萱" },
  { value: "101008", label: "智康" },
];
const PROCESSING_KINDS = new Set([
  "remove_background",
  "outpaint",
  "upscale",
  "inpaint",
]);

/** Human-facing quality tier; keep the exact pixel size in the request value. */
function imgResLabel(res: string): string {
  const match = /^(\d+)x(\d+)$/.exec(res);
  if (!match) return res;
  const width = Number(match[1]);
  const height = Number(match[2]);
  const pixels = width * height;
  const is1080p =
    (width === 1920 && height === 1080) ||
    (width === 1080 && height === 1920);
  if (is1080p) return "1080p";
  if (pixels >= 7_000_000 || Math.max(width, height) >= 3840) return "4K";
  if (pixels >= 3_000_000 || Math.max(width, height) >= 1920) return "2K";
  return "1K";
}

function imgShapeLabel(res: string): string {
  const match = /^(\d+)x(\d+)$/.exec(res);
  if (!match) return "";
  const width = Number(match[1]);
  const height = Number(match[2]);
  if (width === height) return "方图";
  return height > width ? "竖屏" : "横屏";
}

/** Compact editor-style config panel anchored under a free node. */
export function FreeNodeInspector({
  node,
  imageModels = [],
  videoModels = [],
  imageChannels = [],
  videoChannels = [],
  processingChannels = [],
  ugcTemplates = [],
  ugcSlots,
  upstreamReferences = [],
  x,
  y,
  width = 520,
  anchorX,
  onChange,
  onAddReferences,
  onPreview,
  onRemoveReference,
  onRun,
  onClose,
}: {
  node: CanvasP0Node;
  imageModels?: ModelOption[];
  videoModels?: ModelOption[];
  imageChannels?: ChannelOption[];
  videoChannels?: ChannelOption[];
  processingChannels?: ProcessingChannelOption[];
  /** Path B: UGC prompt presets for gen_video */
  ugcTemplates?: TemplateItem[];
  ugcSlots?: UgcPresetSlots;
  upstreamReferences?: FreeNodeReference[];
  x: number;
  y: number;
  width?: number;
  /** Horizontal arrow position inside the panel when viewport clamping shifts it. */
  anchorX?: number;
  onChange: (patch: Partial<FreeNode>) => void;
  onAddReferences?: (files: File[]) => Promise<string[]>;
  onPreview?: (reference: ReferenceStackItem) => void;
  onRemoveReference?: (reference: ReferenceStackItem) => void;
  onRun: (id: string, patch?: Partial<FreeNode>) => void;
  onClose: () => void;
}) {
  const referenceInputRef = useRef<HTMLInputElement>(null);
  const [referenceUploading, setReferenceUploading] = useState(false);
  const [referenceError, setReferenceError] = useState<string | null>(null);
  const [specOpen, setSpecOpen] = useState(false);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [ugcOpen, setUgcOpen] = useState(false);
  const [ugcPresetId, setUgcPresetId] = useState("");

  useEffect(() => {
    setUgcPresetId("");
    setUgcOpen(false);
  }, [node.id]);

  useEffect(() => {
    if (!ugcOpen) return;
    const onDown = (event: PointerEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest("[data-ugc-style-menu]")) return;
      setUgcOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setUgcOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [ugcOpen]);

  useEffect(() => {
    if (!specOpen) return;
    const onDown = (event: PointerEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest("[data-spec-menu]")) return;
      setSpecOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setSpecOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [specOpen]);

  useEffect(() => {
    if (!cameraOpen) return;
    const onDown = (event: PointerEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest("[data-camera-menu]")) return;
      setCameraOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setCameraOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [cameraOpen]);

  const ugcPresets = ugcTemplates.filter((t) =>
    Boolean(t.master_prompt_en?.trim()),
  );
  const selectedUgc = ugcPresets.find((t) => t.id === ugcPresetId);

  function applyUgcPreset(templateId: string) {
    // Optional: empty id = no preset (does not wipe existing prompt)
    setUgcPresetId(templateId);
    setUgcOpen(false);
    if (!templateId) return;
    const tmpl = ugcTemplates.find((t) => t.id === templateId);
    const master = tmpl?.master_prompt_en?.trim();
    if (!tmpl || !master) return;
    const prompt = fillUgcMasterPrompt(master, {
      productName: ugcSlots?.productName,
      painPoint: ugcSlots?.painPoint,
      mainBenefit: ugcSlots?.mainBenefit,
    });
    onChange({
      prompt,
      aspectRatio: "9:16",
      ...(node.title === "生视频" || !node.title.trim()
        ? { title: tmpl.label || "生视频" }
        : {}),
    });
  }

  const models =
    node.kind === "gen_image"
      ? imageModels
      : node.kind === "gen_video"
        ? videoModels
        : [];
  const channels =
    node.kind === "gen_image"
      ? imageChannels
      : node.kind === "gen_video"
        ? videoChannels
        : [];
  const isProcessingNode = PROCESSING_KINDS.has(node.kind);
  const currentProcessingProvider = node.provider || "local";
  const effectiveProcessingChannels: ProcessingChannelOption[] =
    processingChannels.length > 0
      ? processingChannels
      : [
          {
            id: "local",
            label: "本地处理",
            capabilities: [...PROCESSING_KINDS],
            configured: true,
            available: true,
          },
          {
            id: "runninghub",
            label: "RunningHub",
            capabilities: [],
            configured: false,
            available: false,
          },
        ];
  const selectedProcessingChannel = effectiveProcessingChannels.find(
    (channel) => channel.id === currentProcessingProvider,
  );
  const processingProviderUnavailable =
    isProcessingNode &&
    currentProcessingProvider !== "local" &&
    (!selectedProcessingChannel?.available ||
      !selectedProcessingChannel.capabilities?.includes(node.kind));
  const processingProviderOptions: SelectOption[] =
    effectiveProcessingChannels.map((channel) => {
      const disabled =
        channel.id !== "local" &&
        (!channel.available || !channel.capabilities?.includes(node.kind));
      return {
        value: channel.id,
        label: disabled ? `${channel.label} · 未配置` : channel.label,
        disabled,
      };
    });
  const currentProvider =
    node.modelProvider ||
    models.find((model) => model.id === node.model)?.provider ||
    channels[0]?.id ||
    "";
  const channelModels = models.filter(
    (model) =>
      !model.provider || !currentProvider || model.provider === currentProvider,
  );
  const channelLabels = new Map(
    channels.map((channel) => [channel.id, channel.label]),
  );
  const modelChoiceOptions = models.map((model) => ({
    value: `${model.provider || currentProvider}::${model.id}`,
    label: `${channelLabels.get(model.provider || currentProvider) || model.provider || "默认渠道"} / ${model.label || model.id}`,
    model,
  }));
  const currentModel =
    channelModels.find((model) => model.id === node.model) ??
    channelModels[0] ??
    undefined;
  const resolutions = currentModel?.resolutions ?? [];
  const configurableImageRatios =
    node.kind === "gen_image" ? imageAspectRatios(currentModel) : [];
  const configurableVideoRatios =
    node.kind === "gen_video" ? videoAspectRatios(currentModel) : [];
  const availableVideoDurations =
    node.kind === "gen_video"
      ? videoDurationOptions(currentModel, node.videoResolution)
      : [];
  const availableVideoResolutions =
    node.kind === "gen_video"
      ? videoResolutionOptions(currentModel, node.durationSec)
      : [];
  const modes =
    node.kind === "gen_video"
      ? currentModel?.modes?.length
        ? currentModel.modes
        : DEFAULT_VIDEO_MODES.map((option) => option.value)
      : [];
  const modelValue = modelChoiceOptions.some(
    (option) =>
      option.model.id === node.model &&
      (option.model.provider || currentProvider) === currentProvider,
  )
    ? `${currentProvider}::${node.model}`
    : "";

  const supportsReferences =
    (node.kind === "gen_image" || node.kind === "gen_video") &&
    currentModel?.supports_reference_images === true;
  const maxReferences = supportsReferences
    ? Math.max(
        1,
        currentModel?.max_reference_images ??
          (node.kind === "gen_image" ? 4 : 1),
      )
    : 0;
  const uploadedReferences = node.referenceUris ?? [];
  const referenceCount =
    upstreamReferences.filter((reference) => Boolean(reference.url)).length +
    uploadedReferences.length;
  /** 图N backing: uploaded node references first, then upstream / project ones. */
  const pickerReferences = [
    ...uploadedReferences.map((uri, index) => ({
      id: `ref:${index}:${uri}`,
      label: `参考图 ${index + 1}`,
      url: mediaUriUrl(uri),
    })),
    ...upstreamReferences
      .filter((reference) => reference.url)
      .map((reference) => ({
        id: reference.id,
        label: reference.label,
        url: reference.url!,
      })),
  ];
  const referenceStackItems: ReferenceStackItem[] = [
    ...uploadedReferences.map((uri, index) => ({
      id: `uploaded:${uri}`,
      label: `额外参考图 ${index + 1}`,
      source: uri,
      url: mediaUriUrl(uri),
      removable: true,
    })),
    ...upstreamReferences.map((reference) => ({
      id: reference.id,
      label: reference.label,
      source: reference.source,
      url: reference.url || "",
      pending: reference.pending || !reference.url,
      // Upstream references are removable too: removing one means removing
      // this node's input connection, not deleting the upstream node itself.
      removable: Boolean(reference.removable),
    })),
  ];
  // A wired image node is an input dependency before it is an actual
  // reference. Keep the connection/count state, but do not render a fake
  // loading thumbnail in the downstream inspector until media exists.
  const visibleReferenceStackItems = referenceStackItems.filter(
    (reference) => Boolean(reference.url) && !reference.pending,
  );
  const promptRef = useRef<PromptEditorHandle>(null);
  const usableReferenceCount =
    upstreamReferences.filter((reference) => Boolean(reference.url)).length +
    uploadedReferences.length;
  const canAddReference =
    supportsReferences &&
    Boolean(onAddReferences) &&
    referenceCount < maxReferences &&
    !referenceUploading;
  const [atPickerOpen, setAtPickerOpen] = useState(false);

  const imageResolutionOptions: SelectOption[] = [];
  {
    const seen = new Set<string>();
    for (const resolution of resolutions) {
      const label = imgResLabel(resolution);
      if (seen.has(label)) continue;
      seen.add(label);
      imageResolutionOptions.push({
        value: resolution,
        // Several aspect variants can share one quality tier; retain the
        // orientation so those options remain distinguishable without
        // exposing raw provider dimensions in the UI.
        label: `${label}${imgShapeLabel(resolution) ? ` · ${imgShapeLabel(resolution)}` : ""}`,
      });
    }
  }

  const specSummary =
    node.kind === "gen_video"
      ? [
          configurableVideoRatios.length
            ? node.aspectRatio || configurableVideoRatios[0]
            : "比例跟随参考图",
          RES_LABELS[node.videoResolution || ""] ||
            node.videoResolution ||
            "分辨率",
          `${node.durationSec ?? 10}s`,
        ].join(" / ")
      : node.kind === "gen_image"
        ? [
            node.aspectRatio || configurableImageRatios[0] || "9:16",
            node.imageSize ? imgResLabel(node.imageSize) : "分辨率",
          ].join(" / ")
        : "";
  const aspectRatios =
    node.kind === "gen_video" ? configurableVideoRatios : configurableImageRatios;
  const aspectRatioGridClass =
    aspectRatios.length >= 8
      ? "grid-cols-4"
      : aspectRatios.length >= 6
        ? "grid-cols-6"
        : aspectRatios.length === 5
          ? "grid-cols-5"
          : "grid-cols-3";
  const cameraControl = {
    ...DEFAULT_CAMERA_CONTROL,
    ...(node.cameraControl || {}),
  };
  const missingVideoReference =
    node.kind === "gen_video" &&
    supportsReferences &&
    usableReferenceCount === 0;

  const variantCount = Math.max(1, Math.min(8, node.variantCount || 1));
  const variantItems: ReferenceStackItem[] = (node.variants || []).map(
    (variant: FreeNodeVariant, index) => ({
      id: variant.id,
      label:
        variant.id === node.selectedVariantId
          ? `主${node.kind === "gen_video" ? "视频" : "图"}`
          : `候选 ${index + 1}`,
      url:
        variant.previewUrl ||
        (variant.outputUri ? mediaUriUrl(String(variant.outputUri)) : ""),
      removable: false,
    }),
  );

  async function addReferences(files: File[]) {
    if (!onAddReferences || !files.length) return;
    const slots = Math.max(0, maxReferences - referenceCount);
    const selected = files
      .filter((file) => file.type.startsWith("image/"))
      .slice(0, slots);
    if (!selected.length) return;
    setReferenceUploading(true);
    setReferenceError(null);
    try {
      const uris = await onAddReferences(selected);
      if (uris.length) {
        onChange({
          referenceUris: [...new Set([...uploadedReferences, ...uris])].slice(
            0,
            uploadedReferences.length + slots,
          ),
        });
      }
    } catch (error) {
      const detail =
        error instanceof Error ? error.message : "参考图上传失败，请重试";
      setReferenceError(detail);
      message.error(detail);
    } finally {
      setReferenceUploading(false);
      if (referenceInputRef.current) referenceInputRef.current.value = "";
    }
  }

  const specPanel =
    (node.kind === "gen_image" || node.kind === "gen_video") && specOpen ? (
      <div
        data-spec-menu
        role="dialog"
        aria-label="生成参数"
        className="absolute bottom-full left-0 z-50 mb-2 w-[min(22rem,calc(100vw-2rem))] rounded-xl border border-border bg-card p-3 text-card-foreground shadow-2xl shadow-black/35"
      >
        <div className="mb-3 flex justify-end">
          <button
            type="button"
            className="rounded-md p-1 text-muted-foreground transition hover:bg-muted hover:text-foreground"
            onClick={() => setSpecOpen(false)}
            aria-label="关闭生成参数"
          >
            <X className="size-3.5" />
          </button>
        </div>
        <div className="space-y-4">
          {(node.kind === "gen_image" || configurableVideoRatios.length > 0) && (
            <section className="min-w-0">
              <div className="mb-2 flex items-center justify-between">
                <span className="text-[10px] font-medium text-foreground/85">
                  比例
                </span>
                <span className="text-[9px] text-muted-foreground/70">
                  选择画面构图
                </span>
              </div>
              <div
                role="radiogroup"
                aria-label="画面比例"
                className={cn(
                  "grid gap-1.5 rounded-xl bg-muted/75 p-1.5",
                  aspectRatioGridClass,
                )}
              >
                {aspectRatios.map((ratio) => {
                  const selected =
                    (node.aspectRatio ||
                      (node.kind === "gen_video"
                        ? configurableVideoRatios[0]
                        : configurableImageRatios[0] || "9:16")) === ratio;
                  return (
                    <button
                      key={ratio}
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      onClick={() => onChange({ aspectRatio: ratio })}
                      className={cn(
                        "flex min-h-14 min-w-0 flex-col items-center justify-center gap-1 rounded-lg px-1 py-1 text-[9px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-muted",
                        selected
                          ? "bg-accent text-foreground shadow-sm ring-1 ring-inset ring-primary/45"
                          : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
                      )}
                    >
                      <span aria-hidden className="flex h-5 w-8 items-center justify-center">
                        <span
                          className={cn(
                            "block max-h-5 max-w-8 border-2 border-current opacity-90",
                            ratio === "21:9"
                              ? "h-2 w-8 rounded-[2px]"
                              : ratio === "16:9"
                                ? "h-3.5 w-6 rounded-[2px]"
                                : ratio === "4:3"
                                  ? "h-4 w-5 rounded-[2px]"
                                  : ratio === "1:1"
                                    ? "size-5 rounded-[2px]"
                                    : ratio === "3:4"
                                      ? "h-5 w-3.5 rounded-[2px]"
                                      : "h-5 w-2.5 rounded-[2px]",
                          )}
                        />
                      </span>
                      <span className="max-w-full truncate whitespace-nowrap">
                        {aspectRatioLabel(ratio)}
                      </span>
                    </button>
                  );
                })}
              </div>
            </section>
          )}
          {node.kind === "gen_image" && resolutions.length > 0 && (
            <section className="min-w-0">
              <span className="mb-2 block text-[10px] font-medium text-foreground/85">
                分辨率
              </span>
              <div
                role="radiogroup"
                aria-label="图片分辨率"
                className="flex rounded-xl bg-muted/75 p-1.5"
              >
                {imageResolutionOptions.map((option) => {
                  const selected = option.value === node.imageSize;
                  return (
                    <button
                      key={option.value}
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      onClick={() => onChange({ imageSize: option.value })}
                      className={cn(
                        "min-h-9 min-w-0 flex-1 rounded-lg px-2 py-2 text-[10px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-muted",
                        selected
                          ? "bg-accent text-foreground shadow-sm ring-1 ring-inset ring-primary/45"
                          : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
                      )}
                    >
                      <span className="block truncate">{option.label}</span>
                    </button>
                  );
                })}
              </div>
            </section>
          )}
          {node.kind === "gen_video" && (
            <>
              <section className="min-w-0">
                <span className="mb-2 block text-[10px] font-medium text-foreground/85">
                  分辨率
                </span>
                <div
                  role="radiogroup"
                  aria-label="视频分辨率"
                  className="flex rounded-xl bg-muted/75 p-1.5"
                >
                  {availableVideoResolutions.map((resolution) => {
                    const selected =
                      (node.videoResolution || availableVideoResolutions[0]) ===
                      resolution;
                    return (
                      <button
                        key={resolution}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        onClick={() =>
                          onChange(
                            preferredVideoParameters(currentModel, {
                              ...node,
                              videoResolution: resolution,
                            }),
                          )
                        }
                        className={cn(
                          "min-h-9 min-w-0 flex-1 rounded-lg px-2 py-2 text-[10px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-muted",
                          selected
                            ? "bg-accent text-foreground shadow-sm ring-1 ring-inset ring-primary/45"
                            : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
                        )}
                      >
                        {RES_LABELS[resolution] ?? resolution}
                      </button>
                    );
                  })}
                </div>
              </section>
              <label className="min-w-0">
                <span className="mb-1 block text-[9px] text-muted-foreground">
                  时长
                </span>
                <Select
                  value={String(
                    availableVideoDurations.includes(node.durationSec || -1)
                      ? node.durationSec
                      : availableVideoDurations[0],
                  )}
                  onChange={(value) =>
                    onChange(
                      preferredVideoParameters(currentModel, {
                        ...node,
                        durationSec: Number(value),
                      }),
                    )
                  }
                  options={availableVideoDurations.map((duration) => ({
                    value: String(duration),
                    label: `${duration} 秒`,
                  }))}
                  ariaLabel="视频时长"
                />
              </label>
            </>
          )}
        </div>
      </div>
    ) : null;

  const cameraPanel =
    (node.kind === "gen_image" || node.kind === "gen_video") && cameraOpen ? (
      <div
        data-camera-menu
        role="dialog"
        aria-label="镜头控制"
        className="absolute bottom-full left-0 z-50 mb-2 w-[min(22rem,calc(100vw-2rem))] rounded-xl border border-border bg-card p-3 text-card-foreground shadow-2xl shadow-black/35"
      >
        <div className="mb-3 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium text-foreground">镜头控制</p>
            <p className="mt-0.5 text-[9px] text-muted-foreground">
              调整视角、俯仰与镜头距离
            </p>
          </div>
          <button
            type="button"
            className="rounded-md p-1 text-muted-foreground transition hover:bg-muted hover:text-foreground"
            onClick={() => setCameraOpen(false)}
            aria-label="关闭镜头控制"
          >
            <X className="size-3.5" />
          </button>
        </div>
        <div className="mb-2 flex items-center justify-between">
          <span className="text-[10px] font-medium text-foreground/85">预设</span>
          <button
            type="button"
            className="text-[9px] text-muted-foreground transition hover:text-foreground"
            onClick={() => onChange({ cameraControl: { ...DEFAULT_CAMERA_CONTROL } })}
          >
            重置
          </button>
        </div>
        <div className="grid grid-cols-3 gap-1">
          {CAMERA_PRESETS.map((preset) => {
            const active =
              cameraControl.preset === preset.id &&
              cameraControl.horizontalAngle === preset.horizontalAngle &&
              cameraControl.verticalAngle === preset.verticalAngle &&
              cameraControl.distance === preset.distance;
            return (
              <button
                key={preset.id}
                type="button"
                className={cn(
                  "rounded-md border px-1.5 py-1.5 text-[9px] transition",
                  active
                    ? "border-primary/45 bg-primary/10 text-foreground"
                    : "border-border bg-muted text-muted-foreground hover:border-primary/30 hover:text-foreground",
                )}
                onClick={() =>
                  onChange({
                    cameraControl: {
                      horizontalAngle: preset.horizontalAngle,
                      verticalAngle: preset.verticalAngle,
                      distance: preset.distance,
                      preset: preset.id,
                    },
                  })
                }
              >
                {preset.label}
              </button>
            );
          })}
        </div>
        <div className="mt-2.5 space-y-2">
          {(
            [
              ["水平角度", "horizontalAngle", -180, 180, 1, "°"],
              ["垂直角度", "verticalAngle", -60, 60, 1, "°"],
              ["镜头距离", "distance", 0.1, 1, 0.05, ""],
            ] as const
          ).map(([label, key, min, max, step, suffix]) => (
            <label key={key} className="block">
              <span className="mb-1 flex items-center justify-between text-[9px] text-muted-foreground">
                <span>{label}</span>
                <span className="tabular-nums text-foreground/80">
                  {cameraControl[key].toFixed(key === "distance" ? 2 : 0)}
                  {suffix}
                </span>
              </span>
              <input
                type="range"
                min={min}
                max={max}
                step={step}
                value={cameraControl[key]}
                onChange={(event) =>
                  onChange({
                    cameraControl: {
                      ...cameraControl,
                      [key]: Number(event.target.value),
                      preset: undefined,
                    },
                  })
                }
                className="h-1.5 w-full cursor-pointer accent-[var(--primary)]"
                aria-label={label}
              />
            </label>
          ))}
        </div>
        <p className="mt-2 text-[9px] leading-snug text-muted-foreground/70">
          {cameraControl.horizontalAngle === 0
            ? "正面"
            : cameraControl.horizontalAngle > 0
              ? "右侧"
              : "左侧"}{" "}
          · {cameraControl.verticalAngle > 8
            ? "俯拍"
            : cameraControl.verticalAngle < -8
              ? "仰拍"
              : "平视"}{" "}
          · {cameraControl.distance < 0.35
            ? "特写"
            : cameraControl.distance < 0.7
              ? "中近景"
              : "中远景"}
        </p>
      </div>
    ) : null;

  const requiresCopy = ["text", "tts", "subtitle"].includes(node.kind);
  const copyValue =
    node.kind === "text" || node.kind === "subtitle"
      ? node.content ?? node.prompt
      : node.prompt;
  const runDisabled =
    (requiresCopy && !copyValue.trim()) ||
    node.status === "running" ||
    node.locked ||
    missingVideoReference ||
    processingProviderUnavailable;
  const isProfessionalNode = [
    "media_qa",
    "variant_experiment",
    "publish_video",
  ].includes(node.kind);
  const runActionLabel = isProfessionalNode ? "运行专业节点" : "发送生成请求";

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (document.querySelector('[aria-modal="true"]')) return;
      onClose();
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [onClose]);

  return (
    <aside
      data-free-inspector
      role="dialog"
      aria-label={`${node.title} 配置`}
      onPointerDown={(event) => event.stopPropagation()}
      onClick={(event) => event.stopPropagation()}
      onWheel={(event) => event.stopPropagation()}
      style={{ left: x, top: y, width }}
      className="glass-deep absolute z-40 rounded-lg border border-border shadow-2xl shadow-black/40"
    >
      <div
        style={{ left: anchorX ?? width / 2 }}
        className="pointer-events-none absolute -top-1.5 size-3 -translate-x-1/2 rotate-45 border-l border-t border-border bg-card"
        aria-hidden
      />

      <fieldset
        disabled={node.locked}
        className={cn(node.locked && "opacity-65")}
      >

      <div className="min-h-0">
        {(node.kind === "gen_image" || node.kind === "gen_video") && (
          <div className="border-b border-border px-3 py-2">
            {variantItems.length > 0 && (
              <div>
                <div className="mb-1 flex items-center justify-between">
                  <span className="text-[9px] font-medium text-foreground/75">
                    候选结果
                  </span>
                  <span className="text-[9px] text-muted-foreground">
                    点击候选设为主{node.kind === "gen_video" ? "视频" : "图"}
                  </span>
                </div>
                <div className="flex items-center gap-2 overflow-x-auto pb-1">
                  {variantItems.map((variant) => {
                    const selected = variant.id === node.selectedVariantId;
                    return (
                      <button
                        key={variant.id}
                        type="button"
                        className={cn(
                          "group relative size-12 shrink-0 overflow-hidden rounded-md border bg-muted transition",
                          selected
                            ? "border-primary ring-1 ring-primary/60"
                            : "border-border hover:border-primary/45",
                        )}
                        onClick={() => onChange({ selectedVariantId: variant.id })}
                        title={selected ? "当前主图" : "设为主图"}
                        aria-label={selected ? "当前主图" : "设为主图"}
                      >
                        {variant.url ? (
                          node.kind === "gen_video" ? (
                            <video src={variant.url} muted preload="metadata" className="size-full object-cover" />
                          ) : (
                            <img src={variant.url} alt={variant.label} className="size-full object-cover" />
                          )
                        ) : (
                          <span className="flex size-full items-center justify-center text-[9px] text-muted-foreground">待生成</span>
                        )}
                        {selected && (
                          <span className="absolute right-0.5 top-0.5 flex size-4 items-center justify-center rounded-full bg-primary text-primary-foreground">
                            <Check className="size-2.5" />
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
        {supportsReferences && (
          <div className="flex min-h-11 items-start gap-2 overflow-visible px-3 pt-2 pb-1">
            <input
              ref={referenceInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              multiple
              className="sr-only"
              onChange={(event) =>
                void addReferences(Array.from(event.target.files ?? []))
              }
            />
            <button
              type="button"
              disabled={!canAddReference}
              className="flex size-12 shrink-0 flex-col items-center justify-center gap-0.5 rounded-lg border border-border bg-muted text-[9px] text-muted-foreground transition hover:border-primary/35 hover:bg-primary/[0.06] hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-55"
              onClick={() => referenceInputRef.current?.click()}
              title={`添加参考图，最多 ${maxReferences} 张`}
              aria-label={`添加参考图，最多 ${maxReferences} 张`}
            >
              {referenceUploading ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <ImagePlus className="size-3.5 text-primary" />
              )}
              {referenceCount > 0 && (
                <span className="text-[8px] tabular-nums text-foreground/65">
                  {referenceCount}/{maxReferences}
                </span>
              )}
            </button>

            <ReferenceStack
              references={visibleReferenceStackItems}
              onPreview={onPreview}
              onRemove={(reference) => {
                if (
                  !reference.source ||
                  !uploadedReferences.includes(reference.source)
                ) {
                  onRemoveReference?.(reference);
                  return;
                }
                onChange({
                  referenceUris: uploadedReferences.filter(
                    (referenceUri) => referenceUri !== reference.source,
                  ),
                });
              }}
            />
          </div>
        )}

        {referenceError && (
          <p className="px-3 pt-1 text-[9px] leading-snug text-destructive">
            {referenceError}
          </p>
        )}

        <div className="relative">
          {node.kind === "gen_image" || node.kind === "gen_video" ? (
            <PromptEditor
              ref={promptRef}
              value={node.prompt}
              references={pickerReferences}
              onChange={(next) => onChange({ prompt: next })}
              onAtTrigger={() => setAtPickerOpen(true)}
              onAtClear={() => setAtPickerOpen(false)}
              onKeyDown={(event) => {
                if (event.key === "Escape") setAtPickerOpen(false);
              }}
              placeholder="描述你想生成的画面内容，@引用素材"
              className="min-h-24 text-[13px] leading-relaxed"
            />
          ) : ["text", "tts", "subtitle"].includes(
              node.kind,
            ) ? (
            <div className="space-y-2">
              <AutoTextarea
                value={
                  node.kind === "text" || node.kind === "subtitle"
                    ? node.content ?? node.prompt
                    : node.prompt
                }
                onChange={(event) =>
                  onChange(
                    node.kind === "text" || node.kind === "subtitle"
                      ? { content: event.target.value, prompt: event.target.value }
                      : { prompt: event.target.value },
                  )
                }
                placeholder={
                  node.kind === "subtitle"
                    ? "每行一条字幕，运行后生成 SRT…"
                    : node.kind === "text"
                      ? "输入文本内容…"
                      : "输入配音文案…"
                }
                minRows={3}
                maxRows={7}
                className="min-h-24 resize-none rounded-none border-0 bg-transparent px-4 py-3 text-[13px] leading-relaxed shadow-none focus-visible:ring-0"
              />
            </div>
          ) : [
              "media_qa",
              "variant_experiment",
              "publish_video",
            ].includes(node.kind) ? (
            <div className="min-h-24 px-4 py-3 text-[11px] leading-relaxed text-muted-foreground">
              {node.content ? (
                <pre className="line-clamp-6 whitespace-pre-wrap font-sans text-[10px] text-foreground/70">
                  {node.content}
                </pre>
              ) : node.kind === "media_qa" ? (
                "连接一个视频。质检会读取真实时长、画幅、编码和音轨。"
              ) : node.kind === "variant_experiment" ? (
                "连接至少两个真实视频候选；没有真实指标时只建立实验，不虚构胜出项。"
              ) : (
                "连接一个视频及其已通过的媒体质检，生成项目内可下载交付。"
              )}
            </div>
          ) : !isProcessingNode ? (
            <div className="min-h-24 px-4 py-3 text-[11px] leading-relaxed text-muted-foreground">
              {node.kind === "bgm"
                  ? "连接一个音频节点，将其标记为背景音乐后接入时间线。"
                  : "连接上游素材后运行此节点。"}
            </div>
          ) : null}
          {atPickerOpen && (
            <>
              <div
                className="fixed inset-0 z-40"
                onClick={() => setAtPickerOpen(false)}
              />
              <div
                className="absolute left-3 right-3 top-2 z-50 max-h-44 overflow-y-auto rounded-lg border border-border bg-popover text-popover-foreground p-1.5 shadow-2xl shadow-black/45 backdrop-blur-xl"
                onMouseDown={(event) => event.preventDefault()}
              >
                {pickerReferences.length === 0 ? (
                  <p className="px-2 py-3 text-center text-[10px] text-muted-foreground">
                    暂无参考图：请先点击「参考」上传图片，或连接上游生图节点
                  </p>
                ) : (
                  <div className="flex flex-col gap-1">
                    {pickerReferences.map((reference, index) => (
                      <button
                        key={reference.id}
                        type="button"
                        onClick={() => {
                          promptRef.current?.insertReference(
                            index + 1,
                            reference.url,
                          );
                          setAtPickerOpen(false);
                        }}
                        className="group flex w-full items-center gap-2 rounded-md border border-border bg-muted p-1.5 text-left transition hover:border-primary/50"
                        title={`在文本中插入「图${index + 1}」`}
                      >
                        <span className="block size-10 shrink-0 overflow-hidden rounded-md bg-muted">
                          <img
                            src={reference.url}
                            alt={reference.label}
                            loading="lazy"
                            className="size-full object-cover transition duration-300 group-hover:scale-105"
                          />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[10px] leading-tight text-foreground/90">
                            {reference.label}
                          </span>
                          <span className="mt-0.5 block text-[9px] leading-tight text-muted-foreground">
                            图{index + 1}
                          </span>
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
        {processingProviderUnavailable && (
          <p
            role="alert"
            className="border-t border-border px-4 py-2 text-[10px] leading-snug text-warning"
          >
            RunningHub 尚未配置此处理工作流，请切换到本地处理或前往渠道设置完成配置。
          </p>
        )}
      </div>

      {node.kind !== "task" && (
        <footer className="relative flex min-h-12 items-center gap-1.5 border-t border-white/[0.07] px-2.5 py-2">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1">
            {(node.kind === "gen_image" || node.kind === "gen_video") && (
              <Select
                value={modelValue}
                onChange={(value) => {
                  const selected = modelChoiceOptions.find(
                    (option) => option.value === value,
                  )?.model;
                  const selectedProvider = selected?.provider || currentProvider;
                  onChange({
                    model: selected?.id || node.model,
                    modelProvider: selectedProvider,
                    ...(selected?.provider
                      ? { modelProvider: selected.provider }
                      : {}),
                    ...(node.kind === "gen_video"
                      ? preferredVideoParameters(selected, node)
                      : preferredImageParameters(selected, node)),
                  });
                }}
                options={modelChoiceOptions}
                placeholder="选择渠道 / 模型"
                className="w-44 shrink-0"
                ariaLabel="生成渠道与模型"
                variant="toolbar"
              />
            )}

            {node.kind === "gen_video" && (
              <Select
                value={
                  modes.includes(node.videoMode || "")
                    ? node.videoMode
                    : "first_frame"
                }
                onChange={(value) => onChange({ videoMode: value })}
                options={modes.map((mode) => ({
                  value: mode,
                  label: MODE_LABELS[mode] ?? mode,
                }))}
                placeholder="生图模式"
                className="w-20 shrink-0"
                ariaLabel="生视频模式"
                variant="toolbar"
              />
            )}

            {node.kind === "gen_video" && ugcPresets.length > 0 && (
              <div className="relative min-w-0" data-ugc-style-menu>
                <button
                  type="button"
                  className={cn(
                    "flex h-8 max-w-40 items-center gap-1.5 rounded-lg px-2 text-[11px] transition hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
                    ugcOpen && "bg-accent",
                    selectedUgc
                      ? "text-foreground/85"
                      : "text-muted-foreground",
                  )}
                  onClick={() => {
                    setSpecOpen(false);
                    setUgcOpen((open) => !open);
                  }}
                  aria-expanded={ugcOpen}
                  aria-haspopup="listbox"
                  title={
                    selectedUgc
                      ? `UGC 风格：${selectedUgc.label}${selectedUgc.best_use ? ` · ${selectedUgc.best_use}` : ""}`
                      : "UGC 风格（可选）"
                  }
                >
                  <Sparkles className="size-3.5 shrink-0 text-muted-foreground" />
                  <span className="truncate">
                    {selectedUgc?.label || "风格"}
                  </span>
                  <ChevronDown
                    className={cn(
                      "size-3 shrink-0 text-muted-foreground transition-transform",
                      ugcOpen && "rotate-180",
                    )}
                  />
                </button>
                {ugcOpen && (
                  <div
                    role="listbox"
                    aria-label="UGC 风格"
                    className="absolute bottom-full left-0 z-50 mb-2 w-56 max-h-64 overflow-y-auto rounded-lg border border-border bg-popover text-popover-foreground p-1.5 shadow-2xl shadow-black/45 backdrop-blur-xl"
                    onPointerDown={(event) => event.stopPropagation()}
                  >
                    <button
                      type="button"
                      role="option"
                      aria-selected={!ugcPresetId}
                      className={cn(
                        "flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left transition hover:bg-accent hover:text-accent-foreground",
                        !ugcPresetId && "bg-muted",
                      )}
                      onClick={() => applyUgcPreset("")}
                    >
                      <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md bg-accent text-muted-foreground">
                        <X className="size-3" />
                      </span>
                      <span className="min-w-0">
                        <span className="block text-[11px] text-foreground/90">
                          不使用
                        </span>
                        <span className="mt-0.5 block text-[9px] leading-snug text-muted-foreground">
                          保持当前提示词
                        </span>
                      </span>
                    </button>
                    <div className="my-1 h-px bg-border" />
                    {ugcPresets.map((tmpl) => (
                      <button
                        key={tmpl.id}
                        type="button"
                        role="option"
                        aria-selected={ugcPresetId === tmpl.id}
                        title={tmpl.best_use || tmpl.label}
                        className={cn(
                          "flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left transition hover:bg-accent hover:text-accent-foreground",
                          ugcPresetId === tmpl.id && "bg-primary/10",
                        )}
                        onClick={() => applyUgcPreset(tmpl.id)}
                      >
                        <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md bg-primary/12 text-primary">
                          <Sparkles className="size-3" />
                        </span>
                        <span className="min-w-0">
                          <span className="block truncate text-[11px] text-foreground/90">
                            {tmpl.label}
                          </span>
                          {tmpl.best_use && (
                            <span className="mt-0.5 block line-clamp-2 text-[9px] leading-snug text-muted-foreground">
                              {tmpl.best_use}
                            </span>
                          )}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {node.kind === "tts" && (
              <>
                <Select
                  value={node.provider || "tencent"}
                  onChange={(value) => onChange({ provider: value })}
                  options={TTS_PROVIDERS}
                  className="w-24 shrink-0"
                  ariaLabel="渠道商"
                  variant="toolbar"
                />
                <Select
                  value={node.voice || ""}
                  onChange={(value) => onChange({ voice: value })}
                  options={TTS_VOICES}
                  placeholder="选择音色"
                  className="w-24 shrink-0"
                  ariaLabel="音色"
                  variant="toolbar"
                />
              </>
            )}

            {node.kind === "media_qa" && (
              <>
                <Select
                  value={
                    node.operationConfig?.expected_aspect_ratio ?? "9:16"
                  }
                  onChange={(value) =>
                    onChange({
                      operationConfig: {
                        ...node.operationConfig,
                        expected_aspect_ratio: value,
                      },
                    })
                  }
                  options={[
                    { value: "9:16", label: "9:16" },
                    { value: "16:9", label: "16:9" },
                    { value: "1:1", label: "1:1" },
                  ]}
                  className="w-20 shrink-0"
                  ariaLabel="质检目标画幅"
                  variant="toolbar"
                />
                <Select
                  value={
                    node.operationConfig?.require_audio ? "required" : "optional"
                  }
                  onChange={(value) =>
                    onChange({
                      operationConfig: {
                        ...node.operationConfig,
                        require_audio: value === "required",
                      },
                    })
                  }
                  options={[
                    { value: "optional", label: "音轨可选" },
                    { value: "required", label: "必须有音轨" },
                  ]}
                  className="w-24 shrink-0"
                  ariaLabel="音轨要求"
                  variant="toolbar"
                />
                <Select
                  value={String(
                    node.operationConfig?.min_duration_sec ?? 4,
                  )}
                  onChange={(value) => {
                    const minimum = Number(value)
                    const maximum = Math.max(
                      minimum,
                      Number(node.operationConfig?.max_duration_sec ?? 60),
                    )
                    onChange({
                      operationConfig: {
                        ...node.operationConfig,
                        min_duration_sec: minimum,
                        max_duration_sec: maximum,
                      },
                    })
                  }}
                  options={[1, 4, 8, 15].map((value) => ({
                    value: String(value),
                    label: `≥ ${value}s`,
                  }))}
                  className="w-20 shrink-0"
                  ariaLabel="最短时长"
                  variant="toolbar"
                />
                <Select
                  value={String(
                    node.operationConfig?.max_duration_sec ?? 60,
                  )}
                  onChange={(value) => {
                    const maximum = Number(value)
                    const minimum = Math.min(
                      maximum,
                      Number(node.operationConfig?.min_duration_sec ?? 4),
                    )
                    onChange({
                      operationConfig: {
                        ...node.operationConfig,
                        min_duration_sec: minimum,
                        max_duration_sec: maximum,
                      },
                    })
                  }}
                  options={[15, 30, 60, 120].map((value) => ({
                    value: String(value),
                    label: `≤ ${value}s`,
                  }))}
                  className="w-20 shrink-0"
                  ariaLabel="最长时长"
                  variant="toolbar"
                />
              </>
            )}

            {node.kind === "variant_experiment" && (
              <>
                <Select
                  value={
                    node.operationConfig?.objective_metric ?? "conversion_rate"
                  }
                  onChange={(value) =>
                    onChange({
                      operationConfig: {
                        ...node.operationConfig,
                        objective_metric: value,
                      },
                    })
                  }
                  options={[
                    { value: "conversion_rate", label: "转化率" },
                    { value: "click_through_rate", label: "点击率" },
                    { value: "completion_rate", label: "完播率" },
                  ]}
                  className="w-24 shrink-0"
                  ariaLabel="实验目标指标"
                  variant="toolbar"
                />
                <Select
                  value={node.operationConfig?.direction ?? "maximize"}
                  onChange={(value) =>
                    onChange({
                      operationConfig: {
                        ...node.operationConfig,
                        direction: value as "maximize" | "minimize",
                      },
                    })
                  }
                  options={[
                    { value: "maximize", label: "越高越好" },
                    { value: "minimize", label: "越低越好" },
                  ]}
                  className="w-24 shrink-0"
                  ariaLabel="实验指标方向"
                  variant="toolbar"
                />
              </>
            )}

            {node.kind === "publish_video" && (
              <Select
                value={node.operationConfig?.target ?? "project_download"}
                onChange={() => undefined}
                options={[
                  { value: "project_download", label: "项目内下载" },
                ]}
                className="w-28 shrink-0"
                ariaLabel="发布目标"
                variant="toolbar"
              />
            )}

            {isProcessingNode && (
              <Select
                value={currentProcessingProvider}
                onChange={(value) => onChange({ provider: value })}
                options={processingProviderOptions}
                className="w-28 shrink-0"
                ariaLabel="素材处理渠道"
                title={
                  processingProviderUnavailable
                    ? "当前 RunningHub 工作流不可用"
                    : "素材处理渠道"
                }
                variant="toolbar"
              />
            )}

            {node.kind === "bgm" && (
              <Select
                value={String(node.operationConfig?.bgm_volume ?? 0.2)}
                onChange={(value) =>
                  onChange({
                    operationConfig: {
                      ...node.operationConfig,
                      bgm_volume: Number(value),
                    },
                  })
                }
                options={[
                  { value: "0.1", label: "BGM 10%" },
                  { value: "0.2", label: "BGM 20%" },
                  { value: "0.35", label: "BGM 35%" },
                  { value: "0.5", label: "BGM 50%" },
                ]}
                className="w-24 shrink-0"
                ariaLabel="背景音乐音量"
                variant="toolbar"
              />
            )}

            {node.kind === "upscale" && (
              <Select
                value={String(node.operationConfig?.scale_factor ?? 2)}
                onChange={(value) =>
                  onChange({
                    operationConfig: {
                      ...node.operationConfig,
                      scale_factor: Number(value) as 2 | 4,
                    },
                  })
                }
                options={[
                  { value: "2", label: "放大 2×" },
                  { value: "4", label: "放大 4×" },
                ]}
                className="w-24 shrink-0"
                ariaLabel="超分倍率"
                variant="toolbar"
              />
            )}

            {node.kind === "outpaint" && (
              <>
                <Select
                  value={String(node.operationConfig?.expand_pixels ?? 256)}
                  onChange={(value) =>
                    onChange({
                      operationConfig: {
                        ...node.operationConfig,
                        expand_pixels: Number(value),
                      },
                    })
                  }
                  options={[128, 256, 512, 1024].map((value) => ({
                    value: String(value),
                    label: `四周 ${value}px`,
                  }))}
                  className="w-28 shrink-0"
                  ariaLabel="扩图像素"
                  variant="toolbar"
                />
                {currentProcessingProvider === "local" && (
                  <Select
                    value={node.operationConfig?.fill_mode ?? "blur"}
                    onChange={(value) =>
                      onChange({
                        operationConfig: {
                          ...node.operationConfig,
                          fill_mode: value as "blur" | "transparent",
                        },
                      })
                    }
                    options={[
                      { value: "blur", label: "模糊扩边" },
                      { value: "transparent", label: "透明扩边" },
                    ]}
                    className="w-24 shrink-0"
                    ariaLabel="扩图填充方式"
                    variant="toolbar"
                  />
                )}
              </>
            )}

            {node.kind === "remove_background" &&
              currentProcessingProvider === "local" && (
              <Select
                value={String(node.operationConfig?.background_threshold ?? 36)}
                onChange={(value) =>
                  onChange({
                    operationConfig: {
                      ...node.operationConfig,
                      background_threshold: Number(value),
                    },
                  })
                }
                options={[
                  { value: "24", label: "精细边缘" },
                  { value: "36", label: "标准抠图" },
                  { value: "56", label: "强力去底" },
                ]}
                className="w-24 shrink-0"
                ariaLabel="抠图强度"
                variant="toolbar"
              />
            )}

            {node.kind === "inpaint" &&
              currentProcessingProvider === "local" && (
              <Select
                value={String(node.operationConfig?.repair_radius ?? 24)}
                onChange={(value) =>
                  onChange({
                    operationConfig: {
                      ...node.operationConfig,
                      repair_radius: Number(value),
                    },
                  })
                }
                options={[12, 24, 48, 72].map((value) => ({
                  value: String(value),
                  label: `修复半径 ${value}`,
                }))}
                className="w-28 shrink-0"
                ariaLabel="局部重绘半径"
                variant="toolbar"
              />
            )}

            {isProcessingNode &&
              currentProcessingProvider === "runninghub" &&
              node.kind === "inpaint" && (
                <span className="inline-flex h-8 items-center gap-1.5 px-2 text-[10px] text-muted-foreground">
                  <Sparkles className="size-3.5 text-primary/75" />
                  Alpha 遮罩
                </span>
              )}

            {(node.kind === "gen_image" || node.kind === "gen_video") && (
              <div className="relative min-w-0" data-spec-menu>
                <button
                  type="button"
                  className={cn(
                    "flex h-8 max-w-56 items-center gap-1.5 rounded-lg border border-border bg-white/[0.045] px-2.5 text-[11px] text-foreground/85 transition hover:bg-white/[0.08] hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
                    specOpen && "border-primary/40 bg-accent",
                  )}
                  onClick={() => {
                    setUgcOpen(false);
                    setCameraOpen(false);
                    setSpecOpen((open) => !open);
                  }}
                  aria-expanded={specOpen}
                  title="更多参数"
                >
                  {node.kind === "gen_video" ? (
                    <Film className="size-3.5 shrink-0 text-muted-foreground" />
                  ) : (
                    <Image className="size-3.5 shrink-0 text-muted-foreground" />
                  )}
                  <span className="truncate">{specSummary}</span>
                  <ChevronDown
                    className={cn(
                      "size-3 shrink-0 text-muted-foreground transition-transform",
                      specOpen && "rotate-180",
                    )}
                  />
                </button>
                {specPanel}
              </div>
            )}

            {(node.kind === "gen_image" || node.kind === "gen_video") && (
              <div className="relative min-w-0" data-camera-menu>
                <button
                  type="button"
                  className={cn(
                    "flex h-8 items-center gap-1.5 rounded-lg border border-border px-2 text-[11px] text-muted-foreground transition hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
                    cameraOpen && "border-primary/40 bg-accent text-accent-foreground",
                  )}
                  onClick={() => {
                    setUgcOpen(false);
                    setSpecOpen(false);
                    setCameraOpen((open) => !open);
                  }}
                  aria-expanded={cameraOpen}
                  title="镜头控制"
                >
                  <Camera className="size-3.5 shrink-0" />
                  <span>镜头</span>
                  <ChevronDown
                    className={cn(
                      "size-3 shrink-0 transition-transform",
                      cameraOpen && "rotate-180",
                    )}
                  />
                </button>
                {cameraPanel}
              </div>
            )}

            {(node.kind === "gen_image" || node.kind === "gen_video") && (
              <>
                <Select
                  value={String(variantCount)}
                  onChange={(value) => onChange({ variantCount: Number(value) })}
                  options={[1, 2, 3, 4, 6, 8].map((count) => ({
                    value: String(count),
                    label: `${count}${node.kind === "gen_video" ? "条" : "张"}`,
                  }))}
                  className="w-16 shrink-0"
                  ariaLabel="输出数量"
                  variant="toolbar"
                />
              </>
            )}
          </div>

          <div className="ml-auto flex shrink-0 items-center gap-1.5">
              {(missingVideoReference ||
                processingProviderUnavailable ||
                node.status === "running") && (
                <span className="max-w-20 truncate text-[9px] text-muted-foreground">
                  {missingVideoReference
                    ? "需要参考图"
                    : processingProviderUnavailable
                      ? "渠道未配置"
                      : "生成中…"}
                </span>
              )}
              <Button
                type="button"
                size="icon"
                className="size-9 shrink-0 rounded-lg"
                disabled={runDisabled}
                onClick={() => onRun(node.id)}
                aria-label={node.status === "running" ? "运行中" : runActionLabel}
                title={
                  missingVideoReference
                    ? "请连接上游生图或添加参考图"
                    : processingProviderUnavailable
                      ? "RunningHub 尚未配置此处理工作流"
                    : node.status === "running"
                      ? "运行中"
                      : runActionLabel
                }
              >
                {node.status === "running" ? (
                  <DotMatrixLoader size={4} />
                ) : (
                  <Play className="size-4" />
                )}
              </Button>
          </div>
        </footer>
      )}
      </fieldset>
    </aside>
  );
}
