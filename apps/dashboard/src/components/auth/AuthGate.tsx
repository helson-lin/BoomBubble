import { useCallback, useEffect, useState, type ReactNode } from "react"
import { Loader2 } from "lucide-react"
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
      <div className="auth-loading">
        <Loader2 className="animate-spin" size={18} /> 正在验证登录状态…
      </div>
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
