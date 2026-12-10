import { useEffect, useState, type FormEvent } from "react"
import { Pencil, Plus, Search } from "lucide-react"
import { toast } from "sonner"
import { adminApi, type AdminUser } from "../api/client"
import { ConfirmActionDialog } from "../components/confirm-action-dialog"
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

export function UsersPage() {
  const [items, setItems] = useState<AdminUser[]>([])
  const [loading, setLoading] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [editing, setEditing] = useState<AdminUser | null>(null)
  const [deactivateTarget, setDeactivateTarget] = useState<AdminUser | null>(null)
  const [saving, setSaving] = useState(false)
  const [statusPending, setStatusPending] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [total, setTotal] = useState(0)
  const [queryInput, setQueryInput] = useState("")
  const [query, setQuery] = useState("")
  const [role, setRole] = useState("all")

  const load = async (targetPage = page, targetPageSize = pageSize) => {
    setLoading(true)
    try {
      const params = new URLSearchParams({ page: String(targetPage), page_size: String(targetPageSize) })
      if (query) params.set("q", query)
      if (role !== "all") params.set("role", role)
      const result = await adminApi.users(`?${params.toString()}`)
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

  useEffect(() => { void load(page, pageSize) }, [page, pageSize, query, role])

  const create = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    setSaving(true)
    try {
      await adminApi.createUser({ username: values.get("username"), email: values.get("email"), password: values.get("password"), role: values.get("role") })
      toast.success("用户已创建")
      setCreateOpen(false)
      await load(page, pageSize)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!editing) return
    const values = new FormData(event.currentTarget)
    const password = String(values.get("password") || "")
    setSaving(true)
    try {
      await adminApi.updateUser(editing.id, { email: values.get("email"), role: values.get("role"), ...(password ? { password } : {}) })
      toast.success(password ? "用户资料已更新，旧会话已撤销" : "用户资料已更新")
      setEditing(null)
      await load(page, pageSize)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const toggle = async (row: AdminUser) => {
    setStatusPending(true)
    try {
      await adminApi.updateUser(row.id, { is_active: !row.is_active })
      toast.success(row.is_active ? "用户已停用，旧会话已撤销" : "用户已启用")
      setDeactivateTarget(null)
      await load(page, pageSize)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setStatusPending(false)
    }
  }

  return (
    <section className="page-section">
      <div className="page-heading">
        <div><h1>用户管理</h1><p>管理账号邮箱、全局角色、登录状态和密码重置。</p></div>
        <div className="page-actions">
          <form className="search-form" onSubmit={(event) => { event.preventDefault(); setPage(1); setQuery(queryInput.trim()) }}>
            <Input value={queryInput} onChange={(event) => setQueryInput(event.target.value)} placeholder="搜索用户名或邮箱" aria-label="搜索用户名或邮箱" />
            <Button type="submit" variant="outline" size="icon" aria-label="搜索"><Search size={16} /></Button>
          </form>
          <Select value={role} onValueChange={(value) => { setRole(value); setPage(1) }}>
            <SelectTrigger className="filter-select" aria-label="按全局角色筛选"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="all">全部角色</SelectItem><SelectItem value="admin">管理员</SelectItem><SelectItem value="user">普通用户</SelectItem></SelectContent>
          </Select>
          <Button onClick={() => setCreateOpen(true)}><Plus size={16} />创建用户</Button>
        </div>
      </div>
      <Card className="content-card"><CardContent className="table-content">
        <Table><TableHeader><TableRow><TableHead>用户名</TableHead><TableHead>邮箱</TableHead><TableHead>角色</TableHead><TableHead>状态</TableHead><TableHead>创建时间</TableHead><TableHead>操作</TableHead></TableRow></TableHeader>
          <TableBody>{loading ? <TableRow><TableCell colSpan={6} className="table-state">加载中…</TableCell></TableRow> : items.length ? items.map((row) => <TableRow key={row.id}>
            <TableCell className="font-medium">{row.username}</TableCell>
            <TableCell className="asset-name-cell">{row.email || "未设置"}</TableCell>
            <TableCell><Badge variant={row.role === "admin" ? "warning" : "secondary"}>{row.role === "admin" ? "管理员" : "普通用户"}</Badge></TableCell>
            <TableCell><Switch checked={row.is_active} disabled={statusPending} onCheckedChange={() => { if (row.is_active) setDeactivateTarget(row); else void toggle(row) }} aria-label={`${row.is_active ? "停用" : "启用"} ${row.username}`} /><span className="switch-label">{row.is_active ? "已启用" : "已停用"}</span></TableCell>
            <TableCell>{new Date(row.created_at).toLocaleString("zh-CN")}</TableCell>
            <TableCell><Button variant="ghost" size="icon" aria-label={`编辑 ${row.username}`} onClick={() => setEditing(row)}><Pencil size={15} /></Button></TableCell>
          </TableRow>) : <TableRow><TableCell colSpan={6} className="table-state">当前条件下暂无用户</TableCell></TableRow>}</TableBody>
        </Table>
        <Pagination page={page} pageSize={pageSize} total={total} disabled={loading} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1) }} />
      </CardContent></Card>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}><DialogContent><DialogHeader><DialogTitle>创建用户</DialogTitle><DialogDescription>邮箱用于账号识别和登录，创建后可调整角色与状态。</DialogDescription></DialogHeader>
        <form id="create-user-form" onSubmit={create} className="dialog-form">
          <div className="form-field"><Label htmlFor="new-username">用户名</Label><Input id="new-username" name="username" maxLength={120} autoComplete="off" required /></div>
          <div className="form-field"><Label htmlFor="new-email">邮箱</Label><Input id="new-email" name="email" type="email" maxLength={320} autoComplete="email" required /></div>
          <div className="form-field"><Label htmlFor="new-password">初始密码</Label><Input id="new-password" name="password" type="password" minLength={12} maxLength={500} autoComplete="new-password" required /><small>密码至少 12 位</small></div>
          <div className="form-field"><Label htmlFor="new-role">全局角色</Label><Select name="role" defaultValue="user"><SelectTrigger id="new-role"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="user">普通用户</SelectItem><SelectItem value="admin">管理员</SelectItem></SelectContent></Select></div>
        </form>
        <DialogFooter><Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>取消</Button><Button type="submit" form="create-user-form" disabled={saving}>{saving ? "创建中…" : "创建用户"}</Button></DialogFooter>
      </DialogContent></Dialog>

      <Dialog open={Boolean(editing)} onOpenChange={(open) => { if (!open) setEditing(null) }}><DialogContent key={editing?.id}><DialogHeader><DialogTitle>编辑用户</DialogTitle><DialogDescription>修改密码会立即撤销该用户的全部旧会话。</DialogDescription></DialogHeader>
        {editing && <form id="edit-user-form" onSubmit={save} className="dialog-form">
          <div className="form-field"><Label>用户名</Label><Input value={editing.username} disabled /></div>
          <div className="form-field"><Label htmlFor="edit-email">邮箱</Label><Input id="edit-email" name="email" type="email" maxLength={320} defaultValue={editing.email || ""} required /></div>
          <div className="form-field"><Label htmlFor="edit-role">全局角色</Label><Select name="role" defaultValue={editing.role}><SelectTrigger id="edit-role"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="user">普通用户</SelectItem><SelectItem value="admin">管理员</SelectItem></SelectContent></Select></div>
          <div className="form-field"><Label htmlFor="edit-password">重置密码</Label><Input id="edit-password" name="password" type="password" minLength={12} maxLength={500} autoComplete="new-password" placeholder="留空则不修改" /><small>填写后，该用户需要重新登录</small></div>
        </form>}
        <DialogFooter><Button type="button" variant="outline" onClick={() => setEditing(null)}>取消</Button><Button type="submit" form="edit-user-form" disabled={saving}>{saving ? "保存中…" : "保存修改"}</Button></DialogFooter>
      </DialogContent></Dialog>

      <ConfirmActionDialog
        open={Boolean(deactivateTarget)}
        title="停用用户？"
        description={<>停用“{deactivateTarget?.username}”后，该用户将立即无法登录，全部旧会话也会被撤销。</>}
        confirmLabel="确认停用"
        pendingLabel="停用中…"
        pending={statusPending}
        onOpenChange={(open) => { if (!open) setDeactivateTarget(null) }}
        onConfirm={() => { if (deactivateTarget) void toggle(deactivateTarget) }}
      />
    </section>
  )
}
