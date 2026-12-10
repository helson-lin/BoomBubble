import { describe, expect, it } from "vitest"

import {
  isThemePreference,
  nextThemePreference,
  resolveTheme,
  themeLabel,
} from "@/lib/theme"

describe("theme", () => {
  it("validates preference values", () => {
    expect(isThemePreference("dark")).toBe(true)
    expect(isThemePreference("light")).toBe(true)
    expect(isThemePreference("system")).toBe(true)
    expect(isThemePreference("auto")).toBe(false)
  })

  it("resolves explicit preferences without system", () => {
    expect(resolveTheme("dark")).toBe("dark")
    expect(resolveTheme("light")).toBe("light")
  })

  it("cycles dark → light → system → dark", () => {
    expect(nextThemePreference("dark")).toBe("light")
    expect(nextThemePreference("light")).toBe("system")
    expect(nextThemePreference("system")).toBe("dark")
  })

  it("labels preferences for the toggle affordance", () => {
    expect(themeLabel("dark")).toBe("深色")
    expect(themeLabel("light")).toBe("明亮")
    expect(themeLabel("system")).toBe("跟随系统")
  })
})
