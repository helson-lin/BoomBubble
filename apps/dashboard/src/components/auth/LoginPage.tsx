import { useEffect, useRef, useState, type FormEvent } from "react"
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
} from "lucide-react"
import { useLocation, useNavigate } from "react-router-dom"

import { ThemeToggle } from "@/components/theme/ThemeToggle"
import {
  TURNSTILE_SITE_KEY,
  TurnstileWidget,
} from "@/components/auth/TurnstileWidget"
import { getCurrentUser, login } from "@/lib/api"
import { message } from "@/lib/message"

import "./LoginPage.css"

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
  const [turnstileToken, setTurnstileToken] = useState("")
  const [turnstileResetSignal, setTurnstileResetSignal] = useState(0)
  const passwordRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    getCurrentUser()
      .then(() => navigate("/projects", { replace: true }))
      .catch(() => undefined)
  }, [navigate])

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!username.trim() || !password) return
    if (TURNSTILE_SITE_KEY && !turnstileToken) {
      setError("请完成安全验证后再登录")
      return
    }
    setBusy(true)
    setError(null)
    try {
      await login(username.trim(), password, turnstileToken || undefined)
      const params = new URLSearchParams(location.search)
      const next = params.get("next")
      navigate(next?.startsWith("/") ? next : "/projects", { replace: true })
    } catch (cause) {
      const apiDetail = cause instanceof Error ? cause.message : ""
      const detail = apiDetail.startsWith("安全验证")
        ? apiDetail
        : "账号或密码错误，请重试"
      setError(detail)
      setTurnstileToken("")
      setTurnstileResetSignal((value) => value + 1)
      message.error(detail)
      window.requestAnimationFrame(() => passwordRef.current?.focus())
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login-page canvas-dot-grid">
      <div className="login-shell">
        <section className="login-story" aria-labelledby="login-story-title">
          <div className="login-brand" aria-label="BoomBuble">
            <img
              className="login-mark"
              src="/assets/boombuble-icon.png"
              alt=""
              aria-hidden
            />
            <div className="login-brand-text">
              <span className="login-brand-name">BoomBuble</span>
              <span className="login-brand-tag">AI 创作工作室</span>
            </div>
          </div>

          <div className="login-story-copy">
            <span className="login-story-kicker">从想法到画面</span>
            <h2 id="login-story-title">把想法变成画面</h2>
            <p>
              在自由画布里组织素材、节点与版本。需要时，让 Agent
              协助你推进每一步。
            </p>
          </div>

          <ul className="login-points" aria-label="产品能力">
            {STUDIO_POINTS.map(({ Icon, label, detail }) => (
              <li key={label}>
                <span className="login-point-icon" aria-hidden>
                  <Icon size={15} strokeWidth={1.9} />
                </span>
                <span className="login-point-body">
                  <span className="login-point-label">{label}</span>
                  <span className="login-point-detail">{detail}</span>
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className="login-panel" aria-labelledby="login-title">
          <div className="login-panel-toolbar">
            <ThemeToggle className="login-theme-toggle" />
          </div>
          <div className="login-heading">
            <h1 id="login-title">欢迎回来</h1>
            <p>登录后继续访问项目、资产与创作画布。</p>
          </div>

          <form onSubmit={submit} className="login-form" noValidate>
            <div className="login-field">
              <label htmlFor="login-username">账号</label>
              <input
                id="login-username"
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
                aria-required="true"
                aria-describedby={error ? "login-error" : undefined}
                disabled={busy}
              />
            </div>

            <div className="login-field">
              <label htmlFor="login-password">密码</label>
              <div className="login-password-wrap">
                <input
                  id="login-password"
                  name="password"
                  ref={passwordRef}
                  type={showPassword ? "text" : "password"}
                  required
                  value={password}
                  onChange={(event) => {
                    setPassword(event.target.value)
                    if (error) setError(null)
                  }}
                  autoComplete="current-password"
                  placeholder="输入密码"
                  aria-required="true"
                  aria-describedby={error ? "login-error" : undefined}
                  disabled={busy}
                />
                <button
                  className="login-password-toggle"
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

            <TurnstileWidget
              resetSignal={turnstileResetSignal}
              onToken={(token) => {
                setTurnstileToken(token)
                if (token && error === "请完成安全验证后再登录") setError(null)
              }}
              onError={() => {
                setTurnstileToken("")
                setError("安全验证加载失败，请稍后重试")
              }}
            />

            {error && (
              <p
                className="login-error"
                id="login-error"
                role="alert"
                aria-live="assertive"
              >
                <CircleAlert size={15} aria-hidden />
                <span>{error}</span>
              </p>
            )}

            <button
              className="login-submit"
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
                  <span>登录并进入工作区</span>
                  <ArrowRight
                    className="login-submit-arrow"
                    size={16}
                    aria-hidden
                  />
                </>
              )}
            </button>
          </form>

          <div className="login-footnote">
            <span className="login-footnote-icon" aria-hidden>
              <Lock size={12} strokeWidth={2.2} />
            </span>
            <p>会话以安全 Cookie 保存在本机。</p>
          </div>
        </section>
      </div>
    </main>
  )
}
