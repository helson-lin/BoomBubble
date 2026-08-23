import { useEffect, useState } from "react"
import { FileText, Film, Image as ImageIcon, Music2, Play, Search } from "lucide-react"
import { toast } from "sonner"
import { adminApi, type Asset } from "../api/client"
import { ConfirmActionDialog } from "../components/confirm-action-dialog"
import { Badge } from "../components/ui/badge"
import { Button } from "../components/ui/button"
import { Card, CardContent } from "../components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../components/ui/dialog"
import { Input } from "../components/ui/input"
import { Pagination } from "../components/ui/pagination"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../components/ui/table"

const TYPE_LABELS: Record<string, string> = { image: "图片", video: "视频", audio: "TTS / 音频", document: "文档" }
const isVideoAsset = (asset: Asset) => asset.kind === "video" || (asset.mime_type || "").startsWith("video/")

function AssetPreview({ asset, onPreview }: { asset: Asset; onPreview: (asset: Asset) => void }) {
  const [failed, setFailed] = useState(false)
  const mime = asset.mime_type || ""
  const isImage = asset.kind === "image" || mime.startsWith("image/")
  const isVideo = isVideoAsset(asset)
  const isAudio = asset.kind === "audio" || mime.startsWith("audio/")
  if (failed) return <div className="asset-preview-fallback">{isVideo ? <Film size={20} /> : isImage ? <ImageIcon size={20} /> : isAudio ? <Music2 size={20} /> : <FileText size={20} />}</div>
  if (isAudio) return <div className="asset-audio-preview"><Music2 size={16} aria-hidden /><audio controls preload="none" src={asset.preview_url} aria-label={`播放 ${asset.name}`} onError={() => setFailed(true)} /></div>
  if (isVideo) return <Button type="button" variant="ghost" className="asset-preview asset-preview-video" onClick={() => onPreview(asset)} aria-label={`全屏预览视频 ${asset.name}`}><img src={asset.poster_url || asset.preview_url} alt="" loading="lazy" onError={() => setFailed(true)} /><span className="asset-preview-play" aria-hidden><Play size={12} fill="currentColor" /></span></Button>
  if (isImage) return <Button type="button" variant="ghost" className="asset-preview asset-preview-image" onClick={() => onPreview(asset)} aria-label={`全屏预览图片 ${asset.name}`}><img src={asset.preview_url} alt={asset.name} loading="lazy" onError={() => setFailed(true)} /></Button>
  return <div className="asset-preview-fallback"><FileText size={20} /></div>
}

export function AssetsPage() {
  const [items, setItems] = useState<Asset[]>([])
  const [loading, setLoading] = useState(false)
  const [q, setQ] = useState("")
  const [appliedQ, setAppliedQ] = useState("")
  const [kind, setKind] = useState("all")
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [total, setTotal] = useState(0)
  const [previewAsset, setPreviewAsset] = useState<Asset | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Asset | null>(null)
  const [actionPending, setActionPending] = useState(false)

  const load = async (targetPage = page, targetPageSize = pageSize, term = appliedQ, targetKind = kind) => {
    setLoading(true)
    try {
      const result = await adminApi.assets(`?page=${targetPage}&page_size=${targetPageSize}${term ? `&q=${encodeURIComponent(term)}` : ""}${targetKind !== "all" ? `&kind=${encodeURIComponent(targetKind)}` : ""}`)
      const lastPage = Math.max(1, Math.ceil(result.pagination.total / targetPageSize))
      if (targetPage > lastPage) { setPage(lastPage); return }
      setItems(result.items)
      setTotal(result.pagination.total)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void load(page, pageSize, appliedQ, kind) }, [page, pageSize, appliedQ, kind])

  const search = () => {
    const term = q.trim()
    if (page === 1 && appliedQ === term) void load(1, pageSize, term, kind)
    else { setAppliedQ(term); setPage(1) }
  }

  const toggle = async (row: Asset) => {
    setActionPending(true)
    try {
      await adminApi.updateAsset(row.id, { deleted: !row.deleted_at })
      toast.success(row.deleted_at ? "素材已恢复" : "素材已删除")
      setDeleteTarget(null)
      await load(page, pageSize, appliedQ, kind)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setActionPending(false)
    }
  }

  return (
    <section className="page-section">
      <div className="page-heading">
        <div><h1>素材管理</h1><p>按类型查看图片、视频封面和 TTS 音频，支持搜索与软删除。</p></div>
        <form className="asset-filter-form" onSubmit={(event) => { event.preventDefault(); search() }}>
          <Select value={kind} onValueChange={(value) => { setKind(value); setPage(1) }}><SelectTrigger aria-label="按素材类型筛选"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">全部类型</SelectItem><SelectItem value="image">图片</SelectItem><SelectItem value="video">视频</SelectItem><SelectItem value="audio">TTS / 音频</SelectItem><SelectItem value="document">文档</SelectItem></SelectContent></Select>
          <div className="search-form"><Input value={q} onChange={(event) => setQ(event.target.value)} placeholder="搜索素材名称" aria-label="搜索素材名称" /><Button type="submit" variant="outline" size="icon" aria-label="搜索"><Search size={16} /></Button></div>
        </form>
      </div>

      <Card className="content-card"><CardContent className="table-content">
        <Table><TableHeader><TableRow><TableHead>预览</TableHead><TableHead>名称</TableHead><TableHead>类型</TableHead><TableHead>所有者</TableHead><TableHead>项目</TableHead><TableHead>状态</TableHead><TableHead>操作</TableHead></TableRow></TableHeader>
          <TableBody>{loading ? <TableRow><TableCell colSpan={7} className="table-state">加载中…</TableCell></TableRow> : items.length ? items.map((row) => <TableRow key={row.id}>
            <TableCell><AssetPreview asset={row} onPreview={setPreviewAsset} /></TableCell>
            <TableCell className="font-medium asset-name-cell">{row.name}</TableCell>
            <TableCell><Badge variant="secondary">{TYPE_LABELS[row.kind] || row.kind}</Badge></TableCell>
            <TableCell>{row.owner_username || "未归属"}</TableCell>
            <TableCell>{row.project_name || "未归属"}</TableCell>
            <TableCell><Badge variant={row.deleted_at ? "destructive" : "success"}>{row.deleted_at ? "已删除" : "正常"}</Badge></TableCell>
            <TableCell><Button variant="link" className={row.deleted_at ? "" : "danger-link"} disabled={actionPending} onClick={() => { if (row.deleted_at) void toggle(row); else setDeleteTarget(row) }}>{row.deleted_at ? "恢复" : "删除"}</Button></TableCell>
          </TableRow>) : <TableRow><TableCell colSpan={7} className="table-state">当前条件下暂无素材</TableCell></TableRow>}</TableBody>
        </Table>
        <Pagination page={page} pageSize={pageSize} total={total} disabled={loading} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1) }} />
      </CardContent></Card>

      <Dialog open={Boolean(previewAsset)} onOpenChange={(nextOpen) => { if (!nextOpen) setPreviewAsset(null) }}>
        <DialogContent className="asset-preview-dialog"><DialogHeader className="asset-preview-dialog-head"><DialogTitle>{previewAsset?.name || "素材预览"}</DialogTitle><DialogDescription>{previewAsset ? TYPE_LABELS[previewAsset.kind] || previewAsset.kind : ""}</DialogDescription></DialogHeader><div className="asset-preview-stage">{previewAsset && (isVideoAsset(previewAsset) ? <video key={previewAsset.id} src={previewAsset.preview_url} poster={previewAsset.poster_url || undefined} controls autoPlay playsInline preload="metadata" /> : <img key={previewAsset.id} src={previewAsset.preview_url} alt={previewAsset.name} />)}</div></DialogContent>
      </Dialog>

      <ConfirmActionDialog
        open={Boolean(deleteTarget)}
        title="删除素材？"
        description={<>删除“{deleteTarget?.name}”后，客户端将无法继续访问该素材。该操作为软删除，之后仍可在管理端恢复。</>}
        confirmLabel="确认删除"
        pendingLabel="删除中…"
        pending={actionPending}
        onOpenChange={(open) => { if (!open) setDeleteTarget(null) }}
        onConfirm={() => { if (deleteTarget) void toggle(deleteTarget) }}
      />
    </section>
  )
}
