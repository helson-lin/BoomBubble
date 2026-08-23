import { Alert, Avatar, Button, Card, Form, Input, Space, Typography } from "antd"
import { LockOutlined, UserOutlined } from "@ant-design/icons"
import { useState } from "react"
import { useNavigate } from "react-router-dom"
import { Turnstile } from "../components/turnstile"
import { authApi } from "../api/client"

export function LoginPage() {
  const navigate = useNavigate()
  const [isPending, setPending] = useState(false)
  const [error, setError] = useState<string>()
  const [turnstileToken, setTurnstileToken] = useState("")
  return <main className="login-page"><Card className="login-card" bordered={false}><Space align="center" size={12} className="login-brand"><Avatar shape="square" size={42} style={{ background: "#d8bc83", color: "#182521", fontWeight: 800, fontSize: 22 }}>B</Avatar><Space direction="vertical" size={0}><Typography.Title level={3}>BoomBuble</Typography.Title><Typography.Text type="secondary">管理控制台</Typography.Text></Space></Space><Form layout="vertical" onFinish={async (values) => { setError(undefined); setPending(true); try { const result = await authApi.login(values.username, values.password, turnstileToken || undefined); if (result.user.role !== "admin") throw new Error("仅管理员可进入管理端"); navigate("/users", { replace: true }) } catch (cause) { setError(cause instanceof Error ? cause.message : "登录失败") } finally { setPending(false) } }}><Form.Item label="用户名" name="username" rules={[{ required: true, message: "请输入用户名" }]}><Input prefix={<UserOutlined />} placeholder="管理员用户名" size="large" /></Form.Item><Form.Item label="密码" name="password" rules={[{ required: true, message: "请输入密码" }]}><Input.Password prefix={<LockOutlined />} placeholder="管理员密码" size="large" /></Form.Item><Turnstile onToken={setTurnstileToken} />{error && <Alert type="error" showIcon message={error} className="login-error" />}<Button type="primary" htmlType="submit" block size="large" loading={isPending}>登录管理端</Button></Form></Card></main>
}
