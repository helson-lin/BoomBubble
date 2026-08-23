import { useEffect, useState } from "react"
import { Outlet, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom"
import { useLogout } from "@refinedev/core"
import { Layout, Menu, Button, Avatar, Dropdown, Typography } from "antd"
import { AppstoreOutlined, FolderOpenOutlined, LogoutOutlined, TeamOutlined, SafetyOutlined, MenuFoldOutlined, MenuUnfoldOutlined } from "@ant-design/icons"
import { LoginPage } from "./pages/login"
import { UsersPage } from "./pages/users"
import { RolesPage } from "./pages/roles"
import { AssetsPage } from "./pages/assets"
import { ProjectsPage } from "./pages/projects"
import { authApi } from "./api/client"

const { Header, Sider, Content } = Layout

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
  const { mutate: logout } = useLogout()
  const location = useLocation()
  const navigate = useNavigate()
  const selected = location.pathname.startsWith("/assets") ? "assets" : location.pathname.startsWith("/projects") ? "projects" : location.pathname.startsWith("/roles") ? "roles" : "users"
  return (
    <Layout className="admin-shell">
      <Sider collapsible collapsed={collapsed} trigger={null} className="admin-sider">
        <div className="brand-mark"><div className="brand-symbol">B</div>{!collapsed && <span>BoomBuble</span>}</div>
        <Menu theme="dark" mode="inline" selectedKeys={[selected]} onClick={({ key }) => navigate(`/${key}`)} items={[
          { key: "users", icon: <TeamOutlined />, label: "用户管理" },
          { key: "roles", icon: <SafetyOutlined />, label: "角色管理" },
          { key: "assets", icon: <AppstoreOutlined />, label: "素材管理" },
          { key: "projects", icon: <FolderOpenOutlined />, label: "项目管理" },
        ]} />
      </Sider>
      <Layout>
        <Header className="admin-header">
          <Button type="text" icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />} onClick={() => setCollapsed(!collapsed)} />
          <Typography.Text className="header-title">管理控制台</Typography.Text>
          <Dropdown menu={{ items: [{ key: "logout", icon: <LogoutOutlined />, label: "退出登录", onClick: () => logout() }] }} placement="bottomRight">
            <Button type="text" className="identity-button"><Avatar size="small">A</Avatar> 管理员</Button>
          </Dropdown>
        </Header>
        <Content className="admin-content"><Outlet /></Content>
      </Layout>
    </Layout>
  )
}

export function AdminApp() {
  return <Routes><Route path="/login" element={<LoginPage />} /><Route element={<RequireAuth />}><Route element={<Shell />}><Route index element={<Navigate to="/users" replace />} /><Route path="users" element={<UsersPage />} /><Route path="roles" element={<RolesPage />} /><Route path="assets" element={<AssetsPage />} /><Route path="projects" element={<ProjectsPage />} /></Route></Route><Route path="*" element={<Navigate to="/users" replace />} /></Routes>
}
