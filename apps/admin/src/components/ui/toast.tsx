import { createContext, useContext, useMemo, useState, type ReactNode } from "react"
import { X } from "lucide-react"
import { cn } from "../../lib/utils"

type Toast = { id: number; title: string; variant: "default" | "destructive" }
type ToastApi = { toast: (title: string, variant?: Toast["variant"]) => void }
const ToastContext = createContext<ToastApi | null>(null)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const value = useMemo<ToastApi>(() => ({ toast: (title, variant = "default") => { const id = Date.now() + Math.random(); setToasts((current) => [...current, { id, title, variant }]); window.setTimeout(() => setToasts((current) => current.filter((item) => item.id !== id)), 3500) } }), [])
  return <ToastContext.Provider value={value}>{children}<div className="ui-toast-viewport" aria-live="polite">{toasts.map((item) => <div key={item.id} className={cn("ui-toast", item.variant === "destructive" && "ui-toast-destructive")}><span>{item.title}</span><button type="button" aria-label="关闭通知" onClick={() => setToasts((current) => current.filter((toast) => toast.id !== item.id))}><X size={14} /></button></div>)}</div></ToastContext.Provider>
}

export function useToast() { const context = useContext(ToastContext); if (!context) throw new Error("useToast must be used within ToastProvider"); return context }
