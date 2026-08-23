import type { HTMLAttributes } from "react"
import { cn } from "../../lib/utils"

export function Avatar({ className, children, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("ui-avatar", className)} {...props}>{children}</div>
}
