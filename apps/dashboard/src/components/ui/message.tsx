import { useSyncExternalStore } from "react"
import { CheckCircle2, CircleAlert, Info, TriangleAlert, X } from "lucide-react"

import { closeMessage, getMessages, subscribeMessages, type MessageType } from "@/lib/message"
import { cn } from "@/lib/utils"

const ICONS: Record<MessageType, typeof Info> = {
  success: CheckCircle2,
  error: CircleAlert,
  info: Info,
  warning: TriangleAlert,
}

export function MessageViewport() {
  const messages = useSyncExternalStore(
    subscribeMessages,
    getMessages,
    () => [],
  )

  return (
    <div
      aria-label="消息通知"
      className="pointer-events-none fixed right-4 top-4 z-[120] flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2"
    >
      {messages.map((item) => {
        const Icon = ICONS[item.type]
        return (
          <div
            key={item.id}
            role={item.type === "error" ? "alert" : "status"}
            aria-live={item.type === "error" ? "assertive" : "polite"}
            className={cn(
              "pointer-events-auto flex items-start gap-3 rounded-xl border border-border bg-popover px-3.5 py-3 text-xs text-popover-foreground shadow-lg backdrop-blur-xl",
              item.type === "success" && "border-success/30",
              item.type === "error" && "border-destructive/35",
              item.type === "info" && "border-primary/30",
              item.type === "warning" && "border-[color:var(--warning)]/35",
            )}
          >
            <Icon
              className={cn(
                "mt-0.5 size-4 shrink-0",
                item.type === "success" && "text-success",
                item.type === "error" && "text-destructive",
                item.type === "info" && "text-primary",
                item.type === "warning" && "text-[color:var(--warning)]",
              )}
            />
            <span className="min-w-0 flex-1 leading-5 text-foreground/90">{item.content}</span>
            <button
              type="button"
              onClick={() => closeMessage(item.id)}
              className="-mr-1 inline-flex size-6 shrink-0 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-accent-foreground"
              aria-label="关闭通知"
            >
              <X className="size-3.5" />
            </button>
          </div>
        )
      })}
    </div>
  )
}
