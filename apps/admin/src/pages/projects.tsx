import { useEffect, useState, type FormEvent } from "react"
import { Search, ShieldCheck, Trash2, UserRoundCog } from "lucide-react"
import { toast } from "sonner"
import { adminApi, type AdminUser, type Project, type ProjectMember } from "../api/client"
import { ConfirmActionDialog } from "../components/confirm-action-dialog"
import { Badge } from "../components/ui/badge"
import { Button } from "../components/ui/button"
import { Card, CardContent } from "../components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../components/ui/dialog"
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

const PROJECT_ROLE_LABELS: Record<string, string> = {
  owner: "所有者",
  admin: "项目管理员",
  editor: "编辑者",
  operator: "操作员",
  viewer: "查看者",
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
  const [statusTarget, setStatusTarget] = useState<{ project: Project; status: string } | null>(null)
  const [roleTarget, setRoleTarget] = useState<{ member: ProjectMember; role: string } | null>(null)
  const [statusPending, setStatusPending] = useState(false)
  const [candidateQuery, setCandidateQuery] = useState("")
  const [candidates, setCandidates] = useState<AdminUser[]>([])
  const [candidateTotal, setCandidateTotal] = useState(0)
  const [candidateSearched, setCandidateSearched] = useState(false)
  const [candidateLoading, setCandidateLoading] = useState(false)
  const [selectedCandidate, setSelectedCandidate] = useState<AdminUser | null>(null)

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
  useEffect(() => {
    setCandidateQuery("")
    setCandidates([])
    setCandidateTotal(0)
    setCandidateSearched(false)
    setSelectedCandidate(null)
  }, [selectedProject?.id])

  const updateStatus = async (row: Project, status: string) => {
    setStatusPending(true)
    try {
      await adminApi.updateProject(row.id, { status })
      toast.success("项目状态已更新")
      setStatusTarget(null)
      await load(page, pageSize)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setStatusPending(false)
    }
  }

  const addMember = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!selectedProject || !selectedCandidate) return
    const values = new FormData(event.currentTarget)
    setSaving(true)
    try {
      await adminApi.addProjectMember(selectedProject.id, { user_id: selectedCandidate.id, role: values.get("role") })
      toast.success("项目成员已添加")
      setCandidates((current) => current.filter((candidate) => candidate.id !== selectedCandidate.id))
      setCandidateTotal((current) => Math.max(0, current - 1))
      setSelectedCandidate(null)
      setMemberPage(1)
      await loadMembers(selectedProject, 1, memberPageSize)
      await load(page, pageSize)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const searchCandidates = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!selectedProject || !candidateQuery.trim()) return
    setCandidateLoading(true)
    setSelectedCandidate(null)
    try {
      const params = new URLSearchParams({ q: candidateQuery.trim(), page: "1", page_size: "10" })
      const result = await adminApi.projectMemberCandidates(selectedProject.id, `?${params.toString()}`)
      setCandidates(result.items)
      setCandidateTotal(result.pagination.total)
      setCandidateSearched(true)
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setCandidateLoading(false)
    }
  }

  const updateMemberRole = async (member: ProjectMember, role: string) => {
    if (!selectedProject) return
    setSaving(true)
    try {
      await adminApi.updateProjectMember(selectedProject.id, member.user_id, { role })
      toast.success("成员角色已更新")
      setRoleTarget(null)
      await loadMembers()
    } catch (error) {
      toast.error((error as Error).message)
    } finally {
      setSaving(false)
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
              <Select value={row.status} disabled={statusPending} onValueChange={(status) => { if (status === "active") void updateStatus(row, status); else setStatusTarget({ project: row, status }) }}><SelectTrigger className="status-select" aria-label={`更新 ${row.name} 状态`}><SelectValue /></SelectTrigger><SelectContent><SelectItem value="active">启用</SelectItem><SelectItem value="archived">归档</SelectItem><SelectItem value="suspended">暂停</SelectItem></SelectContent></Select>
              <Button variant="outline" size="sm" onClick={() => { setMemberPage(1); setSelectedProject(row) }}><UserRoundCog size={15} />成员权限</Button>
            </div></TableCell>
          </TableRow>) : <TableRow><TableCell colSpan={5} className="table-state">暂无项目</TableCell></TableRow>}</TableBody>
        </Table>
        <Pagination page={page} pageSize={pageSize} total={total} disabled={loading} onPageChange={setPage} onPageSizeChange={(size) => { setPageSize(size); setPage(1) }} />
      </CardContent></Card>

      <Dialog open={Boolean(selectedProject)} onOpenChange={(open) => { if (!open) setSelectedProject(null) }}><DialogContent className="member-dialog"><DialogHeader><DialogTitle>{selectedProject?.name || "项目"} · 成员权限</DialogTitle><DialogDescription>所有者拥有完整权限；查看者只读，其他项目角色可编辑和执行任务。</DialogDescription></DialogHeader>
        <div className="member-add-form">
          <form className="member-search-form" onSubmit={searchCandidates}>
            <div className="form-field"><Label htmlFor="member-search">搜索用户</Label><Input id="member-search" value={candidateQuery} onChange={(event) => setCandidateQuery(event.target.value)} maxLength={320} placeholder="输入用户名或邮箱" /></div>
            <Button type="submit" variant="outline" disabled={candidateLoading || !candidateQuery.trim()}><Search size={15} />{candidateLoading ? "搜索中…" : "搜索"}</Button>
          </form>
          {candidateSearched && <div className="member-search-results" aria-live="polite">
            <div className="member-search-summary">{candidateTotal ? `找到 ${candidateTotal} 个可添加用户` : "没有找到可添加的用户"}</div>
            {candidates.map((candidate) => <Button key={candidate.id} type="button" variant="ghost" className={selectedCandidate?.id === candidate.id ? "member-candidate member-candidate-selected" : "member-candidate"} aria-pressed={selectedCandidate?.id === candidate.id} onClick={() => setSelectedCandidate(candidate)}><span><strong>{candidate.username}</strong><small>{candidate.email || "未设置邮箱"}</small></span><Badge variant={candidate.role === "admin" ? "warning" : "secondary"}>{candidate.role === "admin" ? "管理员" : "普通用户"}</Badge></Button>)}
            {candidateTotal > candidates.length && <span className="member-search-hint">仅显示前 10 个结果，请输入更完整的用户名或邮箱。</span>}
          </div>}
          <form className="member-selection-form" onSubmit={addMember}>
            <div className="form-field"><Label>已选择用户</Label><div className="member-selected-user">{selectedCandidate ? <><strong>{selectedCandidate.username}</strong><span>{selectedCandidate.email || "未设置邮箱"}</span></> : <span>请先从搜索结果中选择用户</span>}</div></div>
            <div className="form-field"><Label htmlFor="member-role">项目角色</Label><Select name="role" defaultValue="viewer"><SelectTrigger id="member-role"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="viewer">查看者</SelectItem><SelectItem value="operator">操作员</SelectItem><SelectItem value="editor">编辑者</SelectItem><SelectItem value="admin">项目管理员</SelectItem></SelectContent></Select></div>
            <Button type="submit" disabled={saving || !selectedCandidate}>{saving ? "添加中…" : "添加成员"}</Button>
          </form>
        </div>
        <div className="member-table"><Table><TableHeader><TableRow><TableHead>账号</TableHead><TableHead>项目角色</TableHead><TableHead>加入时间</TableHead><TableHead>操作</TableHead></TableRow></TableHeader>
          <TableBody>{membersLoading ? <TableRow><TableCell colSpan={4} className="table-state">加载成员…</TableCell></TableRow> : members.length ? members.map((member) => <TableRow key={member.user_id}>
            <TableCell><div className="member-identity"><strong>{member.username}</strong><span>{member.email || "未设置邮箱"}</span></div></TableCell>
            <TableCell>{member.role === "owner" ? <Badge variant="warning">所有者</Badge> : <Select value={member.role} disabled={saving} onValueChange={(role) => setRoleTarget({ member, role })}><SelectTrigger className="member-role-select" aria-label={`更新 ${member.username} 的项目角色`}><SelectValue /></SelectTrigger><SelectContent><SelectItem value="viewer">查看者</SelectItem><SelectItem value="operator">操作员</SelectItem><SelectItem value="editor">编辑者</SelectItem><SelectItem value="admin">项目管理员</SelectItem></SelectContent></Select>}</TableCell>
            <TableCell>{member.joined_at ? new Date(member.joined_at).toLocaleString("zh-CN") : "—"}</TableCell>
            <TableCell>{member.role === "owner" ? <span className="muted-text">受保护</span> : <div className="table-actions"><Button variant="link" onClick={() => setTransferTarget(member)}><ShieldCheck size={14} />转为所有者</Button><Button variant="ghost" size="icon" className="danger-link" aria-label={`移除 ${member.username}`} onClick={() => setRemoveTarget(member)}><Trash2 size={15} /></Button></div>}</TableCell>
          </TableRow>) : <TableRow><TableCell colSpan={4} className="table-state">暂无项目成员</TableCell></TableRow>}</TableBody>
        </Table></div>
        <Pagination page={memberPage} pageSize={memberPageSize} total={memberTotal} disabled={membersLoading} onPageChange={setMemberPage} onPageSizeChange={(size) => { setMemberPageSize(size); setMemberPage(1) }} />
      </DialogContent></Dialog>

      <ConfirmActionDialog
        open={Boolean(statusTarget)}
        title={statusTarget?.status === "archived" ? "归档项目？" : "暂停项目？"}
        description={<>将“{statusTarget?.project.name}”设为{PROJECT_STATUS_LABELS[statusTarget?.status || ""]}后，项目状态会立即更新，可能影响成员访问和任务执行。项目内容不会被删除。</>}
        confirmLabel={statusTarget?.status === "archived" ? "确认归档" : "确认暂停"}
        pendingLabel="更新中…"
        pending={statusPending}
        onOpenChange={(open) => { if (!open) setStatusTarget(null) }}
        onConfirm={() => { if (statusTarget) void updateStatus(statusTarget.project, statusTarget.status) }}
      />
      <ConfirmActionDialog
        open={Boolean(roleTarget)}
        title="变更成员角色？"
        description={<>将“{roleTarget?.member.username}”的项目角色从{PROJECT_ROLE_LABELS[roleTarget?.member.role || ""]}调整为{PROJECT_ROLE_LABELS[roleTarget?.role || ""]}，权限变更会立即生效。</>}
        confirmLabel="确认变更"
        pendingLabel="变更中…"
        pending={saving}
        onOpenChange={(open) => { if (!open) setRoleTarget(null) }}
        onConfirm={() => { if (roleTarget) void updateMemberRole(roleTarget.member, roleTarget.role) }}
      />
      <ConfirmActionDialog
        open={Boolean(transferTarget)}
        title="确认转移所有权"
        description={<>转移给“{transferTarget?.username}”后，原所有者将立即失去该项目访问权限。此操作不会删除项目内容。</>}
        confirmLabel="确认转移"
        pendingLabel="转移中…"
        pending={saving}
        onOpenChange={(open) => { if (!open) setTransferTarget(null) }}
        onConfirm={() => void transferOwnership()}
      />
      <ConfirmActionDialog
        open={Boolean(removeTarget)}
        title="确认移除成员"
        description={<>移除“{removeTarget?.username}”后，该账号将立即失去通过项目成员身份获得的访问权限。</>}
        confirmLabel="确认移除"
        pendingLabel="移除中…"
        pending={saving}
        onOpenChange={(open) => { if (!open) setRemoveTarget(null) }}
        onConfirm={() => void removeMember()}
      />
    </section>
  )
}
