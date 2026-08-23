import { useEffect, useRef } from "react"

type WidgetId = string | number
type TurnstileApi = { render: (element: HTMLElement, options: Record<string, unknown>) => WidgetId; remove: (id: WidgetId) => void; reset: (id: WidgetId) => void }
declare global { interface Window { turnstile?: TurnstileApi } }

const siteKey = (import.meta.env.VITE_TURNSTILE_SITE_KEY || "").trim()

export function Turnstile({ onToken, resetSignal = 0 }: { onToken: (token: string) => void; resetSignal?: number }) {
  const containerRef = useRef<HTMLDivElement>(null)
  const widgetRef = useRef<WidgetId | null>(null)
  useEffect(() => {
    if (!siteKey) return
    let disposed = false
    const render = () => {
      if (disposed || !containerRef.current || !window.turnstile) return
      widgetRef.current = window.turnstile.render(containerRef.current, { sitekey: siteKey, theme: "auto", size: "flexible", callback: onToken, "error-callback": () => onToken(""), "expired-callback": () => onToken("") })
    }
    const existing = document.getElementById("cloudflare-turnstile-script")
    if (window.turnstile) render()
    else if (existing) existing.addEventListener("load", render)
    else { const script = document.createElement("script"); script.id = "cloudflare-turnstile-script"; script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js"; script.async = true; script.defer = true; script.addEventListener("load", render); document.head.appendChild(script) }
    return () => { disposed = true; existing?.removeEventListener("load", render); if (widgetRef.current !== null && window.turnstile) window.turnstile.remove(widgetRef.current) }
  }, [])
  useEffect(() => {
    if (resetSignal > 0 && widgetRef.current !== null && window.turnstile) {
      window.turnstile.reset(widgetRef.current)
    }
  }, [resetSignal])
  return siteKey ? <div ref={containerRef} className="login-turnstile" aria-label="安全验证" /> : null
}
