import { useEffect, useState, type FormEvent } from "react"
import { ShieldCheck, Trash2, UserRoundCog } from "lucide-react"
import { toast } from "sonner"
import { adminApi, type Project, type ProjectMember } from "../api/client"
import { Badge } from "../components/ui/badge"
import { Button } from "../components/ui/button"
import { Card, CardContent } from "../components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "../components/ui/dialog"
import { Input } from "../components/ui/input"
import { Label } from "../components/ui/label"
import { Pagination } from "../components/ui/pagination"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../components/ui/table"

const PROJECT_STATUS_LABELS: Record<string, string> = {
  active: "启用",
  archived: "归档",
  suspended: "暂停",
}

export function ProjectsPage() {
  const [items, setItems] = useState<Project[]>([])
  const [loading, setLoading] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [total, setTotal] = useState(0)
  const [selectedProject, setSelectedProject] = useState<Project | null>(null)
  const [members, setMembers] = useState<ProjectMember[]>([])
  const [membersLoading, setMembersLoading] = useState(false)
  const [memberPage, setMemberPage] = useState(1)
  const [memberPageSize, setMemberPageSize] = useState(10)
  const [memberTotal, setMemberTotal] = useState(0)
  const [saving, setSaving] = useState(false)
  const [transferTarget, setTransferTarget] = useState<ProjectMember | null>(null)
  const [removeTarget, setRemoveTarget] = useState<ProjectMember | null>(null)

  const load = async (targetPage = page, targetPageSize = pageSize) => {
    setLoading(true)
    try {
      const result = await adminApi.projects(`?page=${targetPage}&page_size=${targetPageSize}`)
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

  const loadMembers = async (project = selectedProject, targetPage = memberPage, targetPageSize = memberPageSize) => {
    if (!project) return
    setMembersLoading(true)
    try {
      const result = await adminApi.projectMembers(project.id, `?page=${targetPage}&page_size=${targetPageSize}`)
      const lastPage = Math.max(1, Math.ceil(result.pagination.total / targetPageSize))
      if (targetPage > lastPage) { setMemberPage(lastPage); return }
      setMembers(result.items)
      setMemberTotal(result.pagination.total)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setMembersLoading(false)
    }
  }

  useEffect(() => { void load(page, pageSize) }, [page, pageSize])
  useEffect(() => { void loadMembers(selectedProject, memberPage, memberPageSize) }, [selectedProject, memberPage, memberPageSize])

  const updateStatus = async (row: Project, status: string) => {
    try {
      await adminApi.updateProject(row.id, { status })
      toast.success("项目状态已更新")
      await load(page, pageSize)
    } catch (error) {
      toast.error((error as Error).message)
    }
  }

  const addMember = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!selectedProject) return
    const values = new FormData(event.currentTarget)
    setSaving(true)
    try {
      await adminApi.addProjectMember(selectedProject.id, { identifier: values.get("identifier"), role: values.get("role") })
      toast.success("项目成员已添加")
      event.currentTarget.reset()
      setMemberPage(1)
      await loadMembers(selectedProject, 1, memberPageSize)
      await load(page, pageSize)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const updateMemberRole = async (member: ProjectMember, role: string) => {
    if (!selectedProject) return
    try {
      await adminApi.updateProjectMember(selectedProject.id, member.user_id, { role })
      toast.success("成员角色已更新")
      await loadMembers()
    } catch (error) {
      toast.error((error as Error).message)
    }
  }

  const removeMember = async () => {
    if (!selectedProject || !removeTarget) return
    setSaving(true)
    try {
      await adminApi.removeProjectMember(selectedProject.id, removeTarget.user_id)
      toast.success("成员已移除")
      setRemoveTarget(null)
      await loadMembers()
      await load(page, pageSize)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const transferOwnership = async () => {
    if (!selectedProject || !transferTarget) return
    setSaving(true)
    try {
      const updated = await adminApi.updateProject(selectedProject.id, { owner_user_id: transferTarget.user_id })
      toast.success("项目所有权已转移，原所有者权限已撤销")
      setTransferTarget(null)
      setSelectedProject(updated)
      await loadMembers(updated, 1, memberPageSize)
      await load(page, pageSize)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="page-section">
      <div className="page-heading"><div><h1>项目管理</h1><p>查看项目归属、生命周期状态，并管理成员访问权限。</p></div></div>
      <Card className="content-card"><CardContent className="table-content">
        <Table><TableHeader><TableRow><TableHead>项目名称</TableHead><TableHead>所有者</TableHead><TableHead>成员</TableHead><TableHead>状态</TableHead><TableHead>操作</TableHead></TableRow></TableHeader>
          <TableBody>{loading ? <TableRow><TableCell colSpan={5} className="table-state">加载中…</TableCell></TableRow> : items.length ? items.map((row) => <TableRow key={row.id}>
            <TableCell className="font-medium asset-name-cell">{row.name}</TableCell>
            <TableCell>{row.owner_username || "未归属"}</TableCell>
            <TableCell>{row.member_count}</TableCell>
            <TableCell><Badge variant={row.status === "active" ? "success" : row.status === "suspended" ? "destructive" : "secondary"}>{PROJECT_STATUS_LABELS[row.status] || "未知"}</Badge></TableCell>
            <TableCell><div className="table-actions">
              <Select value={row.status} onValueChange={(status) => void updateStatus(row, status)}><SelectTrigger className="status-select" aria-label={`更新 ${row.name} 状态`}><SelectValue /></SelectTrigger><SelectContent><SelectItem value="active">启用</SelectItem><SelectItem value="archived">归档</SelectItem><SelectItem value="suspended">暂停</SelectItem></SelectContent></Select>
              <Button variant="outline" size="sm" onClick={() => { setMemberPage(1); setSelectedProject(row) }}><UserRoundCog size={15} />成员权限</Button>
            </div></TableCell>
          </TableRow>) : <TableRow><TableCell colSpan={5} className="table-state">暂无项目</TableCell></TableRow>}</TableBody>
        </Table>
        <Pagination page={page} pageSize={pageSize} total={total} disabled={loading} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1) }} />
      </CardContent></Card>

      <Dialog open={Boolean(selectedProject)} onOpenChange={(open) => { if (!open) setSelectedProject(null) }}><DialogContent className="member-dialog"><DialogHeader><DialogTitle>{selectedProject?.name || "项目"} · 成员权限</DialogTitle><DialogDescription>所有者拥有完整权限；查看者只读，其他项目角色可编辑和执行任务。</DialogDescription></DialogHeader>
        <form className="member-add-form" onSubmit={addMember}>
          <div className="form-field"><Label htmlFor="member-identifier">用户名或邮箱</Label><Input id="member-identifier" name="identifier" maxLength={320} placeholder="输入精确用户名或邮箱" required /></div>
          <div className="form-field"><Label htmlFor="member-role">项目角色</Label><Select name="role" defaultValue="viewer"><SelectTrigger id="member-role"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="viewer">查看者</SelectItem><SelectItem value="operator">操作员</SelectItem><SelectItem value="editor">编辑者</SelectItem><SelectItem value="admin">项目管理员</SelectItem></SelectContent></Select></div>
          <Button type="submit" disabled={saving}>{saving ? "添加中…" : "添加成员"}</Button>
        </form>
        <div className="member-table"><Table><TableHeader><TableRow><TableHead>账号</TableHead><TableHead>项目角色</TableHead><TableHead>加入时间</TableHead><TableHead>操作</TableHead></TableRow></TableHeader>
          <TableBody>{membersLoading ? <TableRow><TableCell colSpan={4} className="table-state">加载成员…</TableCell></TableRow> : members.length ? members.map((member) => <TableRow key={member.user_id}>
            <TableCell><div className="member-identity"><strong>{member.username}</strong><span>{member.email || "未设置邮箱"}</span></div></TableCell>
            <TableCell>{member.role === "owner" ? <Badge variant="warning">所有者</Badge> : <Select value={member.role} onValueChange={(role) => void updateMemberRole(member, role)}><SelectTrigger className="member-role-select" aria-label={`更新 ${member.username} 的项目角色`}><SelectValue /></SelectTrigger><SelectContent><SelectItem value="viewer">查看者</SelectItem><SelectItem value="operator">操作员</SelectItem><SelectItem value="editor">编辑者</SelectItem><SelectItem value="admin">项目管理员</SelectItem></SelectContent></Select>}</TableCell>
            <TableCell>{member.joined_at ? new Date(member.joined_at).toLocaleString("zh-CN") : "—"}</TableCell>
            <TableCell>{member.role === "owner" ? <span className="muted-text">受保护</span> : <div className="table-actions"><Button variant="link" onClick={() => setTransferTarget(member)}><ShieldCheck size={14} />转为所有者</Button><Button variant="ghost" size="icon" className="danger-link" aria-label={`移除 ${member.username}`} onClick={() => setRemoveTarget(member)}><Trash2 size={15} /></Button></div>}</TableCell>
          </TableRow>) : <TableRow><TableCell colSpan={4} className="table-state">暂无项目成员</TableCell></TableRow>}</TableBody>
        </Table></div>
        <Pagination page={memberPage} pageSize={memberPageSize} total={memberTotal} disabled={membersLoading} onPageChange={setMemberPage} onPageSizeChange={(size) => { setMemberPageSize(size); setMemberPage(1) }} />
      </DialogContent></Dialog>

      <Dialog open={Boolean(transferTarget)} onOpenChange={(open) => { if (!open) setTransferTarget(null) }}><DialogContent><DialogHeader><DialogTitle>确认转移所有权</DialogTitle><DialogDescription>转移给 {transferTarget?.username} 后，原所有者将立即失去该项目访问权限。此操作不会删除项目内容。</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" onClick={() => setTransferTarget(null)}>取消</Button><Button variant="destructive" disabled={saving} onClick={() => void transferOwnership()}>{saving ? "转移中…" : "确认转移"}</Button></DialogFooter></DialogContent></Dialog>
      <Dialog open={Boolean(removeTarget)} onOpenChange={(open) => { if (!open) setRemoveTarget(null) }}><DialogContent><DialogHeader><DialogTitle>确认移除成员</DialogTitle><DialogDescription>移除 {removeTarget?.username} 后，该账号将立即失去通过项目成员身份获得的访问权限。</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" onClick={() => setRemoveTarget(null)}>取消</Button><Button variant="destructive" disabled={saving} onClick={() => void removeMember()}>{saving ? "移除中…" : "确认移除"}</Button></DialogFooter></DialogContent></Dialog>
    </section>
  )
}
