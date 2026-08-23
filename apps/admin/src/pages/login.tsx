import { useLogin } from "@refinedev/core"
import { Alert, Button, Card, Form, Input, Typography } from "antd"
import { LockOutlined, UserOutlined } from "@ant-design/icons"
import { useState } from "react"
import { useNavigate } from "react-router-dom"
import { Turnstile } from "../components/turnstile"

export function LoginPage() {
  const { mutate: login, isPending } = useLogin()
  const navigate = useNavigate()
  const [error, setError] = useState<string>()
  const [turnstileToken, setTurnstileToken] = useState("")
  return <main className="login-page"><Card className="login-card" bordered={false}><div className="login-brand"><div className="brand-symbol">B</div><div><Typography.Title level={3}>BoomBuble</Typography.Title><Typography.Text type="secondary">管理控制台</Typography.Text></div></div><Form layout="vertical" onFinish={(values) => { setError(undefined); login({ ...values, turnstile_token: turnstileToken || undefined }, { onSuccess: () => navigate("/users", { replace: true }), onError: (err) => setError(err.message) }) }}><Form.Item label="用户名" name="username" rules={[{ required: true, message: "请输入用户名" }]}><Input prefix={<UserOutlined />} placeholder="管理员用户名" size="large" /></Form.Item><Form.Item label="密码" name="password" rules={[{ required: true, message: "请输入密码" }]}><Input.Password prefix={<LockOutlined />} placeholder="管理员密码" size="large" /></Form.Item><Turnstile onToken={setTurnstileToken} />{error && <Alert type="error" showIcon message={error} className="login-error" />}<Button type="primary" htmlType="submit" block size="large" loading={isPending}>登录管理端</Button></Form></Card></main>
}
