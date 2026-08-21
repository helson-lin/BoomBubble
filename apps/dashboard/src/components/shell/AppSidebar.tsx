import { useState, type ComponentType } from "react";
import {
  FolderKanban,
  Images,
  Loader2,
  LogOut,
  Settings2,
  Sparkles,
} from "lucide-react";

import { ThemeToggle } from "@/components/theme/ThemeToggle";
import { SkillIcon } from "@/components/ui/skill-icon";
import { cn } from "@/lib/utils";

export type NavKey = "projects" | "assets" | "skills" | "settings" | "canvas";

type NavIcon = ComponentType<{
  className?: string;
  strokeWidth?: number | string;
}>;

const ITEMS: {
  key: NavKey;
  label: string;
  icon: NavIcon;
  description: string;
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
];

/** Persistent icon rail inspired by Laper: labels reveal on hover/focus. */
export function AppSidebar({
  active,
  onSelect,
  onLogout,
  loggingOut = false,
  showSettings = false,
}: {
  active: NavKey;
  onSelect: (key: NavKey) => void;
  onLogout?: () => void;
  loggingOut?: boolean;
  showSettings?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const labelClassName = cn(
    "min-w-0 whitespace-nowrap text-[13px] font-medium transition-[max-width,opacity,transform] duration-200 ease-out",
    expanded
      ? "max-w-36 translate-x-0 opacity-100"
      : "max-w-0 -translate-x-1 opacity-0",
  );

  return (
    <aside
      data-sidebar-expanded={expanded}
      className={cn(
        "fixed inset-y-0 left-0 z-[80] overflow-visible transition-[width] duration-200 ease-out",
        expanded ? "w-56" : "w-16",
      )}
      aria-label="主导航"
      onPointerEnter={() => setExpanded(true)}
      onPointerLeave={() => setExpanded(false)}
      onFocusCapture={() => setExpanded(true)}
      onBlurCapture={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          setExpanded(false);
        }
      }}
    >
      <div
        data-sidebar-surface="floating"
        className={cn(
          "flex h-full origin-left flex-col overflow-hidden rounded-r-md ring-1 backdrop-blur-md ring-inset transition-[width,background-color,box-shadow] duration-200 ease-out",
          expanded
            ? "w-56 bg-background/95 shadow-[14px_0_36px_oklch(0_0_0/0.14)] ring-border/70 backdrop-blur-xl"
            : "w-16 bg-transparent shadow-none ring-transparent",
        )}
      >
        <div className="flex h-16 shrink-0 items-center px-3">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground shadow-sm">
            <Sparkles className="size-[18px]" strokeWidth={1.8} />
          </span>
          <span
            aria-hidden
            className={cn(
              labelClassName,
              "pl-3 text-sm font-semibold tracking-tight",
            )}
          >
            BoomBuble
          </span>
        </div>

        <nav
          data-sidebar-placement="top"
          className="flex min-h-0 flex-1 flex-col justify-start gap-1 px-3 pb-4 pt-2"
        >
          {ITEMS.filter((item) => item.key !== "settings" || showSettings).map(
            (item) => {
              const Icon = item.icon;
              const on = active === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  title={`${item.label} · ${item.description}`}
                  aria-label={item.label}
                  aria-current={on ? "page" : undefined}
                  onClick={(event) => {
                    setExpanded(false);
                    event.currentTarget.blur();
                    onSelect(item.key);
                  }}
                  className={cn(
                    "group/item flex h-10 w-full min-w-0 items-center overflow-hidden rounded-sm transition-colors",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    on
                      ? "bg-accent text-accent-foreground"
                      : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
                  )}
                >
                  <span className="flex size-10 shrink-0 items-center justify-center">
                    <Icon
                      className={cn(
                        "size-[18px]",
                        item.key === "skills" && "scale-[1.35]",
                      )}
                      strokeWidth={1.75}
                    />
                  </span>
                  <span
                    data-sidebar-label={item.label}
                    aria-hidden
                    className={cn(labelClassName, "pr-3")}
                  >
                    {item.label}
                  </span>
                </button>
              );
            },
          )}
        </nav>

        <div
          className={cn(
            "mx-3 shrink-0 space-y-1 py-3 transition-shadow",
            expanded && "shadow-[inset_0_1px_0_var(--border)]",
          )}
        >
          <ThemeToggle
            compact
            compactLabel="外观"
            className="h-10 w-full justify-start overflow-hidden rounded-sm"
            compactLabelClassName={labelClassName}
          />
          {onLogout && (
            <button
              type="button"
              title="退出当前会话"
              aria-label="退出"
              disabled={loggingOut}
              onClick={(event) => {
                setExpanded(false);
                event.currentTarget.blur();
                onLogout();
              }}
              className="flex h-10 w-full min-w-0 items-center overflow-hidden rounded-sm text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
            >
              <span className="flex size-10 shrink-0 items-center justify-center">
                {loggingOut ? (
                  <Loader2
                    className="size-[18px] animate-spin"
                    strokeWidth={1.75}
                  />
                ) : (
                  <LogOut className="size-[18px]" strokeWidth={1.75} />
                )}
              </span>
              <span aria-hidden className={cn(labelClassName, "pr-3")}>
                {loggingOut ? "退出中" : "退出"}
              </span>
            </button>
          )}
        </div>
      </div>
    </aside>
  );
}
