import { useEffect, useMemo, useState } from "react"
import { Bot, ImageIcon, Loader2, PlugZap, RefreshCw, RotateCcw, Save, Sparkles, Video, Volume2, type LucideIcon } from "lucide-react"
import { toast } from "sonner"
import { adminApi, type ProviderCapability, type ProviderConfig, type ProviderConfigPatch } from "../api/client"
import { Badge } from "../components/ui/badge"
import { Button } from "../components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "../components/ui/dialog"
import { Input } from "../components/ui/input"
import { Label } from "../components/ui/label"
import { Pagination } from "../components/ui/pagination"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../components/ui/select"
import { Switch } from "../components/ui/switch"
import { Textarea } from "../components/ui/textarea"

const CAPABILITIES: Array<{ value: ProviderCapability; label: string; Icon: LucideIcon }> = [
  { value: "llm", label: "Agent / LLM", Icon: Bot },
  { value: "image", label: "生图", Icon: ImageIcon },
  { value: "video", label: "生视频", Icon: Video },
  { value: "processing", label: "素材处理", Icon: Sparkles },
  { value: "tts", label: "配音", Icon: Volume2 },
]

type Draft = ProviderConfigPatch & { configText: string }

function itemKey(item: ProviderConfig) {
  return `${item.capability}:${item.provider}`
}

function makeDraft(item: ProviderConfig): Draft {
  return {
    enabled: item.enabled,
    is_default: item.is_default,
    base_url: item.base_url || "",
    default_model: item.default_model || "",
    models: item.models || [],
    api_key: "",
    secret_id: "",
    secret_key: "",
    config: item.config || {},
    configText: JSON.stringify(item.config || {}, null, 2),
  }
}

function parseConfig(text: string): Record<string, unknown> {
  const value = JSON.parse(text || "{}") as unknown
  if (!value || Array.isArray(value) || typeof value !== "object") throw new Error("扩展配置必须是 JSON 对象")
  return value as Record<string, unknown>
}

export function ProvidersPage() {
  const [items, setItems] = useState<ProviderConfig[]>([])
  const [loading, setLoading] = useState(false)
  const [activeCapability, setActiveCapability] = useState<ProviderCapability>("llm")
  const [drafts, setDrafts] = useState<Record<string, Draft>>({})
  const [busyKey, setBusyKey] = useState<string | null>(null)
  const [restoreTarget, setRestoreTarget] = useState<ProviderConfig | null>(null)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)

  const load = async () => {
    setLoading(true)
    try {
      const result = await adminApi.providerConfigs()
      setItems(result.configs)
      setDrafts({})
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void load() }, [])
  useEffect(() => { setPage(1) }, [activeCapability, pageSize])

  const filtered = useMemo(() => items.filter((item) => item.capability === activeCapability), [activeCapability, items])
  const visible = useMemo(() => filtered.slice((page - 1) * pageSize, page * pageSize), [filtered, page, pageSize])

  const draftFor = (item: ProviderConfig) => drafts[itemKey(item)] || makeDraft(item)
  const updateDraft = (item: ProviderConfig, patch: Partial<Draft>) => {
    setDrafts((current) => ({ ...current, [itemKey(item)]: { ...draftFor(item), ...patch } }))
  }

  const payloadFor = (item: ProviderConfig): ProviderConfigPatch => {
    const draft = draftFor(item)
    return {
      enabled: draft.enabled,
      is_default: draft.is_default,
      base_url: draft.base_url.trim(),
      default_model: draft.default_model.trim(),
      models: Array.from(new Set([...(draft.models || []), draft.default_model.trim()].filter(Boolean))),
      api_key: draft.api_key?.trim() || undefined,
      secret_id: draft.secret_id?.trim() || undefined,
      secret_key: draft.secret_key?.trim() || undefined,
      config: parseConfig(draft.configText),
    }
  }

  const save = async (item: ProviderConfig) => {
    const key = itemKey(item)
    setBusyKey(key)
    try {
      await adminApi.updateProviderConfig(item.provider, item.capability, payloadFor(item))
      toast.success("渠道配置已保存；启用前请完成连接测试")
      await load()
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setBusyKey(null)
    }
  }

  const test = async (item: ProviderConfig) => {
    const key = itemKey(item)
    setBusyKey(key)
    try {
      const result = await adminApi.testProviderConfig(item.provider, item.capability)
      if (result.status === "success") toast.success(result.message)
      else toast.error(result.message)
      await load()
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setBusyKey(null)
    }
  }

  const discoverModels = async (item: ProviderConfig) => {
    const key = itemKey(item)
    setBusyKey(key)
    try {
      const result = await adminApi.providerModels(item.provider, item.capability, payloadFor(item))
      updateDraft(item, { models: result.models, default_model: draftFor(item).default_model || result.models[0] || "" })
      toast.success(`已加载 ${result.models.length} 个模型`)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setBusyKey(null)
    }
  }

  const restore = async () => {
    if (!restoreTarget) return
    const item = restoreTarget
    setBusyKey(itemKey(item))
    try {
      await adminApi.deleteProviderConfig(item.provider, item.capability)
      toast.success("已恢复环境变量配置")
      setRestoreTarget(null)
      await load()
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setBusyKey(null)
    }
  }

  return <section className="page-section">
    <div className="page-heading"><div><h1>模型渠道</h1><p>统一管理 Agent、生图、生视频、素材处理与配音渠道。客户端只能使用已启用并测试通过的模型。</p></div><Button type="button" variant="outline" onClick={() => void load()} disabled={loading}><RefreshCw size={15} className={loading ? "spin-icon" : ""} />刷新</Button></div>
    <div className="provider-capability-tabs" role="tablist" aria-label="模型能力">
      {CAPABILITIES.map(({ value, label, Icon }) => <Button key={value} type="button" role="tab" aria-selected={activeCapability === value} variant={activeCapability === value ? "default" : "outline"} onClick={() => setActiveCapability(value)}><Icon size={15} />{label}</Button>)}
    </div>
    <div className="provider-grid">
      {loading ? <Card><CardContent className="provider-empty"><Loader2 size={18} className="spin-icon" />加载渠道配置…</CardContent></Card> : visible.length ? visible.map((item) => {
        const draft = draftFor(item)
        const key = itemKey(item)
        const busy = busyKey === key
        const usesSecrets = item.provider === "tencent" && ["video", "tts"].includes(item.capability)
        return <Card key={key} className="provider-card">
          <CardHeader><div className="provider-card-head"><div><CardTitle>{item.label}</CardTitle><CardDescription>{item.provider} · v{item.version} · {item.source === "database" ? "数据库配置" : "环境变量"}</CardDescription></div><div className="provider-status"><Badge variant={item.available ? "success" : item.configured ? "warning" : "secondary"}>{item.available ? "可用" : item.configured ? "待测试" : "未配置"}</Badge>{item.is_default && <Badge variant="warning">默认</Badge>}</div></div></CardHeader>
          <CardContent className="provider-form">
            <div className="provider-switches"><Label><Switch checked={draft.enabled} onCheckedChange={(checked) => updateDraft(item, { enabled: checked })} />启用渠道</Label><Label><Switch checked={draft.is_default} onCheckedChange={(checked) => updateDraft(item, { is_default: checked })} />设为默认</Label></div>
            <div className="form-field"><Label htmlFor={`${key}-url`}>Base URL</Label><Input id={`${key}-url`} value={draft.base_url} onChange={(event) => updateDraft(item, { base_url: event.target.value })} placeholder="https://api.example.com/v1" /></div>
            {usesSecrets ? <div className="provider-credentials"><div className="form-field"><Label htmlFor={`${key}-secret-id`}>Secret ID</Label><Input id={`${key}-secret-id`} type="password" value={draft.secret_id || ""} onChange={(event) => updateDraft(item, { secret_id: event.target.value })} placeholder={item.secret_id_masked || "输入 Secret ID"} autoComplete="new-password" /></div><div className="form-field"><Label htmlFor={`${key}-secret-key`}>Secret Key</Label><Input id={`${key}-secret-key`} type="password" value={draft.secret_key || ""} onChange={(event) => updateDraft(item, { secret_key: event.target.value })} placeholder={item.secret_key_masked || "输入 Secret Key"} autoComplete="new-password" /></div></div> : <div className="form-field"><Label htmlFor={`${key}-api-key`}>API Key</Label><Input id={`${key}-api-key`} type="password" value={draft.api_key || ""} onChange={(event) => updateDraft(item, { api_key: event.target.value })} placeholder={item.api_key_masked || "输入 API Key"} autoComplete="new-password" /></div>}
            <div className="provider-model-row"><div className="form-field"><Label htmlFor={`${key}-model`}>默认模型</Label>{draft.models.length ? <Select value={draft.default_model || draft.models[0]} onValueChange={(value) => updateDraft(item, { default_model: value })}><SelectTrigger id={`${key}-model`}><SelectValue placeholder="选择模型" /></SelectTrigger><SelectContent>{draft.models.map((model) => <SelectItem key={model} value={model}>{model}</SelectItem>)}</SelectContent></Select> : <Input id={`${key}-model`} value={draft.default_model} onChange={(event) => updateDraft(item, { default_model: event.target.value })} placeholder="输入模型 ID" />}</div><Button type="button" variant="outline" onClick={() => void discoverModels(item)} disabled={busy}><RefreshCw size={14} />拉取模型</Button></div>
            <div className="form-field"><Label htmlFor={`${key}-config`}>扩展配置（JSON）</Label><Textarea id={`${key}-config`} rows={5} value={draft.configText} onChange={(event) => updateDraft(item, { configText: event.target.value })} spellCheck={false} /></div>
            {item.last_test_message && <div className={item.last_test_status === "success" ? "provider-test provider-test-success" : "provider-test provider-test-failed"}><PlugZap size={14} /><span>{item.last_test_message}</span></div>}
            <div className="provider-actions"><Button type="button" onClick={() => void save(item)} disabled={busy}>{busy ? <Loader2 size={14} className="spin-icon" /> : <Save size={14} />}保存</Button><Button type="button" variant="outline" onClick={() => void test(item)} disabled={busy}><PlugZap size={14} />测试连接</Button>{item.source === "database" && <Button type="button" variant="ghost" onClick={() => setRestoreTarget(item)} disabled={busy}><RotateCcw size={14} />恢复环境配置</Button>}</div>
          </CardContent>
        </Card>
      }) : <Card><CardContent className="provider-empty">当前能力暂无渠道。</CardContent></Card>}
    </div>
    <Pagination page={page} pageSize={pageSize} total={filtered.length} disabled={loading} onPageChange={setPage} onPageSizeChange={setPageSize} />
    <Dialog open={Boolean(restoreTarget)} onOpenChange={(open) => { if (!open) setRestoreTarget(null) }}><DialogContent><DialogHeader><DialogTitle>恢复环境变量配置？</DialogTitle><DialogDescription>将删除 {restoreTarget?.label} 的数据库配置，运行时重新使用服务器环境变量。此操作不会删除环境变量。</DialogDescription></DialogHeader><DialogFooter><Button type="button" variant="outline" onClick={() => setRestoreTarget(null)}>取消</Button><Button type="button" variant="destructive" onClick={() => void restore()}>确认恢复</Button></DialogFooter></DialogContent></Dialog>
  </section>
}
