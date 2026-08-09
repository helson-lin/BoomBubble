import { useEffect, useRef, useState } from "react";
import {
  AudioLines,
  ChevronDown,
  FileText,
  Film,
  Image as ImageIcon,
  ImagePlus,
  Loader2,
  Lock,
  Play,
  Check,
  Sparkles,
  SlidersHorizontal,
  Scissors,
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
import { mediaUriUrl } from "@/lib/api";
import type { CanvasP0Node } from "@/lib/canvasP0";
import { message } from "@/lib/message";
import {
  ASPECT_OPTIONS,
  CAMERA_PRESETS,
  cameraSummary,
  DEFAULT_CAMERA_CONTROL,
  DURATION_OPTIONS,
  fillUgcMasterPrompt,
  type FreeNode,
  type FreeNodeVariant,
} from "@/lib/freeCanvas";
import type { TemplateItem } from "@/lib/api";
import { cn } from "@/lib/utils";

export type UgcPresetSlots = {
  productName?: string;
  painPoint?: string;
  mainBenefit?: string;
};

type ModelOption = {
  id: string;
  label?: string;
  provider?: string;
  resolutions?: string[];
  modes?: string[];
  supports_reference_images?: boolean;
  max_reference_images?: number;
};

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
  "720p": "1K",
  "1080p": "1080p",
  "1440p": "2K",
  "2160p": "4K",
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
  upstreamNodes = [],
  x,
  y,
  width = 520,
  anchorX,
  onChange,
  onAddReferences,
  onPreview,
  onRemoveReference,
  onOpenProfessionalEditor,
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
  upstreamNodes?: Array<
    Pick<
      FreeNode,
      | "id"
      | "kind"
      | "title"
      | "durationSec"
      | "previewUrl"
      | "remoteUrl"
      | "outputUri"
      | "variants"
      | "selectedVariantId"
    >
  >;
  x: number;
  y: number;
  width?: number;
  /** Horizontal arrow position inside the panel when viewport clamping shifts it. */
  anchorX?: number;
  onChange: (patch: Partial<FreeNode>) => void;
  onAddReferences?: (files: File[]) => Promise<string[]>;
  onPreview?: (reference: ReferenceStackItem) => void;
  onRemoveReference?: (reference: ReferenceStackItem) => void;
  onOpenProfessionalEditor?: () => void;
  onRun: (id: string) => void;
  onClose: () => void;
}) {
  const referenceInputRef = useRef<HTMLInputElement>(null);
  const [referenceUploading, setReferenceUploading] = useState(false);
  const [referenceError, setReferenceError] = useState<string | null>(null);
  const [specOpen, setSpecOpen] = useState(false);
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

  const icon =
    node.kind === "gen_image" ? (
      <ImageIcon className="size-3" />
    ) : node.kind === "gen_video" ? (
      <Film className="size-3" />
    ) : node.kind === "text" || node.kind === "subtitle" ? (
      <FileText className="size-3" />
    ) : node.kind === "timeline" ? (
      <Scissors className="size-3" />
    ) : ["remove_background", "outpaint", "upscale", "inpaint"].includes(
        node.kind,
      ) ? (
      <ImageIcon className="size-3" />
    ) : (
      <AudioLines className="size-3" />
    );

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
  const modelOptions =
    channelModels.length > 0
      ? channelModels
      : node.model
        ? [{ id: node.model, label: node.model }]
        : [];
  const currentModel =
    channelModels.find((model) => model.id === node.model) ??
    channelModels[0] ??
    undefined;
  const resolutions = currentModel?.resolutions ?? [];
  const modes =
    node.kind === "gen_video"
      ? currentModel?.modes?.length
        ? currentModel.modes
        : DEFAULT_VIDEO_MODES.map((option) => option.value)
      : [];
  const modelValue = modelOptions.some((model) => model.id === node.model)
    ? node.model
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
  const timelineVideos = upstreamNodes.filter((item) =>
    ["video_asset", "gen_video", "timeline"].includes(item.kind),
  );
  const orderedTimelineVideos = [
    ...(node.operationConfig?.clip_order || [])
      .map((id) => timelineVideos.find((item) => item.id === id))
      .filter((item): item is (typeof timelineVideos)[number] => Boolean(item)),
    ...timelineVideos.filter(
      (item) => !(node.operationConfig?.clip_order || []).includes(item.id),
    ),
  ];

  function moveTimelineClip(nodeId: string, delta: number) {
    const order = orderedTimelineVideos.map((item) => item.id);
    const index = order.indexOf(nodeId);
    const nextIndex = index + delta;
    if (index < 0 || nextIndex < 0 || nextIndex >= order.length) return;
    [order[index], order[nextIndex]] = [order[nextIndex], order[index]];
    onChange({
      operationConfig: { ...node.operationConfig, clip_order: order },
    });
  }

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
          node.aspectRatio || "9:16",
          RES_LABELS[node.videoResolution || ""] ||
            node.videoResolution ||
            "分辨率",
          `${node.durationSec ?? 10}s`,
        ].join(" · ") + ` · ${cameraSummary(node.cameraControl)}`
      : node.kind === "gen_image"
        ? [
            node.aspectRatio || "9:16",
            node.imageSize ? imgResLabel(node.imageSize) : "分辨率",
          ].join(" · ") + ` · ${cameraSummary(node.cameraControl)}`
        : "";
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
      <div className="absolute bottom-full left-0 z-50 mb-2 w-80 rounded-lg border border-white/12 bg-[oklch(0.15_0.012_280/0.98)] p-2.5 shadow-2xl shadow-black/45 backdrop-blur-xl">
        <div
          className={cn(
            "grid gap-2",
            node.kind === "gen_video" ? "grid-cols-3" : "grid-cols-2",
          )}
        >
          <label className="min-w-0">
            <span className="mb-1 block text-[9px] text-muted-foreground">
              比例
            </span>
            <Select
              value={node.aspectRatio || "9:16"}
              onChange={(value) => onChange({ aspectRatio: value })}
              options={ASPECT_OPTIONS.map((item) => ({
                value: item.id,
                label: item.label,
              }))}
              ariaLabel="画面比例"
            />
          </label>
          {node.kind === "gen_image" && resolutions.length > 0 && (
            <label className="min-w-0">
              <span className="mb-1 block text-[9px] text-muted-foreground">
                分辨率
              </span>
              <Select
                value={
                  resolutions.includes(node.imageSize || "")
                    ? node.imageSize
                    : ""
                }
                onChange={(value) => onChange({ imageSize: value })}
                options={imageResolutionOptions}
                placeholder="选择分辨率"
                ariaLabel="图片分辨率"
              />
            </label>
          )}
          {node.kind === "gen_video" && (
            <>
              <label className="min-w-0">
                <span className="mb-1 block text-[9px] text-muted-foreground">
                  分辨率
                </span>
                <Select
                  value={
                    resolutions.includes(node.videoResolution || "")
                      ? node.videoResolution
                      : ""
                  }
                  onChange={(value) => onChange({ videoResolution: value })}
                  options={resolutions.map((resolution) => ({
                    value: resolution,
                    label: RES_LABELS[resolution] ?? resolution,
                  }))}
                  placeholder="分辨率"
                  ariaLabel="视频分辨率"
                />
              </label>
              <label className="min-w-0">
                <span className="mb-1 block text-[9px] text-muted-foreground">
                  时长
                </span>
                <Select
                  value={String(node.durationSec ?? 10)}
                  onChange={(value) => onChange({ durationSec: Number(value) })}
                  options={DURATION_OPTIONS.map((duration) => ({
                    value: String(duration),
                    label: `${duration} 秒`,
                  }))}
                  ariaLabel="视频时长"
                />
              </label>
            </>
          )}
        </div>
        <div className="mt-3 border-t border-white/8 pt-2.5">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[10px] font-medium text-foreground/85">
              镜头控制
            </span>
            <button
              type="button"
              className="text-[9px] text-muted-foreground transition hover:text-foreground"
              onClick={() =>
                onChange({ cameraControl: { ...DEFAULT_CAMERA_CONTROL } })
              }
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
                      : "border-white/10 bg-white/[0.03] text-muted-foreground hover:border-white/20 hover:text-foreground",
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

  return (
    <aside
      data-free-inspector
      role="dialog"
      aria-label={`${node.title} 配置`}
      onPointerDown={(event) => event.stopPropagation()}
      onClick={(event) => event.stopPropagation()}
      onWheel={(event) => event.stopPropagation()}
      style={{ left: x, top: y, width }}
      className="glass-deep absolute z-40 rounded-lg border border-white/12 shadow-2xl shadow-black/40"
    >
      <div
        style={{ left: anchorX ?? width / 2 }}
        className="pointer-events-none absolute -top-1.5 size-3 -translate-x-1/2 rotate-45 border-l border-t border-white/12 bg-[var(--glass-deep,oklch(0.16_0.02_260))]"
        aria-hidden
      />

      <header className="flex h-9 items-center justify-between gap-2 border-b border-white/6 px-3">
        <span className="flex min-w-0 items-center gap-1.5 text-[11px] font-semibold">
          <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary/15 text-primary">
            {icon}
          </span>
          <span className="truncate">{node.title} 配置</span>
          {node.locked && (
            <span className="flex items-center gap-1 rounded-full bg-primary/12 px-1.5 py-0.5 text-[9px] font-normal text-primary">
              <Lock className="size-2.5" /> 已锁定
            </span>
          )}
        </span>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="size-7 shrink-0 text-muted-foreground"
          onClick={onClose}
          aria-label="关闭配置"
        >
          <X className="size-3.5" />
        </Button>
      </header>

      <fieldset
        disabled={node.locked}
        className={cn(node.locked && "opacity-65")}
      >

      {/* Custom node name — distinguish nodes by role / card label */}
      <div className="border-b border-white/6 px-3 py-2">
        <label className="mb-1 block text-[9px] text-muted-foreground">
          节点名称
        </label>
        <input
          type="text"
          value={node.title}
          onChange={(event) => onChange({ title: event.target.value })}
          placeholder="自定义名称（如角色名、镜头描述）"
          aria-label="节点名称"
          className="w-full rounded-md border border-white/10 bg-black/25 px-2 py-1 text-[11px] text-foreground outline-none transition placeholder:text-muted-foreground/60 focus:border-primary/50 focus:bg-black/40"
        />
      </div>

      <div className="min-h-0">
        {(node.kind === "gen_image" || node.kind === "gen_video") && (
          <div className="border-b border-white/6 px-3 py-2">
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
                          "group relative size-12 shrink-0 overflow-hidden rounded-md border bg-black/30 transition",
                          selected
                            ? "border-primary ring-1 ring-primary/60"
                            : "border-white/12 hover:border-primary/45",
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
        {node.kind === "timeline" && (
          <div className="border-b border-white/6 px-3 py-2">
            <div className="mb-1.5 flex items-center justify-between">
              <span className="text-[9px] font-medium text-foreground/75">
                时间线轨道
              </span>
              <span className="text-[9px] text-muted-foreground">
                {timelineVideos.length} 个视频片段
              </span>
            </div>
            {orderedTimelineVideos.length ? (
              <div className="space-y-1">
                {orderedTimelineVideos.map((item, index) => (
                  <div
                    key={item.id}
                    className="flex items-center gap-2 rounded-md border border-white/8 bg-black/20 px-2 py-1.5"
                  >
                    <span className="flex size-5 shrink-0 items-center justify-center rounded bg-primary/12 text-[9px] tabular-nums text-primary">
                      {index + 1}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-[10px] text-foreground/85">
                      {item.title}
                    </span>
                    <button
                      type="button"
                      disabled={index === 0}
                      onClick={() => moveTimelineClip(item.id, -1)}
                      className="size-5 text-[11px] text-muted-foreground disabled:opacity-25"
                      aria-label={`上移 ${item.title}`}
                    >
                      ↑
                    </button>
                    <button
                      type="button"
                      disabled={index === orderedTimelineVideos.length - 1}
                      onClick={() => moveTimelineClip(item.id, 1)}
                      className="size-5 text-[11px] text-muted-foreground disabled:opacity-25"
                      aria-label={`下移 ${item.title}`}
                    >
                      ↓
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="rounded-md border border-dashed border-white/10 px-2 py-2 text-[9px] text-muted-foreground">
                连接视频节点后，可在这里调整片段顺序。
              </p>
            )}
            <div className="mt-1.5 flex flex-wrap gap-1">
              {upstreamNodes
                .filter(
                  (item) =>
                    !["video_asset", "gen_video", "timeline"].includes(
                      item.kind,
                    ),
                )
                .map((item) => (
                  <span
                    key={item.id}
                    className="rounded-full bg-white/6 px-1.5 py-0.5 text-[8px] text-muted-foreground"
                  >
                    {item.kind === "subtitle"
                      ? "字幕"
                      : item.kind === "bgm"
                        ? "BGM"
                        : item.kind === "tts"
                          ? "配音"
                          : item.title}
                  </span>
                ))}
            </div>
            <button
              type="button"
              disabled={!orderedTimelineVideos.length}
              onClick={onOpenProfessionalEditor}
              className="mt-2 flex h-8 w-full items-center justify-center gap-1.5 rounded-lg border border-primary/22 bg-primary/8 text-[10px] font-medium text-primary transition hover:bg-primary/14 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Sparkles className="size-3" />
              打开 HyperFrames 专业剪辑
            </button>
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
              className="flex size-12 shrink-0 flex-col items-center justify-center gap-0.5 rounded-lg border border-white/10 bg-white/[0.04] text-[9px] text-muted-foreground transition hover:border-primary/35 hover:bg-primary/[0.06] hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-55"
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
          ) : ["text", "tts", "subtitle"].includes(node.kind) ? (
            <AutoTextarea
              value={
                node.kind === "text" || node.kind === "subtitle"
                  ? node.content ?? node.prompt
                  : node.prompt
              }
              onChange={(event) =>
                onChange(
                  node.kind === "text" || node.kind === "subtitle"
                    ? { content: event.target.value }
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
          ) : isProcessingNode && currentProcessingProvider === "runninghub" ? (
            <AutoTextarea
              value={node.prompt}
              onChange={(event) => onChange({ prompt: event.target.value })}
              placeholder="描述希望 RunningHub 如何处理这张图片…"
              minRows={3}
              maxRows={7}
              className="min-h-24 resize-none rounded-none border-0 bg-transparent px-4 py-3 text-[13px] leading-relaxed shadow-none focus-visible:ring-0"
            />
          ) : (
            <div className="min-h-24 px-4 py-3 text-[11px] leading-relaxed text-muted-foreground">
              {node.kind === "timeline"
                ? "连接一个或多个视频，可继续连接配音、BGM 和字幕。运行后生成 MP4 成片与可追溯时间线工程。"
                : node.kind === "bgm"
                  ? "连接一个音频节点，将其标记为背景音乐后接入时间线。"
                  : node.kind === "inpaint"
                    ? "依次连接原图与黑白遮罩图；白色区域会使用本地邻域修复。"
                    : node.kind === "remove_background"
                      ? "连接一张上游图片后执行本地背景移除。"
                      : "连接一张上游图片后使用本地处理。"}
            </div>
          )}
          {atPickerOpen && (
            <>
              <div
                className="fixed inset-0 z-40"
                onClick={() => setAtPickerOpen(false)}
              />
              <div
                className="absolute left-3 right-3 top-2 z-50 max-h-44 overflow-y-auto rounded-lg border border-white/12 bg-[oklch(0.15_0.012_280/0.98)] p-1.5 shadow-2xl shadow-black/45 backdrop-blur-xl"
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
                        className="group flex w-full items-center gap-2 rounded-md border border-white/10 bg-black/30 p-1.5 text-left transition hover:border-primary/50"
                        title={`在文本中插入「图${index + 1}」`}
                      >
                        <span className="block size-10 shrink-0 overflow-hidden rounded-md bg-black/40">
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
            className="border-t border-white/6 px-4 py-2 text-[10px] leading-snug text-warning"
          >
            RunningHub 尚未配置此处理工作流，请切换到本地处理或前往渠道设置完成配置。
          </p>
        )}
      </div>

      {node.kind !== "task" && (
        <footer className="relative flex min-h-12 items-center gap-1.5 border-t border-white/6 px-2 py-1.5">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1">
            {(node.kind === "gen_image" || node.kind === "gen_video") && (
              <Select
                value={currentProvider}
                onChange={(value) => {
                  const nextModels = models.filter(
                    (model) => !model.provider || model.provider === value,
                  );
                  onChange({
                    modelProvider: value,
                    model: nextModels[0]?.id || node.model,
                  });
                }}
                options={channels.map((channel) => ({
                  value: channel.id,
                  label: channel.label,
                }))}
                placeholder="选择渠道"
                className="w-28 shrink-0"
                ariaLabel="生媒体渠道"
                variant="toolbar"
              />
            )}

            {(node.kind === "gen_image" || node.kind === "gen_video") && (
              <Select
                value={modelValue}
                onChange={(value) => {
                  const selected = models.find((model) => model.id === value);
                  onChange({
                    model: value,
                    ...(selected?.provider
                      ? { modelProvider: selected.provider }
                      : {}),
                  });
                }}
                options={modelOptions.map((model) => ({
                  value: model.id,
                  label: model.label || model.id,
                }))}
                placeholder="选择模型"
                className="w-36 shrink-0"
                ariaLabel="生成模型"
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

            {(node.kind === "gen_image" || node.kind === "gen_video") && (
              <Select
                value={String(variantCount)}
                onChange={(value) => onChange({ variantCount: Number(value) })}
                options={[1, 2, 3, 4, 6, 8].map((count) => ({
                  value: String(count),
                  label: `${count} ${node.kind === "gen_video" ? "条" : "张"}`,
                }))}
                ariaLabel="抽卡数量"
                title="抽卡数量"
                variant="toolbar"
                className="w-20 shrink-0"
              />
            )}

            {node.kind === "gen_video" && ugcPresets.length > 0 && (
              <div className="relative min-w-0" data-ugc-style-menu>
                <button
                  type="button"
                  className={cn(
                    "flex h-8 max-w-40 items-center gap-1.5 rounded-lg px-2 text-[11px] transition hover:bg-white/[0.06] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
                    ugcOpen && "bg-white/[0.07]",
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
                    className="absolute bottom-full left-0 z-50 mb-2 w-56 max-h-64 overflow-y-auto rounded-lg border border-white/12 bg-[oklch(0.15_0.012_280/0.98)] p-1.5 shadow-2xl shadow-black/45 backdrop-blur-xl"
                    onPointerDown={(event) => event.stopPropagation()}
                  >
                    <button
                      type="button"
                      role="option"
                      aria-selected={!ugcPresetId}
                      className={cn(
                        "flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left transition hover:bg-white/[0.07]",
                        !ugcPresetId && "bg-white/[0.05]",
                      )}
                      onClick={() => applyUgcPreset("")}
                    >
                      <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md bg-white/[0.06] text-muted-foreground">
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
                    <div className="my-1 h-px bg-white/8" />
                    {ugcPresets.map((tmpl) => (
                      <button
                        key={tmpl.id}
                        type="button"
                        role="option"
                        aria-selected={ugcPresetId === tmpl.id}
                        title={tmpl.best_use || tmpl.label}
                        className={cn(
                          "flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left transition hover:bg-white/[0.07]",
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

            {(node.kind === "timeline" || node.kind === "bgm") && (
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
              <div className="relative min-w-0">
                <button
                  type="button"
                  className={cn(
                    "flex h-8 max-w-52 items-center gap-1.5 rounded-md px-2 text-[11px] text-foreground/85 transition hover:bg-white/[0.06] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
                    specOpen && "bg-white/[0.07]",
                  )}
                  onClick={() => {
                    setUgcOpen(false);
                    setSpecOpen((open) => !open);
                  }}
                  aria-expanded={specOpen}
                  title="画面规格"
                >
                  <SlidersHorizontal className="size-3.5 shrink-0 text-muted-foreground" />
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
                aria-label={node.status === "running" ? "运行中" : "发送生成请求"}
                title={
                  missingVideoReference
                    ? "请连接上游生图或添加参考图"
                    : processingProviderUnavailable
                      ? "RunningHub 尚未配置此处理工作流"
                    : node.status === "running"
                      ? "运行中"
                      : "发送生成请求"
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
