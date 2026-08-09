import { useEffect, useState, type FormEvent } from "react"
import {
  ArrowUpRight,
  CircleAlert,
  Eye,
  EyeOff,
  Image as ImageIcon,
  Loader2,
} from "lucide-react"
import { useLocation, useNavigate } from "react-router-dom"

import { getCurrentUser, login } from "@/lib/api"
import { message } from "@/lib/message"

export function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [showPassword, setShowPassword] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    getCurrentUser()
      .then(() => navigate("/projects", { replace: true }))
      .catch(() => undefined)
  }, [navigate])

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(username.trim(), password)
      const params = new URLSearchParams(location.search)
      const next = params.get("next")
      navigate(next?.startsWith("/") ? next : "/projects", { replace: true })
    } catch {
      const detail = "账号或密码错误，请重试"
      setError(detail)
      message.error(detail)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-page">
      <div className="auth-shell">
        <section className="auth-intro" aria-labelledby="auth-intro-title">
          <div className="auth-brand" aria-label="BoomBuble">
            <span className="auth-mark">
              <ImageIcon size={18} strokeWidth={2.2} />
            </span>
            <span className="auth-brand-name">BoomBuble</span>
          </div>
          <div className="auth-intro-copy">
            <h2 id="auth-intro-title">继续创作。</h2>
            <p>项目、素材和生成结果，都在同一个工作区里。</p>
          </div>
        </section>

        <section className="auth-panel glass-deep" aria-labelledby="auth-title">
          <div className="auth-heading">
            <h1 id="auth-title">登录</h1>
            <p>进入你的创作工作区。</p>
          </div>
          <form onSubmit={submit} className="auth-form">
            <div className="auth-field">
              <label htmlFor="auth-username">账号</label>
              <input
                id="auth-username"
                name="username"
                autoFocus
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                autoComplete="username"
                placeholder="输入账号"
                aria-invalid={Boolean(error)}
              />
            </div>
            <div className="auth-field">
              <label htmlFor="auth-password">密码</label>
              <div className="auth-password-wrap">
                <input
                  id="auth-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  placeholder="输入密码"
                  aria-invalid={Boolean(error)}
                  aria-describedby={error ? "auth-error" : undefined}
                />
                <button
                  className="auth-password-toggle"
                  type="button"
                  onClick={() => setShowPassword((visible) => !visible)}
                  aria-label={showPassword ? "隐藏密码" : "显示密码"}
                  title={showPassword ? "隐藏密码" : "显示密码"}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>
            {error && (
              <p className="auth-error" id="auth-error" role="alert">
                <CircleAlert size={15} /> <span>{error}</span>
              </p>
            )}
            <button
              className="auth-submit"
              disabled={busy || !username.trim() || !password}
              type="submit"
            >
              {busy ? (
                <>
                  <Loader2 size={16} className="animate-spin" /> 正在登录
                </>
              ) : (
                <>
                  <span>进入工作区</span>
                  <ArrowUpRight className="auth-submit-arrow" size={16} />
                </>
              )}
            </button>
          </form>
          <div className="auth-footnote">
            <span className="auth-footnote-icon">
              <ImageIcon size={13} />
            </span>
            <p>会话使用安全 Cookie 保存。</p>
          </div>
        </section>
      </div>
    </main>
  )
}
