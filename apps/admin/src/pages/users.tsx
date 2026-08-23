import { useEffect, useState, type FormEvent } from "react"
import { Plus } from "lucide-react"
import { adminApi, type AdminUser } from "../api/client"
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
import { useToast } from "../components/ui/toast"

export function UsersPage() {
  const [items, setItems] = useState<AdminUser[]>([])
  const [loading, setLoading] = useState(false)
  const [open, setOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [total, setTotal] = useState(0)
  const { toast } = useToast()

  const load = async (targetPage = page, targetPageSize = pageSize) => {
    setLoading(true)
    try {
      const result = await adminApi.users(`?page=${targetPage}&page_size=${targetPageSize}`)
      const lastPage = Math.max(1, Math.ceil(result.pagination.total / targetPageSize))
      if (targetPage > lastPage) { setPage(lastPage); return }
      setItems(result.items); setTotal(result.pagination.total)
    } catch (error) { toast((error as Error).message, "destructive") } finally { setLoading(false) }
  }
  useEffect(() => { void load(page, pageSize) }, [page, pageSize])

  const create = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); const values = new FormData(event.currentTarget); setSaving(true)
    try { await adminApi.createUser({ username: values.get("username"), password: values.get("password"), role: values.get("role") }); toast("用户已创建"); setOpen(false); await load(page, pageSize) }
    catch (error) { toast((error as Error).message, "destructive") } finally { setSaving(false) }
  }
  const toggle = async (row: AdminUser) => { try { await adminApi.updateUser(row.id, { is_active: !row.is_active }); await load(page, pageSize) } catch (error) { toast((error as Error).message, "destructive") } }

  return <section className="page-section"><div className="page-heading"><div><h1>用户管理</h1><p>管理管理员和普通用户账号、角色及启用状态。</p></div><Button onClick={() => setOpen(true)}><Plus size={16} />创建用户</Button></div><Card className="content-card"><CardContent className="table-content"><Table><TableHeader><TableRow><TableHead>用户名</TableHead><TableHead>角色</TableHead><TableHead>状态</TableHead><TableHead>创建时间</TableHead></TableRow></TableHeader><TableBody>{loading ? <TableRow><TableCell colSpan={4} className="table-state">加载中…</TableCell></TableRow> : items.length ? items.map((row) => <TableRow key={row.id}><TableCell className="font-medium">{row.username}</TableCell><TableCell><Badge variant={row.role === "admin" ? "warning" : "secondary"}>{row.role === "admin" ? "管理员" : "普通用户"}</Badge></TableCell><TableCell><Switch checked={row.is_active} onCheckedChange={() => void toggle(row)} /><span className="switch-label">{row.is_active ? "已启用" : "已停用"}</span></TableCell><TableCell>{new Date(row.created_at).toLocaleString("zh-CN")}</TableCell></TableRow>) : <TableRow><TableCell colSpan={4} className="table-state">暂无用户</TableCell></TableRow>}</TableBody></Table><Pagination page={page} pageSize={pageSize} total={total} disabled={loading} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1) }} /></CardContent></Card><Dialog open={open} onOpenChange={setOpen}><DialogContent><DialogHeader><DialogTitle>创建用户</DialogTitle><DialogDescription>创建后可在列表中调整启用状态。</DialogDescription></DialogHeader><form id="create-user-form" onSubmit={create} className="dialog-form"><div className="form-field"><Label htmlFor="new-username">用户名</Label><Input id="new-username" name="username" required /></div><div className="form-field"><Label htmlFor="new-password">初始密码</Label><Input id="new-password" name="password" type="password" minLength={12} required /><small>密码至少 12 位</small></div><div className="form-field"><Label htmlFor="new-role">角色</Label><Select name="role" defaultValue="user"><SelectTrigger id="new-role"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="user">普通用户</SelectItem><SelectItem value="admin">管理员</SelectItem></SelectContent></Select></div></form><DialogFooter><Button type="button" variant="outline" onClick={() => setOpen(false)}>取消</Button><Button type="submit" form="create-user-form" disabled={saving}>{saving ? "创建中…" : "创建用户"}</Button></DialogFooter></DialogContent></Dialog></section>
}
