import { useEffect, useRef } from "react"

type TurnstileWidgetId = string | number

type TurnstileOptions = {
  sitekey: string
  theme?: "auto" | "light" | "dark"
  size?: "normal" | "flexible" | "compact"
  callback: (token: string) => void
  "error-callback": () => void
  "expired-callback": () => void
  "timeout-callback": () => void
}

type TurnstileApi = {
  render: (container: HTMLElement, options: TurnstileOptions) => TurnstileWidgetId
  remove: (widgetId: TurnstileWidgetId) => void
  reset: (widgetId: TurnstileWidgetId) => void
}

declare global {
  interface Window {
    turnstile?: TurnstileApi
  }
}

const TURNSTILE_SCRIPT_ID = "cloudflare-turnstile-script"
const TURNSTILE_SCRIPT_SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js"

export const TURNSTILE_SITE_KEY = (import.meta.env.VITE_TURNSTILE_SITE_KEY || "").trim()

export function TurnstileWidget({
  onToken,
  onError,
  resetSignal = 0,
}: {
  onToken: (token: string) => void
  onError: () => void
  resetSignal?: number
}) {
  const containerRef = useRef<HTMLDivElement>(null)
  const widgetIdRef = useRef<TurnstileWidgetId | null>(null)
  const onTokenRef = useRef(onToken)
  const onErrorRef = useRef(onError)

  useEffect(() => {
    onTokenRef.current = onToken
    onErrorRef.current = onError
  }, [onError, onToken])

  useEffect(() => {
    if (!TURNSTILE_SITE_KEY) return

    let disposed = false
    const render = () => {
      if (disposed || !containerRef.current || !window.turnstile) return
      widgetIdRef.current = window.turnstile.render(containerRef.current, {
        sitekey: TURNSTILE_SITE_KEY,
        theme: "auto",
        size: "flexible",
        callback: (token) => onTokenRef.current(token),
        "error-callback": () => onErrorRef.current(),
        "expired-callback": () => onTokenRef.current(""),
        "timeout-callback": () => onTokenRef.current(""),
      })
    }

    const existingScript = document.getElementById(TURNSTILE_SCRIPT_ID)
    if (window.turnstile) {
      render()
    } else if (existingScript) {
      existingScript.addEventListener("load", render)
    } else {
      const script = document.createElement("script")
      script.id = TURNSTILE_SCRIPT_ID
      script.src = TURNSTILE_SCRIPT_SRC
      script.async = true
      script.defer = true
      script.addEventListener("load", render)
      script.addEventListener("error", () => onErrorRef.current())
      document.head.appendChild(script)
    }

    return () => {
      disposed = true
      existingScript?.removeEventListener("load", render)
      if (widgetIdRef.current !== null && window.turnstile) {
        window.turnstile.remove(widgetIdRef.current)
        widgetIdRef.current = null
      }
    }
  }, [])

  useEffect(() => {
    if (
      resetSignal > 0 &&
      widgetIdRef.current !== null &&
      window.turnstile
    ) {
      window.turnstile.reset(widgetIdRef.current)
    }
  }, [resetSignal])

  if (!TURNSTILE_SITE_KEY) return null

  return <div ref={containerRef} className="login-turnstile" aria-label="安全验证" />
}
