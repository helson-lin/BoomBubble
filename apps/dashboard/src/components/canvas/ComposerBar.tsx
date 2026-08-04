import { useEffect, useRef, useState } from "react"
import {
  Bot,
  ChevronDown,
  ChevronUp,
  ImagePlus,
  Loader2,
  Minus,
  Send,
  SlidersHorizontal,
  X,
} from "lucide-react"

import { AutoTextarea } from "@/components/ui/auto-textarea"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"

export type ComposerForm = {
  product_id: string
  product_name: string
  price: string
  category: string
  selling_points: string
  pain_points: string
  target_audience: string
  images: string
  platform: string
  style: string
  template_id: string
  hook_type: string
  image_model: string
  video_model: string
  duration_sec: string
  variant_count: string
  tts_enabled: boolean
  cta: string
  discount_text: string
}

export type TemplateOption = {
  id: string
  label: string
  best_use?: string
}

export type HookOption = {
  id: string
  zh?: string
}

export type ModelOption = {
  id: string
  label: string
  best_for?: string
}

const FALLBACK_IMAGE_MODELS: ModelOption[] = [
  { id: "doubao-seedream-5-0-lite-260128", label: "Seedream 5.0 Lite" },
  { id: "doubao-seedream-5-0-260128", label: "Seedream 5.0" },
  { id: "doubao-seedream-4-0-250828", label: "Seedream 4.0" },
]

const FALLBACK_VIDEO_MODELS: ModelOption[] = [
  { id: "doubao-seedance-2-0-mini-260615", label: "Seedance 2.0 Mini" },
  { id: "doubao-seedance-1-5-pro-251215", label: "Seedance 1.5 Pro" },
  { id: "doubao-seedance-1-0-pro-250528", label: "Seedance 1.0 Pro" },
]

const DOCK_KEY = "boombuble.composer.dock"

/** Shared control surface inside the glass dock (inputs / selects align). */
const field =
  "h-8 w-full rounded-md border border-input bg-black/25 px-2.5 text-xs shadow-none " +
  "placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring " +
  "disabled:cursor-not-allowed disabled:opacity-50"

const fieldSelect = cn(
  field,
  "cursor-pointer appearance-none bg-[length:12px] bg-[right_0.5rem_center] bg-no-repeat pr-7",
  // subtle chevron via CSS — works without extra icon dependency on select
  "[background-image:url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%23a8a8b3' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")]",
)

const fieldText =
  "w-full rounded-md border border-input bg-black/25 px-2.5 py-1.5 text-xs leading-snug shadow-none " +
  "placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring " +
  "disabled:cursor-not-allowed disabled:opacity-50"

const fieldLabel =
  "text-[10px] font-medium leading-none text-muted-foreground"

const iconBtn =
  "size-8 shrink-0 rounded-md border border-input bg-black/25 text-foreground " +
  "hover:bg-white/8 hover:text-foreground"

function withCurrent(
  options: ModelOption[],
  current: string,
  fallback: ModelOption[],
): ModelOption[] {
  const base = options.length ? options : fallback
  if (!current) return base
  if (base.some((o) => o.id === current)) return base
  return [{ id: current, label: current }, ...base]
}

function shortLabel(label: string, max = 14) {
  if (label.length <= max) return label
  return label.slice(0, max - 1) + "…"
}

function Field({
  label,
  children,
  className,
}: {
  label: string
  children: React.ReactNode
  className?: string
}) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)}>
      <Label className={fieldLabel}>{label}</Label>
      {children}
    </div>
  )
}

export function ComposerBar({
  form,
  onChange,
  onSend,
  onUpload,
  busy,
  uploading,
  error,
  templates = [],
  hooks = [],
  imageModels = [],
  videoModels = [],
  agentStatus,
  agentReply,
  agentQuestions = [],
  onDockOpenChange,
}: {
  form: ComposerForm
  onChange: <K extends keyof ComposerForm>(key: K, value: ComposerForm[K]) => void
  onSend: (message: string) => void
  onUpload: (files: FileList) => void
  busy: boolean
  uploading: boolean
  error: string | null
  templates?: TemplateOption[]
  hooks?: HookOption[]
  imageModels?: ModelOption[]
  videoModels?: ModelOption[]
  agentStatus?: string | null
  agentReply?: string | null
  agentQuestions?: string[]
  onDockOpenChange?: (open: boolean) => void
}) {
  const [open, setOpen] = useState(() => {
    try {
      const v = localStorage.getItem(DOCK_KEY)
      if (v === "0") return false
      if (v === "1") return true
    } catch {
      /* ignore */
    }
    return true
  })
  const [more, setMore] = useState(false)
  const [draft, setDraft] = useState("")
  const [messages, setMessages] = useState<
    { role: "assistant" | "user"; text: string }[]
  >([
    {
      role: "assistant",
      text: "你好，我是通用 Agent。告诉我你想完成什么即可；如果信息不足，我会主动追问，再为你设计合适的流程。",
    },
  ])
  const fileRef = useRef<HTMLInputElement>(null)

  const imageList = form.images
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean)

  const imgOpts = withCurrent(
    imageModels,
    form.image_model,
    FALLBACK_IMAGE_MODELS,
  )
  const vidOpts = withCurrent(
    videoModels,
    form.video_model,
    FALLBACK_VIDEO_MODELS,
  )
  const tplOpts = templates.length
    ? templates
    : [
        { id: "faceless_ugc", label: "无脸 UGC" },
        { id: "gadget_demo", label: "数码演示" },
        { id: "problem_solution", label: "痛点解决" },
      ]

  const tplLabel =
    tplOpts.find((t) => t.id === form.template_id)?.label || form.template_id

  function submitMessage() {
    const message = draft.trim()
    if (!message || busy) return
    setMessages((prev) => [...prev, { role: "user", text: message }])
    setDraft("")
    onSend(message)
  }

  useEffect(() => {
    try {
      localStorage.setItem(DOCK_KEY, open ? "1" : "0")
    } catch {
      /* ignore */
    }
    onDockOpenChange?.(open)
  }, [open, onDockOpenChange])

  if (!open) {
    return (
      <div className="pointer-events-none absolute inset-x-0 bottom-0 z-20 flex justify-center px-3 pb-3">
        <button
          type="button"
          onClick={() => setOpen(true)}
          className={cn(
            "glass-deep pointer-events-auto flex max-w-md items-center gap-2 rounded-full px-3.5 py-2",
            "border border-white/10 shadow-lg shadow-black/30 transition",
            "hover:border-primary/35 hover:bg-white/[0.06]",
          )}
          title="展开 Agent 对话"
        >
          <ChevronUp className="size-3.5 shrink-0 text-primary" />
          <span className="text-xs font-medium">Agent 对话</span>
          <span className="max-w-[12rem] truncate text-[11px] text-muted-foreground">
            告诉我目标，我来设计流程
          </span>
          <span className="hidden text-[10px] text-muted-foreground/80 sm:inline">
            · {imageList.length} 图 · {shortLabel(tplLabel, 10)}
          </span>
          {busy && (
            <Loader2 className="size-3.5 shrink-0 animate-spin text-primary" />
          )}
        </button>
      </div>
    )
  }

  return (
    <div className="pointer-events-none absolute inset-x-0 bottom-0 z-20 px-3 pb-3 pt-6">
      <div
        className={cn(
          "glass-deep pointer-events-auto mx-auto max-w-2xl overflow-hidden rounded-2xl",
          "border border-white/10 shadow-xl shadow-black/25",
        )}
      >
        {/* Toolbar */}
        <div className="flex h-8 items-center justify-between gap-2 border-b border-white/6 px-2.5">
          <div className="flex min-w-0 items-center gap-1.5">
            <span className="flex shrink-0 items-center gap-1.5 text-[11px] font-semibold tracking-tight">
              <Bot className="size-3.5 text-primary" />
              Agent 对话
            </span>
            <span className="truncate text-[10px] text-muted-foreground">
              目标理解 → 必要追问 → 规划节点 · {imageList.length} 图 · 自动选择能力
            </span>
          </div>
          <div className="flex shrink-0 items-center gap-0.5">
            <button
              type="button"
              onClick={() => setMore((v) => !v)}
              className={cn(
                "flex h-6 items-center gap-0.5 rounded-md px-1.5 text-[10px] transition",
                more
                  ? "bg-white/10 text-foreground"
                  : "text-muted-foreground hover:bg-white/5 hover:text-foreground",
              )}
              title="补充可选上下文"
            >
              <SlidersHorizontal className="size-3" />
              上下文
              {more ? (
                <ChevronDown className="size-3" />
              ) : (
                <ChevronUp className="size-3" />
              )}
            </button>
            <button
              type="button"
              onClick={() => {
                setMore(false)
                setOpen(false)
              }}
              className="flex size-6 items-center justify-center rounded-md text-muted-foreground transition hover:bg-white/5 hover:text-foreground"
              title="收起对话条"
              aria-label="收起"
            >
              <Minus className="size-3.5" />
            </button>
          </div>
        </div>

        {/* Advanced fields */}
        {more && (
          <div className="grid max-h-44 gap-2 overflow-y-auto border-b border-white/6 px-2.5 py-2 sm:grid-cols-3">
            <Field label="商品名称">
              <Input
                value={form.product_name}
                onChange={(e) => onChange("product_name", e.target.value)}
                className={field}
              />
            </Field>
            <Field label="商品 ID">
              <Input
                value={form.product_id}
                onChange={(e) => onChange("product_id", e.target.value)}
                className={field}
              />
            </Field>
            <Field label="价格">
              <Input
                value={form.price}
                onChange={(e) => onChange("price", e.target.value)}
                className={field}
              />
            </Field>
            <Field label="类目">
              <Input
                value={form.category}
                onChange={(e) => onChange("category", e.target.value)}
                className={field}
              />
            </Field>
            <Field label="平台">
              <Input
                value={form.platform}
                onChange={(e) => onChange("platform", e.target.value)}
                className={field}
              />
            </Field>
            <Field label="时长 (秒)">
              <Input
                type="number"
                min={15}
                max={30}
                value={form.duration_sec}
                onChange={(e) => onChange("duration_sec", e.target.value)}
                className={field}
              />
            </Field>
            <Field label="开场钩子">
              <select
                value={form.hook_type}
                onChange={(e) => onChange("hook_type", e.target.value)}
                className={fieldSelect}
                aria-label="开场钩子"
              >
                {(hooks.length
                  ? hooks
                  : [
                      { id: "problem", zh: "痛点" },
                      { id: "curiosity", zh: "好奇" },
                      { id: "result", zh: "结果" },
                      { id: "demo", zh: "演示" },
                      { id: "contrarian", zh: "反转" },
                    ]
                ).map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.id}
                    {h.zh ? ` · ${h.zh.slice(0, 12)}` : ""}
                  </option>
                ))}
              </select>
            </Field>
            <div className="flex items-end gap-2 pb-1">
              <input
                id="tts-compact"
                type="checkbox"
                checked={form.tts_enabled}
                onChange={(e) => onChange("tts_enabled", e.target.checked)}
                className="size-3.5 accent-primary"
              />
              <Label
                htmlFor="tts-compact"
                className="cursor-pointer text-[11px] leading-none"
              >
                外部 TTS
              </Label>
            </div>
            <Field label="痛点（每行）" className="sm:col-span-2">
              <AutoTextarea
                value={form.pain_points}
                onChange={(e) => onChange("pain_points", e.target.value)}
                minRows={1}
                maxRows={5}
                className={fieldText}
                placeholder="出差带宽不够…"
              />
            </Field>
            <Field label="CTA">
              <Input
                value={form.cta}
                onChange={(e) => onChange("cta", e.target.value)}
                className={field}
              />
            </Field>
            <Field label="视频模板">
              <select
                value={form.template_id}
                onChange={(e) => {
                  onChange("template_id", e.target.value)
                  onChange("style", e.target.value)
                }}
                title="视频模板"
                aria-label="视频模板"
                className={fieldSelect}
              >
                {tplOpts.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="图片模型">
              <select
                value={form.image_model}
                onChange={(e) => onChange("image_model", e.target.value)}
                title="图片模型"
                aria-label="图片模型"
                className={fieldSelect}
              >
                {imgOpts.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="视频模型">
              <select
                value={form.video_model}
                onChange={(e) => onChange("video_model", e.target.value)}
                title="视频模型"
                aria-label="视频模型"
                className={fieldSelect}
              >
                {vidOpts.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="卖点（每行一条）" className="sm:col-span-3">
              <AutoTextarea
                value={form.selling_points}
                onChange={(e) => onChange("selling_points", e.target.value)}
                minRows={1}
                maxRows={4}
                className={fieldText}
                placeholder="例如：USB-C 供电、轻便、静音"
              />
            </Field>
          </div>
        )}

        {/* Agent conversation surface */}
        <div className="flex flex-col gap-2 px-2.5 py-2">
          <div className="max-h-36 space-y-2 overflow-y-auto px-0.5 py-0.5">
            {messages.map((message, index) => (
              <div
                key={`${message.role}-${index}`}
                className={cn(
                  "flex items-start gap-2 text-xs leading-relaxed",
                  message.role === "user" && "justify-end",
                )}
              >
                {message.role === "assistant" && (
                  <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/15 text-primary">
                    <Bot className="size-3" />
                  </span>
                )}
                <p
                  className={cn(
                    "max-w-[85%] rounded-xl px-3 py-2",
                    message.role === "assistant"
                      ? "bg-white/[0.05] text-muted-foreground"
                      : "bg-primary text-primary-foreground",
                  )}
                >
                  {message.text}
                </p>
              </div>
            ))}
            {agentReply && (
              <div className="flex items-start gap-2 text-xs leading-relaxed">
                <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/15 text-primary">
                  <Bot className="size-3" />
                </span>
                <p className="max-w-[85%] rounded-xl bg-white/[0.05] px-3 py-2 text-muted-foreground">
                  {agentReply}
                </p>
              </div>
            )}
            {agentQuestions.length > 0 && (
              <div className="flex items-start gap-2 text-xs leading-relaxed">
                <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/15 text-primary">
                  <Bot className="size-3" />
                </span>
                <div className="max-w-[85%] rounded-xl bg-white/[0.05] px-3 py-2 text-muted-foreground">
                  <p className="mb-1">请补充这些关键信息：</p>
                  <ol className="list-decimal space-y-0.5 pl-4">
                    {agentQuestions.map((question) => (
                      <li key={question}>{question}</li>
                    ))}
                  </ol>
                </div>
              </div>
            )}
            {(agentStatus || busy) && (
              <div className="flex items-start gap-2 text-xs leading-relaxed">
                <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/15 text-primary">
                  <Bot className="size-3" />
                </span>
                <p className="max-w-[85%] rounded-xl bg-white/[0.05] px-3 py-2 text-muted-foreground">
                  {agentStatus || "正在读取基础信息并规划节点…"}
                </p>
              </div>
            )}
          </div>

          {(imageList.length > 0 || uploading) && (
            <div className="flex shrink-0 flex-wrap content-start gap-1 border-t border-white/6 pt-2">
              {imageList.slice(0, 4).map((url, i) => (
                <div
                  key={`${url}-${i}`}
                  className="group relative size-8 overflow-hidden rounded-md border border-input bg-muted"
                >
                  {url.startsWith("http") || url.startsWith("/") ? (
                    <img src={url} alt="" className="size-full object-cover" />
                  ) : (
                    <div className="flex size-full items-center justify-center text-[8px] text-muted-foreground">
                      {i + 1}
                    </div>
                  )}
                  <button
                    type="button"
                    className="absolute inset-0 flex items-center justify-center bg-black/55 text-white opacity-0 transition group-hover:opacity-100"
                    onClick={() => {
                      const next = imageList
                        .filter((_, j) => j !== i)
                        .join("\n")
                      onChange("images", next)
                    }}
                    title="移除"
                  >
                    <X className="size-3" />
                  </button>
                </div>
              ))}
              {imageList.length > 4 && (
                <span className="self-center text-[9px] text-muted-foreground">
                  +{imageList.length - 4}
                </span>
              )}
              {uploading && (
                <div className="flex size-8 items-center justify-center rounded-md border border-dashed border-input">
                  <Loader2 className="size-3 animate-spin text-muted-foreground" />
                </div>
              )}
            </div>
          )}

          <div className="flex items-end gap-1.5">
            <AutoTextarea
              placeholder="描述你想完成的任务，例如：帮我整理这份会议记录…"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              minRows={2}
              maxRows={4}
              className={fieldText}
              disabled={busy}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                  e.preventDefault()
                  submitMessage()
                }
              }}
            />

            <input
              ref={fileRef}
              type="file"
              accept="image/*"
              multiple
              className="hidden"
              onChange={(e) => {
                if (e.target.files?.length) onUpload(e.target.files)
                e.target.value = ""
              }}
            />
            <Button
              type="button"
              variant="outline"
              size="icon"
              className={iconBtn}
              title="上传商品图"
              disabled={uploading || busy}
              onClick={() => fileRef.current?.click()}
            >
              <ImagePlus className="size-3.5" />
            </Button>
            <Button
              type="button"
              onClick={submitMessage}
              disabled={busy || !draft.trim()}
              className="h-8 shrink-0 gap-1 rounded-md px-3 text-xs"
            >
              {busy ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Send className="size-3.5" />
              )}
              规划
            </Button>
          </div>
          <p className="text-[10px] text-muted-foreground/70">
            ⌘/Ctrl + Enter 发送 · 细节不足时 Agent 会继续追问
          </p>

          {/* Legacy primary controls intentionally removed: Agent owns planning. */}
          {/*
            {(imageList.length > 0 || uploading) && (
              <div className="flex shrink-0 flex-wrap content-start gap-1 pt-0.5">
                {imageList.slice(0, 4).map((url, i) => (
                  <div
                    key={`${url}-${i}`}
                    className="group relative size-8 overflow-hidden rounded-md border border-input bg-muted"
                  >
                    {url.startsWith("http") || url.startsWith("/") ? (
                      <img
                        src={url}
                        alt=""
                        className="size-full object-cover"
                      />
                    ) : (
                      <div className="flex size-full items-center justify-center text-[8px] text-muted-foreground">
                        {i + 1}
                      </div>
                    )}
                    <button
                      type="button"
                      className="absolute inset-0 flex items-center justify-center bg-black/55 text-white opacity-0 transition group-hover:opacity-100"
                      onClick={() => {
                        const next = imageList
                          .filter((_, j) => j !== i)
                          .join("\n")
                        onChange("images", next)
                      }}
                      title="移除"
                    >
                      <X className="size-3" />
                    </button>
                  </div>
                ))}
                {imageList.length > 4 && (
                  <span className="self-center text-[9px] text-muted-foreground">
                    +{imageList.length - 4}
                  </span>
                )}
                {uploading && (
                  <div className="flex size-8 items-center justify-center rounded-md border border-dashed border-input">
                    <Loader2 className="size-3 animate-spin text-muted-foreground" />
                  </div>
                )}
              </div>
            )}

            <Input
              placeholder="商品名称"
              value={form.product_name}
              onChange={(e) => onChange("product_name", e.target.value)}
              className={cn(field, "min-w-0 flex-1")}
            />

            <input
              ref={fileRef}
              type="file"
              accept="image/*"
              multiple
              className="hidden"
              onChange={(e) => {
                if (e.target.files?.length) onUpload(e.target.files)
                e.target.value = ""
              }}
            />
            <Button
              type="button"
              variant="outline"
              size="icon"
              className={iconBtn}
              title="上传商品图"
              disabled={uploading || busy}
              onClick={() => fileRef.current?.click()}
            >
              <ImagePlus className="size-3.5" />
            </Button>
            <Button
              type="button"
              onClick={onSend}
              disabled={busy || !form.product_name.trim()}
              className="h-8 shrink-0 gap-1 rounded-md px-3 text-xs"
            >
              {busy ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Send className="size-3.5" />
              )}
              生成
            </Button>
          </div>

            Model / template controls removed.
          <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-3">
            <select
              value={form.template_id}
              onChange={(e) => {
                onChange("template_id", e.target.value)
                onChange("style", e.target.value)
              }}
              title="视频模板"
              aria-label="视频模板"
              className={fieldSelect}
            >
              {tplOpts.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label}
                </option>
              ))}
            </select>
            <select
              value={form.image_model}
              onChange={(e) => onChange("image_model", e.target.value)}
              title="图片模型"
              aria-label="图片模型"
              className={fieldSelect}
            >
              {imgOpts.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
            <select
              value={form.video_model}
              onChange={(e) => onChange("video_model", e.target.value)}
              title="视频模型"
              aria-label="视频模型"
              className={fieldSelect}
            >
              {vidOpts.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </div>

          Selling points control removed.
          <AutoTextarea
            placeholder="卖点（每行一条）· ⌘/Ctrl+Enter 发送"
            value={form.selling_points}
            onChange={(e) => onChange("selling_points", e.target.value)}
            minRows={2}
            maxRows={10}
            className={fieldText}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                e.preventDefault()
                onSend()
              }
            }}
          />
          */}

          {error && (
            <p className="line-clamp-2 text-[10px] text-destructive">{error}</p>
          )}
        </div>
      </div>
    </div>
  )
}
