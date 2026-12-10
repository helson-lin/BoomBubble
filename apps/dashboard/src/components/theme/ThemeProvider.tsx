import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react"

import {
  applyThemePreference,
  nextThemePreference,
  readStoredTheme,
  resolveTheme,
  themeLabel,
  writeStoredTheme,
  type ResolvedTheme,
  type ThemePreference,
} from "@/lib/theme"

type ThemeContextValue = {
  preference: ThemePreference
  resolved: ResolvedTheme
  label: string
  setPreference: (preference: ThemePreference) => void
  cyclePreference: () => void
}

const ThemeContext = createContext<ThemeContextValue | null>(null)

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPreferenceState] = useState<ThemePreference>(() =>
    readStoredTheme(),
  )
  const [resolved, setResolved] = useState<ResolvedTheme>(() =>
    resolveTheme(readStoredTheme()),
  )

  const setPreference = useCallback((next: ThemePreference) => {
    setPreferenceState(next)
    writeStoredTheme(next)
    setResolved(applyThemePreference(next))
  }, [])

  const cyclePreference = useCallback(() => {
    setPreference(nextThemePreference(preference))
  }, [preference, setPreference])

  useEffect(() => {
    setResolved(applyThemePreference(preference))
  }, [preference])

  useEffect(() => {
    if (preference !== "system" || typeof window === "undefined") return
    const media = window.matchMedia("(prefers-color-scheme: dark)")
    const onChange = () => setResolved(applyThemePreference("system"))
    media.addEventListener("change", onChange)
    return () => media.removeEventListener("change", onChange)
  }, [preference])

  const value = useMemo(
    () => ({
      preference,
      resolved,
      label: themeLabel(preference),
      setPreference,
      cyclePreference,
    }),
    [preference, resolved, setPreference, cyclePreference],
  )

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  )
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext)
  if (!ctx) {
    throw new Error("useTheme must be used within ThemeProvider")
  }
  return ctx
}
