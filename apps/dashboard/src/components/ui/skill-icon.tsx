import type { SVGProps } from "react"

import { cn } from "@/lib/utils"

export type SkillIconProps = SVGProps<SVGSVGElement> & {
  /** Pixel size when width/height not set via className. */
  size?: number | string
  strokeWidth?: number | string
  /**
   * Soft filled mark for badges / empty states.
   * Outline (default) matches Lucide stroke icons in the chrome.
   */
  variant?: "outline" | "solid"
}

/**
 * Product mark for Creative Skill — a “method pack”:
 * stacked craft cards + seal diamond. Distinct from generic AI sparkles.
 */
export function SkillIcon({
  className,
  size = 24,
  strokeWidth = 1.75,
  color = "currentColor",
  variant = "outline",
  ...props
}: SkillIconProps) {
  if (variant === "solid") {
    return (
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="none"
        className={cn("shrink-0", className)}
        aria-hidden
        {...props}
      >
        {/* Soft plate */}
        <rect
          x="3.5"
          y="3.5"
          width="17"
          height="17"
          rx="5"
          fill="currentColor"
          opacity="0.16"
        />
        {/* Back sheet */}
        <path
          d="M8 5.75h7.25A2.75 2.75 0 0 1 18 8.5v7.25"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
          opacity="0.55"
        />
        {/* Front method card */}
        <rect
          x="5.25"
          y="6.25"
          width="11.5"
          height="12.5"
          rx="2.4"
          fill="currentColor"
          opacity="0.22"
          stroke="currentColor"
          strokeWidth={strokeWidth}
        />
        {/* Method lines */}
        <path
          d="M8 10.25h6"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
        />
        <path
          d="M8 13h4.75"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          opacity="0.85"
        />
        <path
          d="M8 15.75h3.25"
          stroke="currentColor"
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          opacity="0.7"
        />
        {/* Seal diamond */}
        <path
          d="M15.1 14.85 16.35 16.1 15.1 17.35 13.85 16.1Z"
          fill="currentColor"
        />
      </svg>
    )
  }

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke={color}
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={cn("shrink-0", className)}
      aria-hidden
      {...props}
    >
      {/* Offset back edge — depth / version stack */}
      <path d="M8.25 5.5h7A2.75 2.75 0 0 1 18 8.25v7" opacity="0.55" />
      {/* Primary craft card */}
      <rect x="5.25" y="6.25" width="11.75" height="12.5" rx="2.5" />
      {/* Method rules */}
      <path d="M8.15 10.15h6.1" />
      <path d="M8.15 13h4.7" opacity="0.9" />
      <path d="M8.15 15.85h3.15" opacity="0.75" />
      {/* Seal: compact diamond (filled for weight at small sizes) */}
      <path
        d="M15.05 14.85 16.35 16.15 15.05 17.45 13.75 16.15Z"
        fill="currentColor"
        stroke="none"
      />
    </svg>
  )
}

/** Tiny inline mark for menus / chips (inherits text color). */
export function SkillIconBadge({
  className,
  ...props
}: Omit<SkillIconProps, "variant" | "size">) {
  return (
    <span
      className={cn(
        "inline-flex size-5 items-center justify-center rounded-md bg-primary/15 text-primary",
        className,
      )}
    >
      <SkillIcon size={13} strokeWidth={1.9} variant="outline" {...props} />
    </span>
  )
}
