import { useState, type ComponentType } from "react"
import { FolderKanban, Images, Settings2 } from "lucide-react"

import { ThemeToggle } from "@/components/theme/ThemeToggle"
import { SkillIcon } from "@/components/ui/skill-icon"
import { cn } from "@/lib/utils"

export type NavKey = "projects" | "assets" | "skills" | "settings" | "canvas"

type NavIcon = ComponentType<{
  className?: string
  strokeWidth?: number | string
}>

const ITEMS: {
  key: NavKey
  label: string
  icon: NavIcon
  description: string
}[] = [
  {
    key: "projects",
    label: "项目",
    icon: FolderKanban,
    description: "全部成片任务",
  },
  {
    key: "assets",
    label: "资产",
    icon: Images,
    description: "上传的参考图",
  },
  {
    key: "skills",
    label: "Skill",
    icon: SkillIcon,
    description: "私有创作方法",
  },
  {
    key: "settings",
    label: "设置",
    icon: Settings2,
    description: "模型渠道与系统配置",
  },
]

/**
 * Auto-collapsed left rail: peeks as a thin edge; expands on hover / focus.
 */
export function AppSidebar({
  active,
  onSelect,
  showSettings = false,
}: {
  active: NavKey
  onSelect: (key: NavKey) => void
  showSettings?: boolean
}) {
  const [open, setOpen] = useState(false)

  return (
    <aside
      className="fixed left-0 top-1/2 z-50 -translate-y-1/2"
      aria-label="主导航"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocusCapture={() => setOpen(true)}
      onBlurCapture={(e) => {
        // Collapse when focus leaves the sidebar entirely
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
          setOpen(false)
        }
      }}
    >
      {/* Wider hit area so hover is easy when collapsed */}
      <div
        className={cn(
          "flex items-center py-12 transition-[padding] duration-300",
          open ? "pl-3 pr-4" : "pl-0 pr-3",
        )}
      >
        {/* Peek tab when collapsed */}
        <div
          className={cn(
            "pointer-events-none absolute left-0 top-1/2 h-16 w-1 -translate-y-1/2 rounded-r-md bg-primary/70 transition-opacity duration-300",
            open ? "opacity-0" : "opacity-100",
          )}
          aria-hidden
        />

        <nav
          className={cn(
            "glass flex flex-col items-center gap-1.5 rounded-xl p-1.5",
            "origin-left transition-all duration-300 ease-out",
            open
              ? "translate-x-0 scale-100 opacity-100 shadow-[0_12px_40px_oklch(0_0_0/0.45)]"
              : "-translate-x-[calc(100%-10px)] scale-[0.92] opacity-70",
          )}
        >
          {ITEMS.filter((item) => item.key !== "settings" || showSettings).map((item) => {
            const Icon = item.icon
            const on = active === item.key
            return (
              <button
                key={item.key}
                type="button"
                title={`${item.label} · ${item.description}`}
                aria-label={item.label}
                aria-current={on ? "page" : undefined}
                onClick={() => onSelect(item.key)}
                className={cn(
                  "flex flex-col items-center justify-center rounded-lg transition",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  open ? "size-11" : "size-9",
                  on
                    ? "bg-primary text-primary-foreground shadow-[0_4px_16px_color-mix(in_oklch,var(--primary)_35%,transparent)]"
                    : "text-muted-foreground hover:bg-[var(--hover-fill)] hover:text-foreground",
                )}
              >
                <Icon
                  className={cn(open ? "size-[1.15rem]" : "size-4")}
                  strokeWidth={1.75}
                />
                <span
                  className={cn(
                    "overflow-hidden text-[10px] font-medium leading-none transition-all duration-300",
                    open
                      ? "mt-0.5 max-h-4 opacity-100"
                      : "mt-0 max-h-0 opacity-0",
                  )}
                >
                  {item.label}
                </span>
              </button>
            )
          })}
          <div
            className={cn(
              "mt-0.5 border-t border-border/60 pt-1.5",
              open ? "w-11" : "w-9",
            )}
          >
            <ThemeToggle compact className={open ? "size-11 w-full" : undefined} />
          </div>
        </nav>
      </div>
    </aside>
  )
}
