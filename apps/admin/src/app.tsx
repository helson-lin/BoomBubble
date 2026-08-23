import { useEffect, useState } from "react"
import { Outlet, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom"
import { Cpu, LayoutDashboard, FolderOpen, LogOut, PanelLeftClose, PanelLeftOpen, ShieldCheck, Users } from "lucide-react"
import { Button } from "./components/ui/button"
import { Avatar, AvatarFallback } from "./components/ui/avatar"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "./components/ui/dropdown-menu"
import { LoginPage } from "./pages/login"
import { UsersPage } from "./pages/users"
import { RolesPage } from "./pages/roles"
import { AssetsPage } from "./pages/assets"
import { ProjectsPage } from "./pages/projects"
import { ProvidersPage } from "./pages/providers"
import { authApi } from "./api/client"

function RequireAuth() {
  const [state, setState] = useState<"checking" | "authenticated" | "unauthenticated">("checking")
  useEffect(() => {
    let active = true
    void authApi.me().then(({ user }) => {
      if (active) setState(user.role === "admin" ? "authenticated" : "unauthenticated")
    }).catch(() => { if (active) setState("unauthenticated") })
    return () => { active = false }
  }, [])
  const isLoading = state === "checking"
  if (isLoading) return <div className="loading-screen">正在验证管理员身份…</div>
  return state === "authenticated" ? <Outlet /> : <Navigate to="/login" replace />
}

function Shell() {
  const [collapsed, setCollapsed] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()
  const selected = location.pathname.startsWith("/providers") ? "providers" : location.pathname.startsWith("/assets") ? "assets" : location.pathname.startsWith("/projects") ? "projects" : location.pathname.startsWith("/roles") ? "roles" : "users"
  return (
    <div className="admin-shell">
      <aside className={collapsed ? "admin-sider admin-sider-collapsed" : "admin-sider"}>
        <div className="brand-mark"><Avatar className="brand-avatar"><AvatarFallback>B</AvatarFallback></Avatar>{!collapsed && <span>BoomBuble</span>}</div>
        <nav className="admin-nav" aria-label="管理导航">
          {[["users", "用户管理", Users], ["roles", "角色管理", ShieldCheck], ["assets", "素材管理", LayoutDashboard], ["projects", "项目管理", FolderOpen], ["providers", "模型渠道", Cpu]].map(([key, label, Icon]) => <Button key={key as string} type="button" variant="ghost" className={selected === key ? "admin-nav-item admin-nav-item-active" : "admin-nav-item"} onClick={() => navigate(`/${key}`)}><Icon size={17} />{!collapsed && <span>{label as string}</span>}</Button>)}
        </nav>
      </aside>
      <div className="admin-main">
        <header className="admin-header">
          <Button variant="ghost" size="icon" aria-label="折叠侧栏" onClick={() => setCollapsed(!collapsed)}>{collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}</Button>
          <strong className="header-title">管理控制台</strong>
          <DropdownMenu><DropdownMenuTrigger asChild><Button variant="ghost" className="identity-button"><Avatar className="identity-avatar"><AvatarFallback>A</AvatarFallback></Avatar> 管理员</Button></DropdownMenuTrigger><DropdownMenuContent align="end"><DropdownMenuItem onSelect={() => void authApi.logout().then(() => navigate("/login", { replace: true }))}><LogOut size={15} />退出登录</DropdownMenuItem></DropdownMenuContent></DropdownMenu>
        </header>
        <main className="admin-content"><Outlet /></main>
      </div>
    </div>
  )
}

export function AdminApp() {
  return <Routes><Route path="/login" element={<LoginPage />} /><Route element={<RequireAuth />}><Route element={<Shell />}><Route index element={<Navigate to="/users" replace />} /><Route path="users" element={<UsersPage />} /><Route path="roles" element={<RolesPage />} /><Route path="assets" element={<AssetsPage />} /><Route path="projects" element={<ProjectsPage />} /><Route path="providers" element={<ProvidersPage />} /></Route></Route><Route path="*" element={<Navigate to="/users" replace />} /></Routes>
}
