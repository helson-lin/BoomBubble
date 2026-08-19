import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

import { ThemeProvider } from "@/components/theme/ThemeProvider"

import { AppSidebar } from "./AppSidebar"

function renderSidebar(showSettings = true) {
  return renderToStaticMarkup(
    <ThemeProvider>
      <AppSidebar
        active="projects"
        onLogout={vi.fn()}
        showSettings={showSettings}
        onSelect={vi.fn()}
      />
    </ThemeProvider>,
  )
}

describe("AppSidebar", () => {
  it("keeps the collapsed icon rail visible by default", () => {
    const html = renderSidebar()

    expect(html).toContain('aria-label="主导航"')
    expect(html).toContain("inset-y-0")
    expect(html).toContain("w-16")
    expect(html).toContain('data-sidebar-expanded="false"')
    expect(html).toContain('data-sidebar-surface="floating"')
    expect(html).toContain("bg-transparent")
    expect(html).not.toContain("hover:w-56")
    expect(html).not.toContain("focus-within:w-56")
    expect(html).not.toContain("-translate-x-[calc(100%-10px)]")
  })

  it("places borderless navigation items directly below the brand", () => {
    const html = renderSidebar()

    expect(html).toContain('data-sidebar-placement="top"')
    expect(html).toContain("justify-start")
    expect(html).toContain("rounded-sm transition-colors")
    expect(html).not.toContain("justify-center gap-1.5")
    expect(html).not.toContain("rounded-xl border")
    expect(html).not.toContain("space-y-1 border-t")
  })

  it("keeps labels in the navigation for hover, focus and assistive access", () => {
    const html = renderSidebar()

    for (const label of ["项目", "资产", "Skill", "设置"]) {
      expect(html).toContain(`aria-label="${label}"`)
      expect(html).toContain(`data-sidebar-label="${label}"`)
    }
    expect(html).toContain('aria-current="page"')
    expect(html).toContain("max-w-0 -translate-x-1 opacity-0")
    expect(html).not.toContain("group-hover/sidebar:opacity-100")
    expect(html).not.toContain("group-focus-within/sidebar:opacity-100")
    expect(html).toContain("BoomBuble")
    expect(html).toContain('aria-label="退出"')
  })

  it("omits admin settings when they are unavailable", () => {
    const html = renderSidebar(false)

    expect(html).not.toContain('data-sidebar-label="设置"')
  })
})
