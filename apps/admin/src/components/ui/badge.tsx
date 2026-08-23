import type { HTMLAttributes } from "react"
import { cn } from "../../lib/utils"

export function Badge({ className, variant = "default", ...props }: HTMLAttributes<HTMLSpanElement> & { variant?: "default" | "secondary" | "success" | "warning" | "destructive" }) {
  return <span className={cn("ui-badge", `ui-badge-${variant}`, className)} {...props} />
}
