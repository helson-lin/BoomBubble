import type { ComponentType } from "react"
import {
  FolderKanban,
  Images,
  Loader2,
  LogOut,
  Settings2,
  Sparkles,
} from "lucide-react"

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

/** Persistent icon rail inspired by Laper: labels reveal on hover/focus. */
export function AppSidebar({
  active,
  onSelect,
  onLogout,
  loggingOut = false,
  showSettings = false,
}: {
  active: NavKey
  onSelect: (key: NavKey) => void
  onLogout?: () => void
  loggingOut?: boolean
  showSettings?: boolean
}) {
  return (
    <aside
      className="group/sidebar fixed inset-y-0 left-0 z-[80] w-16 overflow-visible transition-[width] duration-200 ease-out hover:w-56 focus-within:w-56"
      aria-label="主导航"
    >
      <div
        data-sidebar-surface="floating"
        className="flex h-full w-16 origin-left flex-col overflow-hidden rounded-r-md bg-transparent shadow-none ring-1 ring-inset ring-transparent transition-[width,background-color,box-shadow] duration-200 ease-out group-hover/sidebar:w-56 group-hover/sidebar:bg-background/95 group-hover/sidebar:shadow-[14px_0_36px_oklch(0_0_0/0.14)] group-hover/sidebar:ring-border/70 group-hover/sidebar:backdrop-blur-xl group-focus-within/sidebar:w-56 group-focus-within/sidebar:bg-background/95 group-focus-within/sidebar:shadow-[14px_0_36px_oklch(0_0_0/0.14)] group-focus-within/sidebar:ring-border/70 group-focus-within/sidebar:backdrop-blur-xl"
      >
        <div className="flex h-16 shrink-0 items-center px-3">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground shadow-sm">
            <Sparkles className="size-[18px]" strokeWidth={1.8} />
          </span>
          <span
            aria-hidden
            className="min-w-0 max-w-0 -translate-x-1 whitespace-nowrap pl-3 text-sm font-semibold tracking-tight opacity-0 transition-[max-width,opacity,transform] duration-200 ease-out group-hover/sidebar:max-w-36 group-hover/sidebar:translate-x-0 group-hover/sidebar:opacity-100 group-focus-within/sidebar:max-w-36 group-focus-within/sidebar:translate-x-0 group-focus-within/sidebar:opacity-100"
          >
            BoomBuble
          </span>
        </div>

        <nav
          data-sidebar-placement="top"
          className="flex min-h-0 flex-1 flex-col justify-start gap-1 px-3 pb-4 pt-2"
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
                  "group/item flex h-10 w-full min-w-0 items-center overflow-hidden rounded-sm transition-colors",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  on
                    ? "bg-accent text-accent-foreground"
                    : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
                )}
              >
                <span className="flex size-10 shrink-0 items-center justify-center">
                  <Icon className="size-[18px]" strokeWidth={1.75} />
                </span>
                <span
                  data-sidebar-label={item.label}
                  aria-hidden
                  className="min-w-0 max-w-0 -translate-x-1 whitespace-nowrap pr-3 text-[13px] font-medium opacity-0 transition-[max-width,opacity,transform] duration-200 ease-out group-hover/sidebar:max-w-36 group-hover/sidebar:translate-x-0 group-hover/sidebar:opacity-100 group-focus-within/sidebar:max-w-36 group-focus-within/sidebar:translate-x-0 group-focus-within/sidebar:opacity-100"
                >
                  {item.label}
                </span>
              </button>
            )
          })}
        </nav>

        <div className="mx-3 shrink-0 space-y-1 py-3 transition-shadow group-hover/sidebar:shadow-[inset_0_1px_0_var(--border)] group-focus-within/sidebar:shadow-[inset_0_1px_0_var(--border)]">
          <ThemeToggle
            compact
            compactLabel="外观"
            className="h-10 w-full justify-start overflow-hidden rounded-sm"
            compactLabelClassName="min-w-0 max-w-0 -translate-x-1 whitespace-nowrap text-[13px] font-medium opacity-0 transition-[max-width,opacity,transform] duration-200 ease-out group-hover/sidebar:max-w-36 group-hover/sidebar:translate-x-0 group-hover/sidebar:opacity-100 group-focus-within/sidebar:max-w-36 group-focus-within/sidebar:translate-x-0 group-focus-within/sidebar:opacity-100"
          />
          {onLogout && (
            <button
              type="button"
              title="退出当前会话"
              aria-label="退出"
              disabled={loggingOut}
              onClick={onLogout}
              className="flex h-10 w-full min-w-0 items-center overflow-hidden rounded-sm text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
            >
              <span className="flex size-10 shrink-0 items-center justify-center">
                {loggingOut ? (
                  <Loader2 className="size-[18px] animate-spin" strokeWidth={1.75} />
                ) : (
                  <LogOut className="size-[18px]" strokeWidth={1.75} />
                )}
              </span>
              <span
                aria-hidden
                className="min-w-0 max-w-0 -translate-x-1 whitespace-nowrap pr-3 text-[13px] font-medium opacity-0 transition-[max-width,opacity,transform] duration-200 ease-out group-hover/sidebar:max-w-36 group-hover/sidebar:translate-x-0 group-hover/sidebar:opacity-100 group-focus-within/sidebar:max-w-36 group-focus-within/sidebar:translate-x-0 group-focus-within/sidebar:opacity-100"
              >
                {loggingOut ? "退出中" : "退出"}
              </span>
            </button>
          )}
        </div>
      </div>
    </aside>
  )
}
