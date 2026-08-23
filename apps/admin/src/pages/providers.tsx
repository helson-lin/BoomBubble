import { useEffect, useMemo, useState } from "react"
import {
  Bot,
  ImageIcon,
  Loader2,
  PlugZap,
  RefreshCw,
  RotateCcw,
  Save,
  Settings2,
  Sparkles,
  Video,
  Volume2,
  type LucideIcon,
} from "lucide-react"
import { toast } from "sonner"
import { adminApi, type ProviderCapability, type ProviderConfig, type ProviderConfigPatch } from "../api/client"
import { Badge } from "../components/ui/badge"
import { Button } from "../components/ui/button"
import { Card, CardContent } from "../components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "../components/ui/dialog"
import { Input } from "../components/ui/input"
import { Label } from "../components/ui/label"
import { Pagination } from "../components/ui/pagination"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../components/ui/select"
import { Switch } from "../components/ui/switch"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../components/ui/table"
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

function statusFor(item: ProviderConfig) {
  if (item.available) return { label: "可用", variant: "success" as const }
  if (item.configured) return { label: "待测试", variant: "warning" as const }
  return { label: "未配置", variant: "secondary" as const }
}

function formatTestTime(value?: string | null) {
  if (!value) return "尚未测试"
  return new Date(value).toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" })
}

export function ProvidersPage() {
  const [items, setItems] = useState<ProviderConfig[]>([])
  const [loading, setLoading] = useState(false)
  const [activeCapability, setActiveCapability] = useState<ProviderCapability>("llm")
  const [drafts, setDrafts] = useState<Record<string, Draft>>({})
  const [busyKey, setBusyKey] = useState<string | null>(null)
  const [editTarget, setEditTarget] = useState<ProviderConfig | null>(null)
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
      setEditTarget(null)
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
      setEditTarget(null)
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

  const editDraft = editTarget ? draftFor(editTarget) : null
  const editKey = editTarget ? itemKey(editTarget) : ""
  const editBusy = Boolean(editTarget && busyKey === editKey)
  const usesSecrets = Boolean(editTarget?.provider === "tencent" && ["video", "tts"].includes(editTarget.capability))

  return (
    <section className="page-section">
      <div className="page-heading">
        <div><h1>模型渠道</h1><p>统一管理 Agent、生图、生视频、素材处理与配音渠道。客户端只能使用已启用并测试通过的模型。</p></div>
        <Button type="button" variant="outline" onClick={() => void load()} disabled={loading}><RefreshCw size={15} className={loading ? "spin-icon" : ""} />刷新</Button>
      </div>

      <div className="provider-capability-tabs" role="tablist" aria-label="模型能力">
        {CAPABILITIES.map(({ value, label, Icon }) => (
          <Button key={value} type="button" role="tab" aria-selected={activeCapability === value} variant={activeCapability === value ? "default" : "outline"} onClick={() => setActiveCapability(value)}>
            <Icon size={15} />{label}
          </Button>
        ))}
      </div>

      <Card className="content-card provider-table-card"><CardContent className="table-content">
        <Table>
          <TableHeader><TableRow><TableHead>渠道</TableHead><TableHead>状态</TableHead><TableHead>默认模型</TableHead><TableHead>配置来源</TableHead><TableHead>最近测试</TableHead><TableHead>操作</TableHead></TableRow></TableHeader>
          <TableBody>
            {loading ? <TableRow><TableCell colSpan={6} className="table-state"><span className="provider-loading"><Loader2 size={16} className="spin-icon" />加载渠道配置…</span></TableCell></TableRow> : visible.length ? visible.map((item) => {
              const key = itemKey(item)
              const status = statusFor(item)
              return (
                <TableRow key={key}>
                  <TableCell><div className="provider-channel"><strong>{item.label}</strong><span>{item.provider} · v{item.version}</span></div></TableCell>
                  <TableCell><div className="provider-status"><Badge variant={status.variant}>{status.label}</Badge>{item.enabled && <Badge variant="secondary">已启用</Badge>}{item.is_default && <Badge variant="warning">默认</Badge>}</div></TableCell>
                  <TableCell><span className="provider-model" title={item.default_model || undefined}>{item.default_model || "未设置"}</span></TableCell>
                  <TableCell>{item.source === "database" ? "管理端配置" : "环境变量"}</TableCell>
                  <TableCell><div className="provider-test-summary"><span className={item.last_test_status === "success" ? "provider-test-dot provider-test-dot-success" : item.last_test_status === "failed" ? "provider-test-dot provider-test-dot-failed" : "provider-test-dot"} aria-hidden="true" /><span>{formatTestTime(item.last_test_at)}</span></div></TableCell>
                  <TableCell><Button type="button" variant="outline" size="sm" onClick={() => setEditTarget(item)}><Settings2 size={14} />配置</Button></TableCell>
                </TableRow>
              )
            }) : <TableRow><TableCell colSpan={6} className="table-state">当前能力暂无渠道</TableCell></TableRow>}
          </TableBody>
        </Table>
        <Pagination page={page} pageSize={pageSize} total={filtered.length} disabled={loading} onPageChange={setPage} onPageSizeChange={setPageSize} />
      </CardContent></Card>

      <Dialog open={Boolean(editTarget)} onOpenChange={(open) => { if (!open && !editBusy) setEditTarget(null) }}>
        <DialogContent className="provider-dialog">
          {editTarget && editDraft && <>
            <DialogHeader className="provider-dialog-header">
              <div><DialogTitle>配置 · {editTarget.label}</DialogTitle><DialogDescription>{editTarget.provider} · v{editTarget.version} · {editTarget.source === "database" ? "管理端配置" : "环境变量"}</DialogDescription></div>
              <div className="provider-status"><Badge variant={statusFor(editTarget).variant}>{statusFor(editTarget).label}</Badge>{editTarget.is_default && <Badge variant="warning">默认</Badge>}</div>
            </DialogHeader>

            <div className="provider-dialog-body">
              <div className="provider-switches">
                <Label><Switch checked={editDraft.enabled} onCheckedChange={(checked) => updateDraft(editTarget, { enabled: checked })} disabled={editBusy} />启用渠道</Label>
                <Label><Switch checked={editDraft.is_default} onCheckedChange={(checked) => updateDraft(editTarget, { is_default: checked })} disabled={editBusy} />设为默认</Label>
              </div>

              <div className="form-field"><Label htmlFor={`${editKey}-url`}>Base URL</Label><Input id={`${editKey}-url`} value={editDraft.base_url} onChange={(event) => updateDraft(editTarget, { base_url: event.target.value })} placeholder="https://api.example.com/v1" disabled={editBusy} /></div>

              {usesSecrets ? <div className="provider-credentials">
                <div className="form-field"><Label htmlFor={`${editKey}-secret-id`}>Secret ID</Label><Input id={`${editKey}-secret-id`} type="password" value={editDraft.secret_id || ""} onChange={(event) => updateDraft(editTarget, { secret_id: event.target.value })} placeholder={editTarget.secret_id_masked || "输入 Secret ID"} autoComplete="new-password" disabled={editBusy} /></div>
                <div className="form-field"><Label htmlFor={`${editKey}-secret-key`}>Secret Key</Label><Input id={`${editKey}-secret-key`} type="password" value={editDraft.secret_key || ""} onChange={(event) => updateDraft(editTarget, { secret_key: event.target.value })} placeholder={editTarget.secret_key_masked || "输入 Secret Key"} autoComplete="new-password" disabled={editBusy} /></div>
              </div> : <div className="form-field"><Label htmlFor={`${editKey}-api-key`}>API Key</Label><Input id={`${editKey}-api-key`} type="password" value={editDraft.api_key || ""} onChange={(event) => updateDraft(editTarget, { api_key: event.target.value })} placeholder={editTarget.api_key_masked || "输入 API Key"} autoComplete="new-password" disabled={editBusy} /></div>}

              <div className="provider-model-row">
                <div className="form-field"><Label htmlFor={`${editKey}-model`}>默认模型</Label>{editDraft.models.length ? <Select value={editDraft.default_model || editDraft.models[0]} onValueChange={(value) => updateDraft(editTarget, { default_model: value })} disabled={editBusy}><SelectTrigger id={`${editKey}-model`}><SelectValue placeholder="选择模型" /></SelectTrigger><SelectContent>{editDraft.models.map((model) => <SelectItem key={model} value={model}>{model}</SelectItem>)}</SelectContent></Select> : <Input id={`${editKey}-model`} value={editDraft.default_model} onChange={(event) => updateDraft(editTarget, { default_model: event.target.value })} placeholder="输入模型 ID" disabled={editBusy} />}</div>
                <Button type="button" variant="outline" onClick={() => void discoverModels(editTarget)} disabled={editBusy}><RefreshCw size={14} />拉取模型</Button>
              </div>

              <div className="form-field"><Label htmlFor={`${editKey}-config`}>扩展配置（JSON）</Label><Textarea id={`${editKey}-config`} rows={5} value={editDraft.configText} onChange={(event) => updateDraft(editTarget, { configText: event.target.value })} spellCheck={false} disabled={editBusy} /></div>

              {editTarget.last_test_message && <div className={editTarget.last_test_status === "success" ? "provider-test provider-test-success" : "provider-test provider-test-failed"}><PlugZap size={14} /><span><strong>{formatTestTime(editTarget.last_test_at)}</strong>{editTarget.last_test_message}</span></div>}
            </div>

            <DialogFooter className="provider-dialog-footer">
              {editTarget.source === "database" && <Button type="button" variant="ghost" className="provider-restore-button" onClick={() => { setEditTarget(null); setRestoreTarget(editTarget) }} disabled={editBusy}><RotateCcw size={14} />恢复环境配置</Button>}
              <Button type="button" variant="outline" onClick={() => void test(editTarget)} disabled={editBusy}><PlugZap size={14} />测试连接</Button>
              <Button type="button" onClick={() => void save(editTarget)} disabled={editBusy}>{editBusy ? <Loader2 size={14} className="spin-icon" /> : <Save size={14} />}保存配置</Button>
            </DialogFooter>
          </>}
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(restoreTarget)} onOpenChange={(open) => { if (!open) setRestoreTarget(null) }}>
        <DialogContent><DialogHeader><DialogTitle>恢复环境变量配置？</DialogTitle><DialogDescription>将删除 {restoreTarget?.label} 的数据库配置，运行时重新使用服务器环境变量。此操作不会删除环境变量。</DialogDescription></DialogHeader><DialogFooter><Button type="button" variant="outline" onClick={() => setRestoreTarget(null)}>取消</Button><Button type="button" variant="destructive" onClick={() => void restore()}>确认恢复</Button></DialogFooter></DialogContent>
      </Dialog>
    </section>
  )
}
