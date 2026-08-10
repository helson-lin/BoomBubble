import { useCallback, useEffect, useState, type ReactNode } from "react"
import { Sparkles } from "lucide-react"
import { Navigate, useLocation } from "react-router-dom"

import { getCurrentUser } from "@/lib/api"

export function AuthGate({ children }: { children: ReactNode }) {
  const location = useLocation()
  const [state, setState] = useState<"checking" | "authenticated" | "anonymous">(
    "checking",
  )

  const check = useCallback(() => {
    setState("checking")
    getCurrentUser()
      .then(() => setState("authenticated"))
      .catch(() => setState("anonymous"))
  }, [])

  useEffect(() => {
    check()
    const handler = () => setState("anonymous")
    window.addEventListener("boombuble:auth-required", handler)
    return () => window.removeEventListener("boombuble:auth-required", handler)
  }, [check])

  if (state === "checking") {
    return (
      <main
        className="auth-page canvas-dot-grid"
        aria-busy="true"
        aria-labelledby="auth-session-title"
      >
        <div className="auth-session glass-deep">
          <div className="auth-session-glow" aria-hidden />

          <div className="auth-brand" aria-hidden>
            <span className="auth-mark">
              <Sparkles size={16} strokeWidth={2.1} />
            </span>
            <div className="auth-brand-text">
              <span className="auth-brand-name">BoomBuble</span>
              <span className="auth-brand-tag">AI 创作工作室</span>
            </div>
          </div>

          <div className="auth-session-body">
            <h1 id="auth-session-title" className="auth-session-title">
              正在恢复会话
            </h1>
            <p className="auth-session-detail">
              确认登录状态后进入工作区
            </p>

            <div
              className="auth-session-track"
              role="status"
              aria-label="正在验证登录状态"
            >
              <span className="auth-session-sheen" aria-hidden />
            </div>
          </div>
        </div>
      </main>
    )
  }
  if (state === "anonymous") {
    return (
      <Navigate
        to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`}
        replace
      />
    )
  }
  return <>{children}</>
}
