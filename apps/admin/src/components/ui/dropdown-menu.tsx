import * as DropdownPrimitive from "@radix-ui/react-dropdown-menu"
import type { ReactNode } from "react"
import { cn } from "../../lib/utils"

export const DropdownMenu = DropdownPrimitive.Root
export const DropdownMenuTrigger = DropdownPrimitive.Trigger
export function DropdownMenuContent({ className, ...props }: DropdownPrimitive.DropdownMenuContentProps) { return <DropdownPrimitive.Portal><DropdownPrimitive.Content sideOffset={6} className={cn("ui-dropdown-content", className)} {...props} /></DropdownPrimitive.Portal> }
export function DropdownMenuItem({ className, ...props }: DropdownPrimitive.DropdownMenuItemProps) { return <DropdownPrimitive.Item className={cn("ui-dropdown-item", className)} {...props} /> }
