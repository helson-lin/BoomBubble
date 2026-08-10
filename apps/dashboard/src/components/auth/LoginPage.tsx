import { useEffect, useState, type FormEvent } from "react"
import {
  ArrowRight,
  Bot,
  CircleAlert,
  Clapperboard,
  Eye,
  EyeOff,
  Layers3,
  Loader2,
  Lock,
  Sparkles,
} from "lucide-react"
import { useLocation, useNavigate } from "react-router-dom"

import { ThemeToggle } from "@/components/theme/ThemeToggle"
import { getCurrentUser, login } from "@/lib/api"
import { message } from "@/lib/message"

const STUDIO_POINTS = [
  {
    Icon: Layers3,
    label: "自由画布",
    detail: "空白项目即可添加、连接并运行节点",
  },
  {
    Icon: Clapperboard,
    label: "图片与视频",
    detail: "参考、生成、预览在同一工作室完成",
  },
  {
    Icon: Bot,
    label: "Agent 可选",
    detail: "需要时协作编排；从不阻断手动创作",
  },
] as const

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
    if (!username.trim() || !password) return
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
    <main className="auth-page canvas-dot-grid">
      <div className="auth-shell glass-deep">
        <section className="auth-intro" aria-labelledby="auth-intro-title">
          <div className="auth-intro-glow" aria-hidden />

          <div className="auth-brand" aria-label="BoomBuble">
            <span className="auth-mark" aria-hidden>
              <Sparkles size={16} strokeWidth={2.1} />
            </span>
            <div className="auth-brand-text">
              <span className="auth-brand-name">BoomBuble</span>
              <span className="auth-brand-tag">AI 创作工作室</span>
            </div>
          </div>

          <div className="auth-intro-copy">
            <h2 id="auth-intro-title">关灯，继续创作</h2>
            <p>
              画布、节点与资产在同一工作区。Agent
              是可选助手，不是进入创作的前置条件。
            </p>
          </div>

          <ul className="auth-points" aria-label="产品能力">
            {STUDIO_POINTS.map(({ Icon, label, detail }) => (
              <li key={label}>
                <span className="auth-point-icon" aria-hidden>
                  <Icon size={15} strokeWidth={1.9} />
                </span>
                <span className="auth-point-body">
                  <span className="auth-point-label">{label}</span>
                  <span className="auth-point-detail">{detail}</span>
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className="auth-panel" aria-labelledby="auth-title">
          <div className="mb-1 flex justify-end">
            <ThemeToggle />
          </div>
          <div className="auth-heading">
            <h1 id="auth-title">登录</h1>
            <p>进入项目、资产与画布工作区。</p>
          </div>

          <form onSubmit={submit} className="auth-form" noValidate>
            <div className="auth-field">
              <label htmlFor="auth-username">账号</label>
              <input
                id="auth-username"
                name="username"
                autoFocus
                required
                value={username}
                onChange={(event) => {
                  setUsername(event.target.value)
                  if (error) setError(null)
                }}
                autoComplete="username"
                placeholder="输入账号"
                aria-invalid={Boolean(error)}
                aria-required="true"
                disabled={busy}
              />
            </div>

            <div className="auth-field">
              <label htmlFor="auth-password">密码</label>
              <div className="auth-password-wrap">
                <input
                  id="auth-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  required
                  value={password}
                  onChange={(event) => {
                    setPassword(event.target.value)
                    if (error) setError(null)
                  }}
                  autoComplete="current-password"
                  placeholder="输入密码"
                  aria-invalid={Boolean(error)}
                  aria-required="true"
                  aria-describedby={error ? "auth-error" : undefined}
                  disabled={busy}
                />
                <button
                  className="auth-password-toggle"
                  type="button"
                  onClick={() => setShowPassword((visible) => !visible)}
                  aria-label={showPassword ? "隐藏密码" : "显示密码"}
                  title={showPassword ? "隐藏密码" : "显示密码"}
                  disabled={busy}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            {error && (
              <p className="auth-error" id="auth-error" role="alert">
                <CircleAlert size={15} aria-hidden />
                <span>{error}</span>
              </p>
            )}

            <button
              className="auth-submit"
              disabled={busy || !username.trim() || !password}
              type="submit"
            >
              {busy ? (
                <>
                  <Loader2 size={16} className="animate-spin" aria-hidden />
                  正在登录…
                </>
              ) : (
                <>
                  <span>进入工作区</span>
                  <ArrowRight
                    className="auth-submit-arrow"
                    size={16}
                    aria-hidden
                  />
                </>
              )}
            </button>
          </form>

          <div className="auth-footnote">
            <span className="auth-footnote-icon" aria-hidden>
              <Lock size={12} strokeWidth={2.2} />
            </span>
            <p>会话以安全 Cookie 保存在本机。</p>
          </div>
        </section>
      </div>
    </main>
  )
}
