import { useEffect, useState } from "react"
import { FileText, Film, Image as ImageIcon, Music2, Play, Search } from "lucide-react"
import { adminApi, type Asset } from "../api/client"
import { Badge } from "../components/ui/badge"
import { Button } from "../components/ui/button"
import { Card, CardContent } from "../components/ui/card"
import { Input } from "../components/ui/input"
import { Pagination } from "../components/ui/pagination"
import { Select } from "../components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../components/ui/table"
import { useToast } from "../components/ui/toast"

const TYPE_LABELS: Record<string, string> = { image: "图片", video: "视频", audio: "TTS / 音频", document: "文档" }

function AssetPreview({ asset }: { asset: Asset }) {
  const [failed, setFailed] = useState(false)
  const mime = asset.mime_type || ""
  const isImage = asset.kind === "image" || mime.startsWith("image/")
  const isVideo = asset.kind === "video" || mime.startsWith("video/")
  const isAudio = asset.kind === "audio" || mime.startsWith("audio/")
  if (failed) return <div className="asset-preview-fallback">{isVideo ? <Film size={20} /> : isImage ? <ImageIcon size={20} /> : isAudio ? <Music2 size={20} /> : <FileText size={20} />}</div>
  if (isAudio) return <div className="asset-audio-preview"><Music2 size={16} aria-hidden /><audio controls preload="none" src={asset.preview_url} aria-label={`播放 ${asset.name}`} onError={() => setFailed(true)} /></div>
  if (isVideo) return <a className="asset-preview" href={asset.preview_url} target="_blank" rel="noreferrer" aria-label={`打开视频 ${asset.name}`}><img src={asset.poster_url || asset.preview_url} alt="" loading="lazy" onError={() => setFailed(true)} /><span className="asset-preview-play" aria-hidden><Play size={12} fill="currentColor" /></span></a>
  if (isImage) return <a className="asset-preview" href={asset.preview_url} target="_blank" rel="noreferrer" aria-label={`打开图片 ${asset.name}`}><img src={asset.preview_url} alt={asset.name} loading="lazy" onError={() => setFailed(true)} /></a>
  return <div className="asset-preview-fallback"><FileText size={20} /></div>
}

export function AssetsPage() {
  const [items, setItems] = useState<Asset[]>([])
  const [loading, setLoading] = useState(false)
  const [q, setQ] = useState("")
  const [appliedQ, setAppliedQ] = useState("")
  const [kind, setKind] = useState("")
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [total, setTotal] = useState(0)
  const { toast } = useToast()

  const load = async (targetPage = page, targetPageSize = pageSize, term = appliedQ, targetKind = kind) => {
    setLoading(true)
    try {
      const result = await adminApi.assets(`?page=${targetPage}&page_size=${targetPageSize}${term ? `&q=${encodeURIComponent(term)}` : ""}${targetKind ? `&kind=${encodeURIComponent(targetKind)}` : ""}`)
      const lastPage = Math.max(1, Math.ceil(result.pagination.total / targetPageSize))
      if (targetPage > lastPage) { setPage(lastPage); return }
      setItems(result.items); setTotal(result.pagination.total)
    } catch (error) { toast((error as Error).message, "destructive") } finally { setLoading(false) }
  }
  useEffect(() => { void load(page, pageSize, appliedQ, kind) }, [page, pageSize, appliedQ, kind])
  const search = () => { const term = q.trim(); if (page === 1 && appliedQ === term) void load(1, pageSize, term, kind); else { setAppliedQ(term); setPage(1) } }
  const toggle = async (row: Asset) => { try { await adminApi.updateAsset(row.id, { deleted: !row.deleted_at }); toast(row.deleted_at ? "素材已恢复" : "素材已删除"); await load(page, pageSize, appliedQ, kind) } catch (error) { toast((error as Error).message, "destructive") } }

  return <section className="page-section"><div className="page-heading"><div><h1>素材管理</h1><p>按类型查看图片、视频封面和 TTS 音频，支持搜索与软删除。</p></div><form className="asset-filter-form" onSubmit={(event) => { event.preventDefault(); search() }}><Select value={kind} onChange={(event) => { setKind(event.target.value); setPage(1) }} aria-label="按素材类型筛选"><option value="">全部类型</option><option value="image">图片</option><option value="video">视频</option><option value="audio">TTS / 音频</option><option value="document">文档</option></Select><div className="search-form"><Input value={q} onChange={(event) => setQ(event.target.value)} placeholder="搜索素材名称" aria-label="搜索素材名称" /><Button type="submit" variant="outline" size="icon" aria-label="搜索"><Search size={16} /></Button></div></form></div><Card className="content-card"><CardContent className="table-content"><Table><TableHeader><TableRow><TableHead>预览</TableHead><TableHead>名称</TableHead><TableHead>类型</TableHead><TableHead>所有者</TableHead><TableHead>项目</TableHead><TableHead>状态</TableHead><TableHead>操作</TableHead></TableRow></TableHeader><TableBody>{loading ? <TableRow><TableCell colSpan={7} className="table-state">加载中…</TableCell></TableRow> : items.length ? items.map((row) => <TableRow key={row.id}><TableCell><AssetPreview asset={row} /></TableCell><TableCell className="font-medium asset-name-cell">{row.name}</TableCell><TableCell><Badge variant="secondary">{TYPE_LABELS[row.kind] || row.kind}</Badge></TableCell><TableCell>{row.owner_username || "未归属"}</TableCell><TableCell>{row.project_name || "未归属"}</TableCell><TableCell><Badge variant={row.deleted_at ? "destructive" : "success"}>{row.deleted_at ? "已删除" : "正常"}</Badge></TableCell><TableCell><Button variant="link" className={row.deleted_at ? "" : "danger-link"} onClick={() => void toggle(row)}>{row.deleted_at ? "恢复" : "删除"}</Button></TableCell></TableRow>) : <TableRow><TableCell colSpan={7} className="table-state">当前条件下暂无素材</TableCell></TableRow>}</TableBody></Table><Pagination page={page} pageSize={pageSize} total={total} disabled={loading} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1) }} /></CardContent></Card></section>
}
