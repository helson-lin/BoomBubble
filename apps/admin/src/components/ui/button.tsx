import { Slot } from "@radix-ui/react-slot"
import { cva, type VariantProps } from "class-variance-authority"
import type { ComponentProps } from "react"
import { cn } from "../../lib/utils"

export const buttonVariants = cva("ui-button", {
  variants: {
    variant: { default: "ui-button-default", outline: "ui-button-outline", ghost: "ui-button-ghost", destructive: "ui-button-destructive", link: "ui-button-link" },
    size: { default: "ui-button-default-size", sm: "ui-button-sm", icon: "ui-button-icon" },
  },
  defaultVariants: { variant: "default", size: "default" },
})

export function Button({ className, variant, size, asChild = false, ...props }: ComponentProps<"button"> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Component = asChild ? Slot : "button"
  return <Component data-slot="button" className={cn(buttonVariants({ variant, size }), className)} {...props} />
}
