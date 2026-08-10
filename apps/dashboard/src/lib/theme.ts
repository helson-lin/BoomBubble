/** Appearance theme for the dashboard (Obsidian Studio + daylight variant). */

export type ThemePreference = "dark" | "light" | "system"
export type ResolvedTheme = "dark" | "light"

export const THEME_STORAGE_KEY = "boombuble.theme"

export function isThemePreference(value: unknown): value is ThemePreference {
  return value === "dark" || value === "light" || value === "system"
}

export function readStoredTheme(): ThemePreference {
  try {
    const raw = localStorage.getItem(THEME_STORAGE_KEY)
    if (isThemePreference(raw)) return raw
  } catch {
    /* private mode / SSR */
  }
  return "dark"
}

export function writeStoredTheme(preference: ThemePreference): void {
  try {
    localStorage.setItem(THEME_STORAGE_KEY, preference)
  } catch {
    /* ignore */
  }
}

export function systemPrefersDark(): boolean {
  if (typeof window === "undefined" || !window.matchMedia) return true
  return window.matchMedia("(prefers-color-scheme: dark)").matches
}

export function resolveTheme(preference: ThemePreference): ResolvedTheme {
  if (preference === "system") {
    return systemPrefersDark() ? "dark" : "light"
  }
  return preference
}

/** Apply resolved theme classes on <html> (call before first paint when possible). */
export function applyResolvedTheme(resolved: ResolvedTheme): void {
  if (typeof document === "undefined") return
  const root = document.documentElement
  root.classList.toggle("dark", resolved === "dark")
  root.classList.toggle("light", resolved === "light")
  root.dataset.theme = resolved
  root.style.colorScheme = resolved
}

export function applyThemePreference(preference: ThemePreference): ResolvedTheme {
  const resolved = resolveTheme(preference)
  applyResolvedTheme(resolved)
  return resolved
}

export function nextThemePreference(
  current: ThemePreference,
): ThemePreference {
  if (current === "dark") return "light"
  if (current === "light") return "system"
  return "dark"
}

export function themeLabel(preference: ThemePreference): string {
  if (preference === "light") return "明亮"
  if (preference === "system") return "跟随系统"
  return "深色"
}
