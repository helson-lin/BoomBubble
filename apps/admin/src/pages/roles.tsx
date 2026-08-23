import { useEffect, useMemo, useState } from "react"
import { adminApi, type Role } from "../api/client"
import { Badge } from "../components/ui/badge"
import { Card, CardContent } from "../components/ui/card"
import { Pagination } from "../components/ui/pagination"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../components/ui/table"
import { useToast } from "../components/ui/toast"

export function RolesPage() {
  const [items, setItems] = useState<Role[]>([])
  const [loading, setLoading] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const { toast } = useToast()
  useEffect(() => { setLoading(true); void adminApi.roles().then(setItems).catch((error) => toast((error as Error).message, "destructive")).finally(() => setLoading(false)) }, [])
  const visibleItems = useMemo(() => items.slice((page - 1) * pageSize, page * pageSize), [items, page, pageSize])
  useEffect(() => { const lastPage = Math.max(1, Math.ceil(items.length / pageSize)); if (page > lastPage) setPage(lastPage) }, [items.length, page, pageSize])
  return <section className="page-section"><div className="page-heading"><div><h1>角色管理</h1><p>当前采用受控角色目录，角色分配在用户管理中完成。</p></div></div><Card className="content-card"><CardContent className="table-content"><Table><TableHeader><TableRow><TableHead>角色</TableHead><TableHead>标识</TableHead><TableHead>说明</TableHead><TableHead>用户数</TableHead></TableRow></TableHeader><TableBody>{loading ? <TableRow><TableCell colSpan={4} className="table-state">加载中…</TableCell></TableRow> : visibleItems.length ? visibleItems.map((row) => <TableRow key={row.name}><TableCell><Badge variant={row.name === "admin" ? "warning" : "secondary"}>{row.label}</Badge></TableCell><TableCell className="font-mono">{row.name}</TableCell><TableCell>{row.description}</TableCell><TableCell>{row.user_count}</TableCell></TableRow>) : <TableRow><TableCell colSpan={4} className="table-state">暂无角色</TableCell></TableRow>}</TableBody></Table><Pagination page={page} pageSize={pageSize} total={items.length} disabled={loading} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1) }} /></CardContent></Card></section>
}
