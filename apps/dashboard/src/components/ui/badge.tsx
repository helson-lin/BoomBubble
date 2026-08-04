import type { ComponentProps } from "react"
import { cva, type VariantProps } from "class-variance-authority"

import { cn } from "@/lib/utils"

const badgeVariants = cva(
  "inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium transition-colors",
  {
    variants: {
      variant: {
        default: "border-transparent bg-primary text-primary-foreground",
        secondary: "border-transparent bg-secondary text-secondary-foreground",
        outline: "text-foreground",
        success:
          "border-transparent bg-[color:oklch(0.72_0.12_155/0.2)] text-[color:oklch(0.82_0.1_155)]",
        warning:
          "border-transparent bg-[color:oklch(0.78_0.12_85/0.2)] text-[color:oklch(0.88_0.08_85)]",
        danger:
          "border-transparent bg-[color:oklch(0.62_0.18_25/0.22)] text-[color:oklch(0.78_0.12_25)]",
        muted: "border-transparent bg-muted text-muted-foreground",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
)

function Badge({
  className,
  variant,
  ...props
}: ComponentProps<"div"> & VariantProps<typeof badgeVariants>) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />
}

export { Badge, badgeVariants }
