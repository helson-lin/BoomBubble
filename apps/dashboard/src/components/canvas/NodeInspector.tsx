import { useEffect, useMemo, useState } from "react"
import { Sparkles, Trash2, X } from "lucide-react"

import { DotMatrixLoader } from "@/components/ui/dot-matrix-loader"
import { Select } from "@/components/ui/select"

import { AutoTextarea } from "@/components/ui/auto-textarea"
import { Button } from "@/components/ui/button"
import { ReferenceStack } from "@/components/ui/reference-stack"
import {
  artifactContentUrl,
  isPreviewableMedia,
  type ArtifactOut,
  type TaskSummary,
} from "@/lib/api"
import { cn } from "@/lib/utils"
import type { NodeVisualStatus } from "./PipelineNode"

export type ModelOption = {
  id: string
  label: string
  best_for?: string
}

/** Codex-style image strip + prompt — room for multi-ref strip */
export const INSPECTOR_W = 480
export const INSPECTOR_GAP = 12

function withCurrent(options: ModelOption[], current: string): ModelOption[] {
  if (!current) return options
  if (options.some((o) => o.id === current)) return options
  return [{ id: current, label: current }, ...options]
}

type PromptShot = {
  id: string
  label: string
  prompt: string
}

function collectImagePrompts(
  task: TaskSummary | null | undefined,
  artifacts: ArtifactOut[],
): PromptShot[] {
  const out: PromptShot[] = []
  const seen = new Set<string>()

  const images = (task?.output?.images as Array<Record<string, unknown>>) || []
  for (const img of images) {
    const id = String(img.shot_id || img.primary_ref || out.length)
    const prompt = String(img.prompt || "").trim()
    if (!prompt || seen.has(id)) continue
    seen.add(id)
    out.push({ id, label: String(img.shot_id || id), prompt })
  }

  for (const a of artifacts) {
    if (isPreviewableMedia(a) !== "image") continue
    const prev = (a.metadata?.preview || {}) as Record<string, unknown>
    const prompt = String(prev.prompt || "").trim()
    const id = String(prev.shot_id || a.id)
    if (!prompt || seen.has(id)) continue
    seen.add(id)
    out.push({ id, label: String(prev.shot_id || "图"), prompt })
  }
  return out
}

function collectVideoPrompts(
  task: TaskSummary | null | undefined,
  artifacts: ArtifactOut[],
): PromptShot[] {
  const out: PromptShot[] = []
  const seen = new Set<string>()

  const push = (id: string, label: string, prompt: string) => {
    const p = prompt.trim()
    if (!p) return
    const key = `${id}:${p.slice(0, 32)}`
    if (seen.has(key)) return
    seen.add(key)
    out.push({ id, label, prompt: p })
  }

  const clips = (task?.output?.clips as Array<Record<string, unknown>>) || []
  for (const c of clips) {
    const id = String(c.shot_id || c.index || out.length)
    push(id, String(c.shot_id || `clip${out.length + 1}`), String(c.prompt || ""))
  }

  const timeline = task?.output?.timeline as
    | { clips?: Array<Record<string, unknown>> }
    | undefined
  for (const c of timeline?.clips || []) {
    const id = String(c.shot_id || c.index || out.length)
    push(id, String(c.shot_id || `clip${out.length + 1}`), String(c.prompt || ""))
  }

  for (const a of artifacts) {
    if (isPreviewableMedia(a) !== "video") continue
    const prev = (a.metadata?.preview || {}) as Record<string, unknown>
    const id = String(prev.shot_id || a.id)
    push(id, String(prev.shot_id || "视频"), String(prev.prompt || ""))
  }
  return out
}

/**
 * Reference images for the strip only — never final generated results.
 * - video panel: shot frames from process_assets (i2v inputs)
 * - image panel: user product refs only (generated shots live on the node card)
 */
function collectRefImages(
  jobId: string | undefined,
  artifacts: ArtifactOut[],
  mode: "image" | "video",
): { id: string; url: string; label: string }[] {
  if (!jobId) return []
  const out: { id: string; url: string; label: string }[] = []
  const seen = new Set<string>()

  for (const a of artifacts) {
    if (isPreviewableMedia(a) !== "image") continue
    if (seen.has(a.id)) continue
    const prev = (a.metadata?.preview || {}) as Record<string, unknown>
    const kind = String(prev.kind || "")
    const summary = String(
      (a.metadata as { summary?: string })?.summary || "",
    )

    if (mode === "image") {
      // Only product uploads / multi-angle refs — not generated frames
      const isUserRef =
        kind === "user_ref" ||
        summary.includes("用户原图") ||
        summary.includes("多角度参考")
      if (!isUserRef) continue
    } else {
      // Video: prefer generated shot frames as i2v refs; skip pure user_ref dumps if we have shots
      // Keep all still images that aren't clearly final-only covers without shot_id? Include shot frames.
      // Exclude nothing much except we never show video files here.
      void kind
    }

    seen.add(a.id)
    out.push({
      id: a.id,
      url: artifactContentUrl(jobId, a.id),
      label: String(prev.shot_id || prev.label || a.artifact_type || "ref"),
    })
  }

  // Video: if only user refs and no shot frames, still show user refs as fallback
  if (mode === "video" && out.length === 0) {
    for (const a of artifacts) {
      if (isPreviewableMedia(a) !== "image") continue
      if (seen.has(a.id)) continue
      seen.add(a.id)
      const prev = (a.metadata?.preview || {}) as Record<string, unknown>
      out.push({
        id: a.id,
        url: artifactContentUrl(jobId, a.id),
        label: String(prev.shot_id || prev.label || "ref"),
      })
    }
  }

  // Prefer shot frames over user_ref when both exist for video
  if (mode === "video") {
    const shots = out.filter((x) => /^s\d+/i.test(x.label) || x.label.startsWith("s"))
    if (shots.length) return shots
  }

  return out
}

/**
 * Codex-desktop style: reference images on top, prompt + generate below.
 * Generated results are shown on the Agent node card only — not here.
 */
function MediaComposePanel({
  kind,
  refImages,
  modelSelect,
  prompt,
  onPromptChange,
  canGenerate,
  regenerating,
  onGenerate,
  error,
  onPreviewReference,
}: {
  kind: "image" | "video"
  refImages: { id: string; url: string; label: string }[]
  modelSelect?: React.ReactNode
  prompt: string
  onPromptChange: (v: string) => void
  canGenerate: boolean
  regenerating: boolean
  onGenerate: () => void
  error?: string | null
  onPreviewReference?: (url: string, label: string) => void
}) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Reference strip only */}
      <div className="shrink-0 border-b border-white/6 px-2 pb-2 pt-1.5">
        {refImages.length > 0 ? (
          <ReferenceStack
            references={refImages.map((img) => ({
              id: img.id,
              url: img.url,
              label: img.label,
            }))}
            onPreview={(reference) =>
              onPreviewReference?.(reference.url, reference.label)
            }
          />
        ) : (
          <div className="flex h-16 items-center justify-center rounded-lg border border-dashed border-white/10 text-[10px] text-muted-foreground">
            暂无参考图
          </div>
        )}
      </div>

      {/* Prompt */}
      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-3">
        <AutoTextarea
          value={prompt}
          onChange={(e) => onPromptChange(e.target.value)}
          minRows={5}
          maxRows={16}
          placeholder={
            kind === "video"
              ? "描述镜头运动、画面与口播…"
              : "描述主体、构图、光线与风格…"
          }
          className={cn(
            "min-h-36 w-full rounded-lg border border-white/10 bg-black/25 px-3 py-2.5",
            "text-[13px] leading-relaxed text-foreground",
            "placeholder:text-muted-foreground/70",
          )}
        />

        {error && (
          <p className="rounded-md bg-red-500/10 px-2 py-1 text-[11px] text-red-400">
            {error}
          </p>
        )}
      </div>

      {/* Sticky generate */}
      <div className="flex shrink-0 items-center gap-2 border-t border-white/6 p-3">
        {modelSelect && <div className="min-w-0 flex-1">{modelSelect}</div>}
        <Button
          type="button"
          className="h-10 shrink-0 gap-1.5 rounded-lg px-4 text-xs font-medium"
          disabled={!canGenerate || regenerating || !prompt.trim()}
          onClick={onGenerate}
        >
          {regenerating ? (
            <DotMatrixLoader size={3.5} />
          ) : (
            <Sparkles className="size-3.5" />
          )}
          {regenerating ? "生成中…" : kind === "video" ? "生成视频" : "生成图片"}
        </Button>
      </div>
    </div>
  )
}

export function NodeInspector({
  title,
  status,
  task,
  jobId,
  artifacts,
  /** All job artifacts — used for video panel ref images */
  allArtifacts,
  nodeId,
  imageModel,
  videoModel,
  imageModels = [],
  videoModels = [],
  onImageModelChange,
  onVideoModelChange,
  onRegenerate,
  regenerating = false,
  onDeleteNode,
  onPreviewReference,
  onClose,
  x,
  y,
  width = INSPECTOR_W,
}: {
  title: string
  status: NodeVisualStatus
  task?: TaskSummary | null
  jobId?: string
  artifacts: ArtifactOut[]
  allArtifacts?: ArtifactOut[]
  nodeId?: string | null
  imageModel?: string
  videoModel?: string
  imageModels?: ModelOption[]
  videoModels?: ModelOption[]
  onImageModelChange?: (id: string) => void
  onVideoModelChange?: (id: string) => void
  onRegenerate?: (payload: {
    kind: "image" | "video"
    image_prompt?: string
    image_prompts?: Record<string, string>
    video_prompt?: string
    video_prompts?: Record<string, string>
  }) => void
  regenerating?: boolean
  onDeleteNode?: () => void
  onPreviewReference?: (url: string, label: string) => void
  onClose: () => void
  x: number
  y: number
  width?: number
}) {
  const deleteButton = onDeleteNode ? (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      className="size-6 shrink-0 text-muted-foreground hover:text-red-400"
      onClick={onDeleteNode}
      title="删除节点"
      aria-label="删除节点"
    >
      <Trash2 className="size-3.5" />
    </Button>
  ) : null

  const pool = allArtifacts?.length ? allArtifacts : artifacts

  const isImageNode = nodeId === "process_assets"
  const isVideoNode = nodeId === "compose_video" || nodeId === "output"
  const isComposePanel = isImageNode || isVideoNode

  const imgOpts = withCurrent(imageModels, imageModel || "")
  const vidOpts = withCurrent(videoModels, videoModel || "")

  // Image prompts may live on process_assets task output even when viewing video node
  const imageShots = useMemo(
    () => collectImagePrompts(task, pool),
    [task, pool],
  )
  const videoShots = useMemo(
    () => collectVideoPrompts(task, pool),
    [task, pool],
  )

  const refImages = useMemo(
    () =>
      collectRefImages(jobId, pool, isVideoNode ? "video" : "image"),
    [jobId, pool, isVideoNode],
  )

  // Single prompt draft (Codex-style)
  const [prompt, setPrompt] = useState("")

  useEffect(() => {
    if (isVideoNode) {
      // Prefer first seedance clip prompt; join uniques if short
      const texts = videoShots.map((s) => s.prompt).filter(Boolean)
      const unique = [...new Set(texts)]
      setPrompt(unique[0] || texts[0] || "")
      return
    }
    if (isImageNode) {
      const texts = imageShots.map((s) => s.prompt).filter(Boolean)
      setPrompt(texts[0] || "")
    }
  }, [isImageNode, isVideoNode, imageShots, videoShots])

  function handleGenerate() {
    if (!onRegenerate) return
    const p = prompt.trim()
    if (!p) return
    if (isImageNode) {
      const image_prompts: Record<string, string> = {}
      if (imageShots.length) {
        for (const s of imageShots) image_prompts[s.id] = p
      } else {
        image_prompts.s1 = p
      }
      onRegenerate({ kind: "image", image_prompt: p, image_prompts })
      return
    }
    if (isVideoNode) {
      const video_prompts: Record<string, string> = {}
      if (videoShots.length) {
        for (const s of videoShots) video_prompts[s.id] = p
      } else {
        video_prompts.s1 = p
      }
      onRegenerate({ kind: "video", video_prompt: p, video_prompts })
    }
  }

  const modelSelect =
    isImageNode && onImageModelChange ? (
      <Select
        value={imageModel || imgOpts[0]?.id || ""}
        onChange={(v) => onImageModelChange(v)}
        options={imgOpts.map((m) => ({ value: m.id, label: m.label }))}
        ariaLabel="图片模型"
      />
    ) : isVideoNode && onVideoModelChange ? (
      <Select
        value={videoModel || vidOpts[0]?.id || ""}
        onChange={(v) => onVideoModelChange(v)}
        options={vidOpts.map((m) => ({ value: m.id, label: m.label }))}
        ariaLabel="视频模型"
      />
    ) : null

  // Non-media nodes: keep minimal status panel
  if (!isComposePanel) {
    return (
      <aside
        data-node-inspector
        role="dialog"
        aria-label={title}
        onPointerDown={(e) => e.stopPropagation()}
        onClick={(e) => e.stopPropagation()}
        onWheel={(e) => e.stopPropagation()}
        style={{ left: x, top: y, width }}
        className={cn(
        "glass-deep absolute z-40 flex max-h-[min(280px,50vh)] flex-col overflow-hidden rounded-lg",
          "border border-white/12 shadow-2xl shadow-black/40",
        )}
      >
        <div
          className="pointer-events-none absolute -top-1.5 left-1/2 size-3 -translate-x-1/2 rotate-45 border-l border-t border-white/12 bg-[var(--glass-deep,oklch(0.16_0.02_260))]"
          aria-hidden
        />
        <div className="flex h-7 items-center justify-between border-b border-white/6 px-2">
          <span className="text-[10px] text-muted-foreground">{status}</span>
          <div className="flex items-center gap-0.5">
            {deleteButton}
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="size-6"
              onClick={onClose}
            >
              <X className="size-3.5" />
            </Button>
          </div>
        </div>
        <div className="space-y-2 p-2">
          {task?.error && (
            <p className="text-[11px] text-red-400">{task.error}</p>
          )}
          {task?.message && (
            <p className="text-[11px] text-muted-foreground">{task.message}</p>
          )}
          {!task?.message && !task?.error && (
            <p className="text-[11px] text-muted-foreground">—</p>
          )}
        </div>
      </aside>
    )
  }

  const panelW = Math.max(width, INSPECTOR_W)

  return (
    <aside
      data-node-inspector
      role="dialog"
      aria-label={title}
      onPointerDown={(e) => e.stopPropagation()}
      onClick={(e) => e.stopPropagation()}
      onWheel={(e) => e.stopPropagation()}
      style={{ left: x, top: y, width: panelW }}
      className={cn(
        "glass-deep absolute z-40 flex max-h-[min(560px,78vh)] w-full flex-col overflow-visible rounded-lg",
        "border border-white/12 shadow-2xl shadow-black/40",
      )}
    >
      <div
        className="pointer-events-none absolute -top-1.5 left-1/2 size-3 -translate-x-1/2 rotate-45 border-l border-t border-white/12 bg-[var(--glass-deep,oklch(0.16_0.02_260))]"
        aria-hidden
      />

      {/* Chrome */}
      <div className="flex h-10 shrink-0 items-center justify-between gap-2 border-b border-white/6 px-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary/15 text-primary">
            <Sparkles className="size-3.5" />
          </span>
          <span className="truncate text-[12px] font-semibold text-foreground/90">
            {title} 配置
          </span>
          <span className="text-[10px] text-muted-foreground/70">{status}</span>
        </div>
        <div className="flex items-center gap-0.5">
          {deleteButton}
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-6 shrink-0 text-muted-foreground"
            onClick={onClose}
            aria-label="关闭"
          >
            <X className="size-3.5" />
          </Button>
        </div>
      </div>

      <MediaComposePanel
        kind={isVideoNode ? "video" : "image"}
        refImages={refImages}
        modelSelect={modelSelect}
        prompt={prompt}
        onPromptChange={setPrompt}
        canGenerate={Boolean(jobId && onRegenerate)}
        regenerating={regenerating}
        onGenerate={handleGenerate}
        error={task?.error}
        onPreviewReference={onPreviewReference}
      />
    </aside>
  )
}
