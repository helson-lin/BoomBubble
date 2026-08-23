import { useEffect, useState } from "react"
import { Search } from "lucide-react"
import { adminApi, type Asset } from "../api/client"
import { Badge } from "../components/ui/badge"
import { Button } from "../components/ui/button"
import { Card, CardContent } from "../components/ui/card"
import { Input } from "../components/ui/input"
import { Pagination } from "../components/ui/pagination"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../components/ui/table"
import { useToast } from "../components/ui/toast"

export function AssetsPage() {
  const [items, setItems] = useState<Asset[]>([])
  const [loading, setLoading] = useState(false)
  const [q, setQ] = useState("")
  const [appliedQ, setAppliedQ] = useState("")
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [total, setTotal] = useState(0)
  const { toast } = useToast()

  const load = async (targetPage = page, targetPageSize = pageSize, term = appliedQ) => {
    setLoading(true)
    try {
      const result = await adminApi.assets(`?page=${targetPage}&page_size=${targetPageSize}${term ? `&q=${encodeURIComponent(term)}` : ""}`)
      const lastPage = Math.max(1, Math.ceil(result.pagination.total / targetPageSize))
      if (targetPage > lastPage) { setPage(lastPage); return }
      setItems(result.items); setTotal(result.pagination.total)
    } catch (error) { toast((error as Error).message, "destructive") } finally { setLoading(false) }
  }
  useEffect(() => { void load(page, pageSize, appliedQ) }, [page, pageSize, appliedQ])
  const search = () => { const term = q.trim(); if (page === 1 && appliedQ === term) void load(1, pageSize, term); else { setAppliedQ(term); setPage(1) } }
  const toggle = async (row: Asset) => { try { await adminApi.updateAsset(row.id, { deleted: !row.deleted_at }); toast(row.deleted_at ? "素材已恢复" : "素材已删除"); await load(page, pageSize, appliedQ) } catch (error) { toast((error as Error).message, "destructive") } }

  return <section className="page-section"><div className="page-heading"><div><h1>素材管理</h1><p>查看用户上传和生成的素材，支持搜索与软删除。</p></div><form className="search-form" onSubmit={(event) => { event.preventDefault(); search() }}><Input value={q} onChange={(event) => setQ(event.target.value)} placeholder="搜索素材名称" aria-label="搜索素材名称" /><Button type="submit" variant="outline" size="icon" aria-label="搜索"><Search size={16} /></Button></form></div><Card className="content-card"><CardContent className="table-content"><Table><TableHeader><TableRow><TableHead>名称</TableHead><TableHead>类型</TableHead><TableHead>所有者</TableHead><TableHead>项目</TableHead><TableHead>状态</TableHead><TableHead>操作</TableHead></TableRow></TableHeader><TableBody>{loading ? <TableRow><TableCell colSpan={6} className="table-state">加载中…</TableCell></TableRow> : items.length ? items.map((row) => <TableRow key={row.id}><TableCell className="font-medium">{row.name}</TableCell><TableCell><Badge variant="secondary">{row.kind}</Badge></TableCell><TableCell>{row.owner_username || "未归属"}</TableCell><TableCell>{row.project_name || "未归属"}</TableCell><TableCell><Badge variant={row.deleted_at ? "destructive" : "success"}>{row.deleted_at ? "已删除" : "正常"}</Badge></TableCell><TableCell><Button variant="link" className={row.deleted_at ? "" : "danger-link"} onClick={() => void toggle(row)}>{row.deleted_at ? "恢复" : "删除"}</Button></TableCell></TableRow>) : <TableRow><TableCell colSpan={6} className="table-state">暂无素材</TableCell></TableRow>}</TableBody></Table><Pagination page={page} pageSize={pageSize} total={total} disabled={loading} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1) }} /></CardContent></Card></section>
}
