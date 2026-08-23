import { useMemo, useState } from "react"
import {
  AudioLines,
  Bot,
  Check,
  ChevronDown,
  Eye,
  EyeOff,
  ImageIcon,
  KeyRound,
  Loader2,
  PlugZap,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  Video,
  type LucideIcon,
} from "lucide-react"

import deepseekIcon from "@/assets/providers/deepseek-color.svg"
import hunyuanIcon from "@/assets/providers/hunyuan-color.svg"
import minimaxIcon from "@/assets/providers/minimax-color.svg"
import newapiIcon from "@/assets/providers/newapi-color.svg"
import runninghubIcon from "@/assets/providers/runninghub.svg"
import volcengineIcon from "@/assets/providers/volcengine-color.svg"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import {
  testProviderConfig,
  deleteProviderConfig,
  updateProviderConfig,
  type ProviderConfigItem,
  type ProviderConfigPatch,
} from "@/lib/api"
import { message } from "@/lib/message"
import { cn } from "@/lib/utils"

const CAPABILITY_LABELS: Record<ProviderConfigItem["capability"], string> = {
  llm: "Agent / LLM",
  image: "生图",
  video: "生视频",
  tts: "配音",
  processing: "素材处理",
}

const CAPABILITY_ORDER: ProviderConfigItem["capability"][] = ["llm", "image", "video", "processing", "tts"]

const CAPABILITY_ICONS: Record<ProviderConfigItem["capability"], LucideIcon> = {
  llm: Bot,
  image: ImageIcon,
  video: Video,
  tts: AudioLines,
  processing: Sparkles,
}

const RUNNINGHUB_WORKFLOWS = [
  {
    kind: "outpaint",
    label: "生成式扩图",
    fields: [["endpoint", "调用 Endpoint", "/run/workflow/2004…"]],
  },
  {
    kind: "upscale",
    label: "AI 超分",
    fields: [["endpoint", "调用 Endpoint", "/run/workflow/2004…"]],
  },
  {
    kind: "inpaint",
    label: "生成式局部重绘",
    fields: [["endpoint", "调用 Endpoint", "/run/workflow/2004…"]],
  },
] as const

const PROVIDER_ICONS: Record<string, string> = {
  deepseek: deepseekIcon,
  minimax: minimaxIcon,
  newapi: newapiIcon,
  runninghub: runninghubIcon,
  tencent: hunyuanIcon,
  volcengine: volcengineIcon,
}

function ApimartIcon({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      fill="currentColor"
      viewBox="480 470 1100 1100"
      xmlns="http://www.w3.org/2000/svg"
    >
      <path d="M 508 528 L 509 1514 L 586 1514 L 588 1512 L 587 610 L 589 607 L 670 607 L 1022 1009 L 1027 1007 L 1388 607 L 1467 607 L 1469 609 L 1470 738 L 1469 1513 L 1551 1513 L 1551 528 L 1350 528 L 1026 901 L 841 687 L 707 528 Z" />
      <path d="M 627 646 L 626 1513 L 699 1513 L 700 785 L 1008 1131 L 1025 1147 L 1359 781 L 1360 1513 L 1434 1514 L 1435 646 L 1394 647 L 1240 821 L 1024 1059 L 1009 1045 L 789 795 L 661 646 Z" />
      <path d="M 732 872 L 732 1513 L 802 1514 L 805 1512 L 805 1052 L 808 1053 L 888 1145 L 1024 1293 L 1250 1047 L 1250 1513 L 1322 1514 L 1324 1512 L 1323 872 L 1304 890 L 1026 1196 L 1021 1195 Z" />
    </svg>
  )
}

const PROVIDER_DEFAULT_BASE_URLS: Record<string, string> = {
  apimart: "https://api.apimart.ai/v1",
  minimax: "https://api.minimax.io/v1",
}

type Draft = ProviderConfigPatch & {
  api_key: string
  secret_id: string
  secret_key: string
}

function makeDraft(item: ProviderConfigItem): Draft {
  return {
    enabled: item.enabled,
    is_default: item.is_default,
    base_url: item.base_url || PROVIDER_DEFAULT_BASE_URLS[item.provider] || "",
    default_model: item.default_model,
    models: item.models,
    api_key: "",
    secret_id: "",
    secret_key: "",
    config: item.config,
  }
}

function credentialLabel(item: ProviderConfigItem) {
  if (item.provider === "tencent" && ["video", "tts"].includes(item.capability)) {
    return "腾讯云 Secret"
  }
  return "API Key"
}

function formatDate(value?: string | null) {
  if (!value) return ""
  return new Intl.DateTimeFormat("zh-CN", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value))
}

export function ProviderSettingsPanel({
  items,
  loading,
  onReload,
}: {
  items: ProviderConfigItem[]
  loading: boolean
  onReload: () => Promise<void>
}) {
  const [activeCapability, setActiveCapability] = useState<ProviderConfigItem["capability"]>("llm")
  const [expandedKey, setExpandedKey] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<Record<string, Draft>>({})
  const [visibleSecrets, setVisibleSecrets] = useState<Record<string, boolean>>({})
  const [busyKey, setBusyKey] = useState<string | null>(null)
  const [modelOptions, setModelOptions] = useState<Record<string, string[]>>({})
  const [modelLoadingKey, setModelLoadingKey] = useState<string | null>(null)

  const visibleItems = useMemo(() => items.filter((item) => item.capability === activeCapability), [activeCapability, items])

  function getDraft(item: ProviderConfigItem) {
    const key = `${item.capability}:${item.provider}`
    return drafts[key] || makeDraft(item)
  }

  function updateDraft(item: ProviderConfigItem, patch: Partial<Draft>) {
    const key = `${item.capability}:${item.provider}`
    setDrafts((current) => ({
      ...current,
      [key]: { ...getDraft(item), ...patch },
    }))
  }

  function runningHubValue(item: ProviderConfigItem, kind: string, path: string) {
    const config = getDraft(item).config || {}
    const workflows = (config.workflows || {}) as Record<string, Record<string, unknown>>
    const workflow = workflows[kind] || {}
    if (!path.startsWith("parameters.")) return String(workflow[path] || "")
    const key = path.slice("parameters.".length)
    const parameters = (workflow.parameters || {}) as Record<string, unknown>
    return String(parameters[key] || "")
  }

  function updateRunningHubValue(item: ProviderConfigItem, kind: string, path: string, value: string) {
    const draft = getDraft(item)
    const config = { ...(draft.config || {}) }
    const workflows = { ...((config.workflows || {}) as Record<string, Record<string, unknown>>) }
    const workflow = { ...(workflows[kind] || {}) }
    if (path.startsWith("parameters.")) {
      const key = path.slice("parameters.".length)
      const parameters = { ...((workflow.parameters || {}) as Record<string, unknown>) }
      if (value.trim()) parameters[key] = value
      else delete parameters[key]
      workflow.parameters = parameters
    } else if (value.trim()) {
      workflow[path] = value
    } else {
      delete workflow[path]
    }
    workflows[kind] = workflow
    config.workflows = workflows
    updateDraft(item, { config })
  }

  async function save(item: ProviderConfigItem) {
    const key = `${item.capability}:${item.provider}`
    const draft = getDraft(item)
    setBusyKey(key)
    try {
      await updateProviderConfig(item.capability, item.provider, draft)
      const verification = draft.enabled
        ? await testProviderConfig(item.capability, item.provider)
        : null
      await onReload()
      setDrafts((current) => {
        const next = { ...current }
        delete next[key]
        return next
      })
      if (!draft.enabled) {
        message.success("配置已保存，渠道已从画布停用")
      } else if (verification?.status === "success") {
        message.success("配置已保存并验证，渠道和模型已同步到画布")
      } else {
        message.error(
          `配置已保存，但连接验证失败：${verification?.message || "未知错误"}`,
        )
      }
    } catch (error) {
      message.error(error instanceof Error ? error.message : "保存失败")
    } finally {
      setBusyKey(null)
    }
  }

  async function test(item: ProviderConfigItem) {
    const key = `${item.capability}:${item.provider}`
    setBusyKey(`${key}:test`)
    try {
      const result = await testProviderConfig(item.capability, item.provider)
      await onReload()
      if (result.status === "success") {
        message.success(`${result.message}，已同步到画布`)
      }
      else message.error(result.message)
    } catch (error) {
      message.error(error instanceof Error ? error.message : "连接测试失败")
    } finally {
      setBusyKey(null)
    }
  }

  async function revertToEnvironment(item: ProviderConfigItem) {
    const key = `${item.capability}:${item.provider}`
    if (item.source !== "database") return
    if (!window.confirm(`移除 ${item.label} 的数据库配置并回退到 .env？`)) return
    setBusyKey(`${key}:delete`)
    try {
      await deleteProviderConfig(item.capability, item.provider)
      await onReload()
      setDrafts((current) => {
        const next = { ...current }
        delete next[key]
        return next
      })
      message.success("数据库配置已移除，已回退到 .env 兜底")
    } catch (error) {
      message.error(error instanceof Error ? error.message : "回退失败")
    } finally {
      setBusyKey(null)
    }
  }

  async function loadModels(item: ProviderConfigItem) {
    const key = `${item.capability}:${item.provider}`
    setModelLoadingKey(key)
    try {
      const response = await fetch(`/api/v1/admin/provider-configs/${item.provider}/${item.capability}/models`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(getDraft(item)),
      })
      if (response.status === 401) window.dispatchEvent(new Event("boombuble:auth-required"))
      const payload = (await response.json().catch(() => ({}))) as { models?: string[]; detail?: string }
      if (!response.ok) throw new Error(payload.detail || `获取模型失败（HTTP ${response.status}）`)
      const models = Array.from(new Set((payload.models || []).filter(Boolean)))
      setModelOptions((current) => ({ ...current, [key]: models }))
      updateDraft(item, {
        models,
        default_model: getDraft(item).default_model || models[0] || "",
      })
      const usesDocumentationCatalog = ["apimart", "minimax"].includes(item.provider)
      message.success(
        usesDocumentationCatalog
          ? `已从 ${item.label} 官方文档同步 ${models.length} 个模型`
          : `已从 ${item.label} 获取 ${models.length} 个模型`,
      )
    } catch (error) {
      message.error(error instanceof Error ? error.message : "获取模型失败")
    } finally {
      setModelLoadingKey(null)
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden">
      <div className="shrink-0 border-b border-border px-5 py-5 sm:px-7">
        <div className="flex items-start justify-between gap-5">
          <div>
            <h2 className="text-base font-semibold tracking-tight">模型渠道</h2>
            <p className="mt-1 max-w-2xl text-xs leading-5 text-muted-foreground">
              在这里管理 Agent、图片、视频与配音渠道。密钥只在保存时提交，已保存的凭据不会再次明文显示。
            </p>
          </div>
          <Badge variant="outline" className="shrink-0 gap-1.5 text-[10px]">
            <ShieldCheck className="size-3" /> 仅管理员
          </Badge>
        </div>
      </div>

      <div className="flex min-h-0 flex-1 flex-col lg:grid lg:grid-cols-[13rem_minmax(0,1fr)]">
        <aside className="shrink-0 border-b border-border bg-muted/60 p-3 lg:border-b-0 lg:border-r lg:p-4">
          <div className="mb-3 hidden px-2 lg:block">
            <h3 className="text-xs font-semibold">模型场景</h3>
            <p className="mt-1 text-[10px] leading-4 text-muted-foreground">选择能力后管理对应渠道</p>
          </div>
          <nav aria-label="模型场景" className="flex gap-1.5 overflow-x-auto lg:flex-col lg:overflow-visible">
            {CAPABILITY_ORDER.map((capability) => {
              const Icon = CAPABILITY_ICONS[capability]
              const supportedCount = items.filter((item) => item.capability === capability).length
              const configuredCount = items.filter((item) => item.capability === capability && item.configured).length
              const active = activeCapability === capability
              return (
                <button
                  key={capability}
                  type="button"
                  aria-current={active ? "page" : undefined}
                  onClick={() => {
                    setActiveCapability(capability)
                    setExpandedKey(null)
                  }}
                  className={cn(
                    "flex min-h-11 shrink-0 items-center gap-3 rounded-lg px-3 py-2 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:w-full",
                    active ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
                  )}
                >
                  <Icon className="size-4 shrink-0" />
                  <span className="min-w-0">
                    <span className="block text-xs font-medium">{CAPABILITY_LABELS[capability]}</span>
                    <span className={cn("hidden text-[10px] lg:block", active ? "opacity-65" : "text-muted-foreground/60")}>
                      {configuredCount}/{supportedCount} 已配置
                    </span>
                  </span>
                </button>
              )
            })}
          </nav>
        </aside>

        <main className="min-h-0 flex-1 overflow-y-auto px-4 py-5 [scrollbar-gutter:stable] sm:px-6 lg:px-7">
          {loading ? (
            <div className="flex h-40 items-center justify-center gap-2 text-xs text-muted-foreground">
              <Loader2 className="size-4 animate-spin" /> 正在读取配置
            </div>
          ) : (
            <div className="mx-auto max-w-5xl">
              <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
                <div>
                  <h3 className="text-sm font-semibold">{CAPABILITY_LABELS[activeCapability]} 渠道</h3>
                  <p className="mt-1 text-xs text-muted-foreground">共 {visibleItems.length} 个支持渠道，点击渠道展开配置</p>
                </div>
                <span className="text-[10px] text-muted-foreground">一次展开一个渠道，未保存内容会保留</span>
              </div>

              {visibleItems.length === 0 ? (
                <div className="flex min-h-40 items-center justify-center rounded-lg border border-dashed border-border bg-muted/40 px-6 text-center text-xs text-muted-foreground">
                  当前场景暂无可配置渠道
                </div>
              ) : (
                <div className="grid gap-3">
                  {visibleItems.map((item) => {
                    const key = `${item.capability}:${item.provider}`
                    const draft = getDraft(item)
                    const isSecret = item.provider === "tencent" && ["video", "tts"].includes(item.capability)
                    const savedCredential = isSecret
                      ? item.secret_id_masked || item.secret_key_masked
                      : item.api_key_masked || item.secret_id_masked || item.secret_key_masked
                    const credentialFieldLabel = item.provider === "tencent" && item.capability === "tts"
                      ? "Secret Key"
                      : credentialLabel(item)
                    const draftCredential = isSecret ? draft.secret_key : draft.api_key
                    const secretVisible = visibleSecrets[key]
                    const expanded = expandedKey === key
                    const providerIcon = PROVIDER_ICONS[item.provider]
                    const usesDocumentationCatalog = ["apimart", "minimax"].includes(item.provider)
                    const supportsRemoteCatalog = !usesDocumentationCatalog && !(
                      item.capability === "processing" ||
                      (item.provider === "tencent" && ["video", "tts"].includes(item.capability))
                    )
                    const supportsModelCatalog = usesDocumentationCatalog || supportsRemoteCatalog
                    const availableModels = Array.from(
                      new Set([...(modelOptions[key] || []), ...draft.models, draft.default_model].filter(Boolean)),
                    )
                    return (
                      <section
                        key={key}
                        className={cn(
                          "group min-w-0 overflow-hidden rounded-xl border bg-card transition-[border-color,background-color] duration-200",
                          expanded ? "border-primary/40" : "border-border hover:border-primary/25 hover:bg-accent/10",
                        )}
                      >
                        <button
                          type="button"
                          aria-expanded={expanded}
                          aria-controls={`provider-config-${item.capability}-${item.provider}`}
                          onClick={() => {
                            setExpandedKey(expanded ? null : key)
                            if (!expanded && (item.configured || usesDocumentationCatalog) && !modelOptions[key] && supportsModelCatalog) {
                              void loadModels(item)
                            }
                          }}
                          className="group/header flex min-h-16 w-full items-center justify-between gap-4 px-4 py-3 text-left transition-colors hover:bg-accent/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring sm:px-5"
                        >
                          <span className="flex min-w-0 items-center gap-3">
                            <span
                              className={cn(
                                "flex size-9 shrink-0 items-center justify-center rounded-lg border transition-colors duration-200",
                                expanded
                                  ? "border-primary/25 bg-primary/10 text-primary"
                                  : "border-border/80 bg-muted/70 text-muted-foreground group-hover/header:border-primary/25 group-hover/header:text-primary",
                              )}
                            >
                              {item.provider === "apimart" ? (
                                <ApimartIcon className="size-5" />
                              ) : providerIcon ? (
                                <img src={providerIcon} alt="" className="size-5 object-contain" aria-hidden="true" />
                              ) : (
                                <KeyRound className="size-4" />
                              )}
                            </span>
                            <span className="min-w-0">
                              <span className="flex flex-wrap items-center gap-2">
                                <span className="text-sm font-semibold text-foreground">{item.label}</span>
                                <span className="text-[10px] text-muted-foreground">{item.provider}</span>
                              </span>
                              <span className="mt-1 block truncate text-[11px] text-muted-foreground">
                                {item.default_model || "未设置默认模型"} ·{" "}
                                {item.last_test_status === "success"
                                  ? "连接正常"
                                  : item.last_test_status === "failed"
                                    ? "测试失败"
                                    : "尚未测试"}
                              </span>
                            </span>
                          </span>
                          <span className="flex shrink-0 items-center gap-2">
                            {item.configured && (
                              <Badge variant="success" className="hidden h-5 gap-1 px-1.5 text-[10px] sm:inline-flex">
                                <Check className="size-3" /> 已配置
                              </Badge>
                            )}
                            {item.available ? (
                              <Badge variant="success" className="hidden h-5 px-1.5 text-[10px] sm:inline-flex">
                                画布可用
                              </Badge>
                            ) : draft.enabled ? (
                              <Badge variant="warning" className="hidden h-5 px-1.5 text-[10px] sm:inline-flex">
                                待验证
                              </Badge>
                            ) : null}
                            {draft.is_default && (
                              <Badge variant="outline" className="hidden h-5 px-1.5 text-[10px] sm:inline-flex">
                                默认
                              </Badge>
                            )}
                            <ChevronDown
                              className={cn(
                                "size-4 text-muted-foreground transition-[transform,color] duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] group-hover/header:text-foreground",
                                expanded && "rotate-180 text-primary",
                              )}
                            />
                          </span>
                        </button>

                        <div
                          className={cn(
                            "grid transition-[grid-template-rows] duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] motion-reduce:transition-none",
                            expanded ? "grid-rows-[1fr]" : "grid-rows-[0fr]",
                          )}
                        >
                          <div
                            id={`provider-config-${item.capability}-${item.provider}`}
                            aria-hidden={!expanded}
                            inert={!expanded}
                            className={cn(
                              "min-h-0 overflow-hidden bg-muted/50 transition-[border-color,padding,opacity,transform] duration-200 ease-out motion-reduce:transition-none",
                              expanded
                                ? "translate-y-0 border-t border-border px-4 pb-4 opacity-100 sm:px-5 sm:pb-5"
                                : "-translate-y-1 border-t border-transparent px-0 pb-0 opacity-0",
                            )}
                          >
                            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-muted/70 px-3 py-2.5">
                              <div>
                                <p className="text-[11px] font-medium">运行设置</p>
                                <p className="mt-0.5 text-[10px] text-muted-foreground">启用并验证成功后同步到画布；每个场景只能有一个默认渠道</p>
                              </div>
                              <div className="flex items-center gap-4 text-xs">
                                <label className="flex min-h-8 items-center gap-2.5 text-muted-foreground">
                                  <Switch
                                    checked={draft.enabled}
                                    onCheckedChange={(enabled) => updateDraft(item, { enabled })}
                                    ariaLabel={`${item.label}启用状态`}
                                  />
                                  <span>启用</span>
                                </label>
                                <label className="flex min-h-8 items-center gap-2.5 text-muted-foreground">
                                  <Switch
                                    checked={draft.is_default}
                                    onCheckedChange={(is_default) => updateDraft(item, { is_default })}
                                    ariaLabel={`${item.label}默认渠道状态`}
                                  />
                                  <span>默认</span>
                                </label>
                              </div>
                            </div>

                            <div className="mt-4 grid gap-3 sm:grid-cols-2">
                              {!(item.capability === "tts" && item.provider === "tencent") && (
                                <label className="grid gap-1.5 sm:col-span-2">
                                  <span className="text-[11px] font-medium text-muted-foreground">Base URL</span>
                                  <Input
                                    value={draft.base_url}
                                    onChange={(event) =>
                                      updateDraft(item, {
                                        base_url: event.target.value,
                                      })
                                    }
                                    placeholder={
                                      PROVIDER_DEFAULT_BASE_URLS[item.provider] || "https://api.example.com/v1"
                                    }
                                  />
                                </label>
                              )}
                              {item.provider === "tencent" && ["video", "tts"].includes(item.capability) && (
                                <label className="grid gap-1.5">
                                  <span className="text-[11px] font-medium text-muted-foreground">Region</span>
                                  <Input
                                    value={String(draft.config?.region || "")}
                                    onChange={(event) =>
                                      updateDraft(item, {
                                        config: {
                                          ...draft.config,
                                          region: event.target.value,
                                        },
                                      })
                                    }
                                    placeholder="ap-guangzhou"
                                  />
                                </label>
                              )}
                              {item.capability !== "processing" && <div className="grid gap-1.5 sm:col-span-2">
                                <span className="flex items-center justify-between gap-3 text-[11px] font-medium text-muted-foreground">
                                  <span>默认模型 / 音色</span>
                                  <button
                                    type="button"
                                    onClick={() => void loadModels(item)}
                                    disabled={modelLoadingKey !== null || !supportsModelCatalog}
                                    title={
                                      usesDocumentationCatalog
                                        ? `从 ${item.label} 官方文档同步内置模型`
                                        : supportsRemoteCatalog
                                          ? "使用当前配置从渠道接口获取模型"
                                          : "该能力没有远程模型目录接口"
                                    }
                                    className="inline-flex min-h-7 items-center gap-1.5 rounded-md px-2 text-[10px] text-primary transition hover:bg-primary/10 disabled:opacity-45"
                                  >
                                    <RefreshCw className={cn("size-3", modelLoadingKey === key && "animate-spin")} />
                                    {modelLoadingKey === key
                                      ? "获取中"
                                      : usesDocumentationCatalog
                                        ? "同步文档模型"
                                        : supportsRemoteCatalog
                                          ? "从渠道获取模型"
                                          : "平台无目录接口"}
                                  </button>
                                </span>
                                <Select
                                  ariaLabel={`${item.label}默认模型或音色`}
                                  value={draft.default_model}
                                  onChange={(default_model) => updateDraft(item, { default_model })}
                                  options={availableModels.map((model) => ({ value: model, label: model }))}
                                  placeholder={usesDocumentationCatalog ? "选择文档模型" : "请先从渠道获取模型"}
                                  disabled={availableModels.length === 0 || modelLoadingKey === key}
                                  variant="form"
                                />
                              </div>}
                              <label className={cn("grid gap-1.5", !(item.capability === "tts" && item.provider === "tencent") && "sm:col-span-2")}>
                                <span className="flex items-center justify-between gap-3 text-[11px] font-medium text-muted-foreground">
                                  <span>{credentialFieldLabel}</span>
                                  <span className="truncate text-[10px] text-foreground/60">
                                    {savedCredential ? `已保存：${savedCredential}` : "未配置"}
                                  </span>
                                </span>
                                <div className="relative">
                                  <Input
                                    type={secretVisible && draftCredential ? "text" : "password"}
                                    value={draftCredential}
                                    autoComplete="new-password"
                                    onChange={(event) =>
                                      updateDraft(item, isSecret ? { secret_key: event.target.value } : { api_key: event.target.value })
                                    }
                                    placeholder={savedCredential ? "输入新值以替换已保存凭据" : "请输入凭据"}
                                    className="pr-10"
                                  />
                                  <button
                                    type="button"
                                    disabled={!draftCredential}
                                    onClick={() =>
                                      setVisibleSecrets((current) => ({
                                        ...current,
                                        [key]: !current[key],
                                      }))
                                    }
                                    className="absolute right-1 top-1 inline-flex size-7 items-center justify-center rounded text-muted-foreground hover:bg-accent hover:text-accent-foreground disabled:pointer-events-none disabled:opacity-35"
                                    aria-label={secretVisible ? "隐藏本次输入凭据" : "显示本次输入凭据"}
                                    title={draftCredential ? (secretVisible ? "隐藏本次输入凭据" : "显示本次输入凭据") : "已保存凭据不会在前端回显"}
                                  >
                                    {secretVisible ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}
                                  </button>
                                </div>
                              </label>
                              {isSecret && (
                                <label className="grid gap-1.5">
                                  <span className="text-[11px] font-medium text-muted-foreground">Secret ID</span>
                                  <Input
                                    value={draft.secret_id}
                                    onChange={(event) =>
                                      updateDraft(item, {
                                        secret_id: event.target.value,
                                      })
                                    }
                                    placeholder="留空则保持当前凭据"
                                  />
                                </label>
                              )}
                              {item.provider === "runninghub" && item.capability === "processing" && (
                                <div className="grid gap-3 sm:col-span-2">
                                  <div>
                                    <p className="text-[11px] font-medium text-foreground">RunningHub 已发布 API</p>
                                    <p className="mt-1 text-[10px] leading-4 text-muted-foreground">
                                      为 RunningHub 已提供的功能复制 API 详情页顶部的 /run/workflow/... 接口。服务端会自动识别工作流输入；抠图继续使用本地处理，不需要配置 Endpoint。
                                    </p>
                                  </div>
                                  <div className="grid gap-3 lg:grid-cols-2">
                                    {RUNNINGHUB_WORKFLOWS.map((workflow) => (
                                      <section key={workflow.kind} className="rounded-lg bg-muted/70 p-3">
                                        <h4 className="text-xs font-medium">{workflow.label}</h4>
                                        <div className="mt-3 grid gap-2">
                                          {workflow.fields.map(([path, label, placeholder]) => (
                                            <label key={path} className="grid gap-1">
                                              <span className="text-[10px] text-muted-foreground">{label}</span>
                                              <Input
                                                value={runningHubValue(item, workflow.kind, path)}
                                                onChange={(event) =>
                                                  updateRunningHubValue(item, workflow.kind, path, event.target.value)
                                                }
                                                placeholder={placeholder}
                                              />
                                            </label>
                                          ))}
                                        </div>
                                      </section>
                                    ))}
                                  </div>
                                </div>
                              )}
                            </div>

                            {item.last_test_message && (
                              <p className="mt-4 text-xs text-muted-foreground">
                                上次测试：{item.last_test_message}
                                {item.last_test_at ? ` · ${formatDate(item.last_test_at)}` : ""}
                                {item.source === "database" ? ` · v${item.version}` : ""}
                              </p>
                            )}
                            <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
                              <span className="text-[10px] text-muted-foreground">密钥仅加密保存在服务端；留空将保持当前凭据。</span>
                              <div className="flex flex-wrap gap-2">
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => void test(item)}
                                  disabled={busyKey !== null || Boolean(drafts[key])}
                                >
                                  <PlugZap className="size-3.5" />
                                  {busyKey === `${key}:test`
                                    ? "验证中"
                                    : drafts[key]
                                      ? "请先保存"
                                      : draft.enabled && !item.available
                                        ? "验证并同步画布"
                                        : "连接测试"}
                                </Button>
                                {item.source === "database" && (
                                  <Button
                                    variant="ghost"
                                    size="sm"
                                    onClick={() => void revertToEnvironment(item)}
                                    disabled={busyKey !== null}
                                  >
                                    <RotateCcw className="size-3.5" />
                                    {busyKey === `${key}:delete` ? "回退中" : "回退 .env"}
                                  </Button>
                                )}
                                <Button size="sm" onClick={() => void save(item)} disabled={busyKey !== null}>
                                  <Save className="size-3.5" />
                                  {busyKey === key
                                    ? draft.enabled
                                      ? "保存并验证中"
                                      : "保存中"
                                    : draft.enabled
                                      ? "保存并验证"
                                      : "保存配置"}
                                </Button>
                              </div>
                            </div>
                          </div>
                        </div>
                      </section>
                    )
                  })}
                </div>
              )}
            </div>
          )}
        </main>
      </div>
    </div>
  )
}
