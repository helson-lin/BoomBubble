import { cn } from "@/lib/utils"

/**
 * Dot-matrix blinking loader — the single unified "loading" animation for
 * canvas nodes (image / video / task / pipeline nodes). Three dots blink in
 * phase; color is inherited via `text-*` (dots use `bg-current`).
 */
export function DotMatrixLoader({
  size = 4,
  gap = 3,
  className,
}: {
  /** Diameter of each dot in px. */
  size?: number
  /** Gap between dots in px. */
  gap?: number
  className?: string
}) {
  return (
    <span
      role="status"
      aria-label="加载中"
      className={cn("inline-flex items-center", className)}
      style={{ gap }}
    >
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="dot-blink rounded-full bg-current"
          style={{
            width: size,
            height: size,
            animationDelay: `${i * 0.18}s`,
          }}
        />
      ))}
    </span>
  )
}
