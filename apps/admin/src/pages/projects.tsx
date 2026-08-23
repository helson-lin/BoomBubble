import { useEffect, useState } from "react"
import { adminApi, type Project } from "../api/client"
import { Badge } from "../components/ui/badge"
import { Card, CardContent } from "../components/ui/card"
import { Pagination } from "../components/ui/pagination"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../components/ui/table"
import { useToast } from "../components/ui/toast"

export function ProjectsPage() {
  const [items, setItems] = useState<Project[]>([])
  const [loading, setLoading] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [total, setTotal] = useState(0)
  const { toast } = useToast()

  const load = async (targetPage = page, targetPageSize = pageSize) => {
    setLoading(true)
    try {
      const result = await adminApi.projects(`?page=${targetPage}&page_size=${targetPageSize}`)
      const lastPage = Math.max(1, Math.ceil(result.pagination.total / targetPageSize))
      if (targetPage > lastPage) { setPage(lastPage); return }
      setItems(result.items); setTotal(result.pagination.total)
    } catch (error) { toast((error as Error).message, "destructive") } finally { setLoading(false) }
  }
  useEffect(() => { void load(page, pageSize) }, [page, pageSize])
  const update = async (row: Project, status: string) => { try { await adminApi.updateProject(row.id, { status }); toast("项目状态已更新"); await load(page, pageSize) } catch (error) { toast((error as Error).message, "destructive") } }

  return <section className="page-section"><div className="page-heading"><div><h1>项目管理</h1><p>查看项目归属、成员数量和生命周期状态。</p></div></div><Card className="content-card"><CardContent className="table-content"><Table><TableHeader><TableRow><TableHead>项目名称</TableHead><TableHead>所有者</TableHead><TableHead>成员</TableHead><TableHead>状态</TableHead><TableHead>操作</TableHead></TableRow></TableHeader><TableBody>{loading ? <TableRow><TableCell colSpan={5} className="table-state">加载中…</TableCell></TableRow> : items.length ? items.map((row) => <TableRow key={row.id}><TableCell className="font-medium">{row.name}</TableCell><TableCell>{row.owner_username || "未归属"}</TableCell><TableCell>{row.member_count}</TableCell><TableCell><Badge variant={row.status === "active" ? "success" : row.status === "suspended" ? "destructive" : "secondary"}>{row.status}</Badge></TableCell><TableCell><Select value={row.status} onValueChange={(status) => void update(row, status)}><SelectTrigger className="status-select" aria-label={`更新 ${row.name} 状态`}><SelectValue /></SelectTrigger><SelectContent><SelectItem value="active">启用</SelectItem><SelectItem value="archived">归档</SelectItem><SelectItem value="suspended">暂停</SelectItem></SelectContent></Select></TableCell></TableRow>) : <TableRow><TableCell colSpan={5} className="table-state">暂无项目</TableCell></TableRow>}</TableBody></Table><Pagination page={page} pageSize={pageSize} total={total} disabled={loading} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1) }} /></CardContent></Card></section>
}
