import { useMemo, useState } from "react"
import { Check, Eye, EyeOff, KeyRound, Loader2, PlugZap, RotateCcw, Save, ShieldCheck } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  testProviderConfig,
  deleteProviderConfig,
  updateProviderConfig,
  type ProviderConfigItem,
  type ProviderConfigPatch,
} from "@/lib/api"
import { cn } from "@/lib/utils"

const CAPABILITY_LABELS: Record<ProviderConfigItem["capability"], string> = {
  llm: "Agent / LLM",
  image: "生图",
  video: "生视频",
  tts: "配音",
}

const CAPABILITY_ORDER: ProviderConfigItem["capability"][] = ["llm", "image", "video", "tts"]

type Draft = ProviderConfigPatch & {
  api_key: string
  secret_id: string
  secret_key: string
}

function makeDraft(item: ProviderConfigItem): Draft {
  return {
    enabled: item.enabled,
    is_default: item.is_default,
    base_url: item.base_url,
    default_model: item.default_model,
    models: item.models,
    api_key: "",
    secret_id: "",
    secret_key: "",
    config: item.config,
  }
}

function credentialLabel(item: ProviderConfigItem) {
  if (item.provider === "tencent" && item.capability !== "llm") return "腾讯云 Secret"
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
  const [drafts, setDrafts] = useState<Record<string, Draft>>({})
  const [visibleSecrets, setVisibleSecrets] = useState<Record<string, boolean>>({})
  const [busyKey, setBusyKey] = useState<string | null>(null)
  const [notice, setNotice] = useState<{ key: string; type: "success" | "error"; text: string } | null>(null)

  const visibleItems = useMemo(
    () => items.filter((item) => item.capability === activeCapability),
    [activeCapability, items],
  )

  function getDraft(item: ProviderConfigItem) {
    const key = `${item.capability}:${item.provider}`
    return drafts[key] || makeDraft(item)
  }

  function updateDraft(item: ProviderConfigItem, patch: Partial<Draft>) {
    const key = `${item.capability}:${item.provider}`
    setDrafts((current) => ({ ...current, [key]: { ...getDraft(item), ...patch } }))
  }

  async function save(item: ProviderConfigItem) {
    const key = `${item.capability}:${item.provider}`
    setBusyKey(key)
    setNotice(null)
    try {
      await updateProviderConfig(item.capability, item.provider, getDraft(item))
      await onReload()
      setDrafts((current) => {
        const next = { ...current }
        delete next[key]
        return next
      })
      setNotice({ key, type: "success", text: "配置已保存；请重新连接测试后向画布用户开放" })
    } catch (error) {
      setNotice({ key, type: "error", text: error instanceof Error ? error.message : "保存失败" })
    } finally {
      setBusyKey(null)
    }
  }

  async function test(item: ProviderConfigItem) {
    const key = `${item.capability}:${item.provider}`
    setBusyKey(`${key}:test`)
    setNotice(null)
    try {
      const result = await testProviderConfig(item.capability, item.provider)
      await onReload()
      setNotice({ key, type: result.status === "success" ? "success" : "error", text: result.message })
    } catch (error) {
      setNotice({ key, type: "error", text: error instanceof Error ? error.message : "连接测试失败" })
    } finally {
      setBusyKey(null)
    }
  }

  async function revertToEnvironment(item: ProviderConfigItem) {
    const key = `${item.capability}:${item.provider}`
    if (item.source !== "database") return
    if (!window.confirm(`移除 ${item.label} 的数据库配置并回退到 .env？`)) return
    setBusyKey(`${key}:delete`)
    setNotice(null)
    try {
      await deleteProviderConfig(item.capability, item.provider)
      await onReload()
      setDrafts((current) => {
        const next = { ...current }
        delete next[key]
        return next
      })
      setNotice({ key, type: "success", text: "数据库配置已移除，已回退到 .env 兜底" })
    } catch (error) {
      setNotice({ key, type: "error", text: error instanceof Error ? error.message : "回退失败" })
    } finally {
      setBusyKey(null)
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden">
      <div className="shrink-0 border-b border-white/8 px-5 py-5 sm:px-7">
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
        <div className="mt-5 flex flex-wrap gap-1 rounded-xl border border-white/8 bg-black/15 p-1">
          {CAPABILITY_ORDER.map((capability) => {
            const count = items.filter((item) => item.capability === capability && item.configured).length
            return (
              <button
                key={capability}
                type="button"
                onClick={() => setActiveCapability(capability)}
                className={cn(
                  "flex h-8 items-center gap-2 rounded-lg px-3 text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  activeCapability === capability
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:bg-white/[0.06] hover:text-foreground",
                )}
              >
                {CAPABILITY_LABELS[capability]}
                <span className={cn("text-[10px]", activeCapability === capability ? "opacity-70" : "text-muted-foreground/60")}>{count}</span>
              </button>
            )
          })}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5 sm:px-7">
        {loading ? (
          <div className="flex h-40 items-center justify-center gap-2 text-xs text-muted-foreground"><Loader2 className="size-4 animate-spin" /> 正在读取配置</div>
        ) : (
          <div className="mx-auto grid max-w-5xl gap-3">
            {visibleItems.map((item) => {
              const key = `${item.capability}:${item.provider}`
              const draft = getDraft(item)
              const isSecret = item.provider === "tencent" && item.capability !== "llm"
              const secretVisible = visibleSecrets[key]
              const noticeForItem = notice?.key === key ? notice : null
              return (
                <section key={key} className="rounded-2xl border border-white/9 bg-white/[0.025] p-4 shadow-[0_12px_40px_oklch(0_0_0/0.18)] sm:p-5">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="flex min-w-0 items-start gap-3">
                      <div className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.05] text-primary"><KeyRound className="size-4" /></div>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-sm font-semibold">{item.label}</h3>
                          <span className="text-[10px] text-muted-foreground">{item.provider}</span>
                          {item.configured && <Badge variant="success" className="h-5 gap-1 px-1.5 text-[10px]"><Check className="size-3" /> 已配置</Badge>}
                          {item.source === "environment" && <Badge variant="outline" className="h-5 px-1.5 text-[10px]">.env 兜底</Badge>}
                        </div>
                        <p className="mt-1 text-xs text-muted-foreground">
                          {CAPABILITY_LABELS[item.capability]} · {item.last_test_status === "success" ? "连接正常" : item.last_test_status === "failed" ? "上次测试失败" : "尚未测试"}
                          {item.last_test_at ? ` · ${formatDate(item.last_test_at)}` : ""}
                          {item.source === "database" ? ` · v${item.version}` : ""}
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      <label className="flex items-center gap-2 text-muted-foreground"><input type="checkbox" checked={draft.enabled} onChange={(event) => updateDraft(item, { enabled: event.target.checked })} className="accent-[var(--primary)]" /> 启用</label>
                      <label className="flex items-center gap-2 text-muted-foreground"><input type="checkbox" checked={draft.is_default} onChange={(event) => updateDraft(item, { is_default: event.target.checked })} className="accent-[var(--primary)]" /> 默认</label>
                    </div>
                  </div>

                  <div className="mt-5 grid gap-3 sm:grid-cols-2">
                    {item.capability !== "tts" && <label className="grid gap-1.5 sm:col-span-2"><span className="text-[11px] font-medium text-muted-foreground">Base URL</span><Input value={draft.base_url} onChange={(event) => updateDraft(item, { base_url: event.target.value })} placeholder="https://api.example.com/v1" /></label>}
                    {item.provider === "tencent" && item.capability !== "llm" && <label className="grid gap-1.5"><span className="text-[11px] font-medium text-muted-foreground">Region</span><Input value={String(draft.config?.region || "")} onChange={(event) => updateDraft(item, { config: { ...draft.config, region: event.target.value } })} placeholder="ap-guangzhou" /></label>}
                    <label className="grid gap-1.5"><span className="text-[11px] font-medium text-muted-foreground">默认模型 / 音色</span><Input value={draft.default_model} onChange={(event) => updateDraft(item, { default_model: event.target.value })} placeholder="填写已开通的模型 ID" /></label>
                    {item.capability !== "tts" && <label className="grid gap-1.5 sm:col-span-2"><span className="text-[11px] font-medium text-muted-foreground">可选模型</span><Input value={draft.models.join(", ")} onChange={(event) => updateDraft(item, { models: event.target.value.split(",").map((model) => model.trim()).filter(Boolean) })} placeholder="多个模型 ID 使用逗号分隔" /></label>}
                    <label className="grid gap-1.5"><span className="text-[11px] font-medium text-muted-foreground">已保存凭据</span><div className="flex h-9 items-center rounded-md border border-input bg-black/15 px-3 text-xs text-muted-foreground">{isSecret ? item.secret_id_masked || item.secret_key_masked || "未配置" : item.api_key_masked || "未配置"}</div></label>
                    {item.capability !== "tts" && <label className="grid gap-1.5 sm:col-span-2"><span className="text-[11px] font-medium text-muted-foreground">{credentialLabel(item)}</span><div className="relative"><Input type={secretVisible ? "text" : "password"} value={isSecret ? draft.secret_key : draft.api_key} onChange={(event) => updateDraft(item, isSecret ? { secret_key: event.target.value } : { api_key: event.target.value })} placeholder="留空则保持当前凭据" className="pr-10" /><button type="button" onClick={() => setVisibleSecrets((current) => ({ ...current, [key]: !current[key] }))} className="absolute right-1 top-1 inline-flex size-7 items-center justify-center rounded text-muted-foreground hover:bg-white/10 hover:text-foreground" aria-label={secretVisible ? "隐藏凭据" : "显示凭据"}>{secretVisible ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}</button></div></label>}
                    {isSecret && <label className="grid gap-1.5"><span className="text-[11px] font-medium text-muted-foreground">Secret ID</span><Input value={draft.secret_id} onChange={(event) => updateDraft(item, { secret_id: event.target.value })} placeholder="留空则保持当前凭据" /></label>}
                    {item.capability === "tts" && <label className="grid gap-1.5"><span className="text-[11px] font-medium text-muted-foreground">Secret Key</span><Input type={secretVisible ? "text" : "password"} value={draft.secret_key} onChange={(event) => updateDraft(item, { secret_key: event.target.value })} placeholder="留空则保持当前凭据" /></label>}
                  </div>

                  {noticeForItem && <div role={noticeForItem.type === "error" ? "alert" : "status"} aria-live={noticeForItem.type === "error" ? "assertive" : "polite"} className={cn("mt-4 rounded-lg border px-3 py-2 text-xs", noticeForItem.type === "success" ? "border-success/25 bg-success/10 text-success" : "border-destructive/30 bg-destructive/10 text-destructive")}>{noticeForItem.text}</div>}
                  {!noticeForItem && item.last_test_message && <p className="mt-4 text-xs text-muted-foreground">上次测试：{item.last_test_message}</p>}
                  <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-white/7 pt-4">
                    <span className="text-[10px] text-muted-foreground">配置保存在服务端加密存储，不会写入浏览器。</span>
                    <div className="flex flex-wrap gap-2"><Button variant="outline" size="sm" onClick={() => void test(item)} disabled={busyKey !== null || Boolean(drafts[key])}><PlugZap className="size-3.5" />{busyKey === `${key}:test` ? "测试中" : drafts[key] ? "请先保存" : "连接测试"}</Button>{item.source === "database" && <Button variant="ghost" size="sm" onClick={() => void revertToEnvironment(item)} disabled={busyKey !== null}><RotateCcw className="size-3.5" />{busyKey === `${key}:delete` ? "回退中" : "回退 .env"}</Button>}<Button size="sm" onClick={() => void save(item)} disabled={busyKey !== null}><Save className="size-3.5" />{busyKey === key ? "保存中" : "保存配置"}</Button></div>
                  </div>
                </section>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
