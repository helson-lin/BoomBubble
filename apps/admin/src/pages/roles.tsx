import { useEffect, useMemo, useState } from "react"
import { toast } from "sonner"
import { adminApi, type Role } from "../api/client"
import { Badge } from "../components/ui/badge"
import { Card, CardContent } from "../components/ui/card"
import { Pagination } from "../components/ui/pagination"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../components/ui/table"

export function RolesPage() {
  const [items, setItems] = useState<Role[]>([])
  const [loading, setLoading] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)

  useEffect(() => {
    setLoading(true)
    void adminApi.roles().then(setItems).catch((error) => toast.error((error as Error).message)).finally(() => setLoading(false))
  }, [])
  const visibleItems = useMemo(() => items.slice((page - 1) * pageSize, page * pageSize), [items, page, pageSize])
  useEffect(() => { const lastPage = Math.max(1, Math.ceil(items.length / pageSize)); if (page > lastPage) setPage(lastPage) }, [items.length, page, pageSize])

  return <section className="page-section"><div className="page-heading"><div><h1>角色与权限</h1><p>系统角色控制管理能力，项目角色控制单个项目的读取和写入范围。</p></div></div><Card className="content-card"><CardContent className="table-content"><Table><TableHeader><TableRow><TableHead>角色</TableHead><TableHead>作用域</TableHead><TableHead>说明</TableHead><TableHead>权限</TableHead><TableHead>用户数</TableHead></TableRow></TableHeader><TableBody>{loading ? <TableRow><TableCell colSpan={5} className="table-state">加载中…</TableCell></TableRow> : visibleItems.length ? visibleItems.map((row) => <TableRow key={`${row.scope}:${row.name}`}><TableCell><Badge variant={row.name === "admin" || row.name === "owner" ? "warning" : "secondary"}>{row.label}</Badge></TableCell><TableCell>{row.scope === "system" ? "系统" : "项目"}</TableCell><TableCell>{row.description}</TableCell><TableCell><div className="permission-list">{row.permissions.map((permission) => <Badge key={permission} variant="secondary">{permission}</Badge>)}</div></TableCell><TableCell>{row.user_count}</TableCell></TableRow>) : <TableRow><TableCell colSpan={5} className="table-state">暂无角色</TableCell></TableRow>}</TableBody></Table><Pagination page={page} pageSize={pageSize} total={items.length} disabled={loading} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1) }} /></CardContent></Card></section>
}
