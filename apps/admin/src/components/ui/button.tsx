import type { ButtonHTMLAttributes } from "react"
import { cn } from "../../lib/utils"

type Variant = "default" | "outline" | "ghost" | "destructive" | "link"
type Size = "default" | "sm" | "icon"

export function Button({ className, variant = "default", size = "default", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size }) {
  return <button className={cn("ui-button", `ui-button-${variant}`, `ui-button-${size}`, className)} {...props} />
}
