import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it, vi } from "vitest"

import { ComposerBar, type ComposerForm } from "./ComposerBar"

const form: ComposerForm = {
  product_id: "",
  product_name: "",
  price: "",
  category: "",
  selling_points: "",
  pain_points: "",
  target_audience: "",
  images: "",
  attachments: [],
  platform: "",
  style: "",
  template_id: "",
  hook_type: "",
  image_model: "",
  video_model: "",
  duration_sec: "",
  variant_count: "1",
  tts_enabled: false,
  cta: "",
  discount_text: "",
}

describe("ComposerBar read-only mode", () => {
  it("keeps Skill selectable before a new project has a job id", () => {
    const html = renderToStaticMarkup(
      <ComposerBar
        open
        form={form}
        onChange={vi.fn()}
        onSend={vi.fn()}
        onUpload={vi.fn()}
        onPrepareSkillMenu={vi.fn()}
        skillProjectReady={false}
        busy={false}
        uploading={false}
        error={null}
      />,
    )

    expect(html).toMatch(/<button[^>]*aria-label="选择 Skill"[^>]*>/)
    expect(html).not.toMatch(
      /<button[^>]*disabled=""[^>]*aria-label="选择 Skill"/,
    )
  })

  it("keeps history visible while disabling every Agent mutation entry", () => {
    const html = renderToStaticMarkup(
      <ComposerBar
        open
        readOnly
        form={form}
        onChange={vi.fn()}
        onSend={vi.fn()}
        onUpload={vi.fn()}
        busy={false}
        uploading={false}
        error={null}
      />,
    )

    expect(html).toContain('data-testid="agent-read-only"')
    expect(html).toContain("查看者只能浏览 Agent 记录")
    expect(html).toMatch(/<textarea[^>]*disabled=""/)
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*aria-label="新建 Agent 会话"/)
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*aria-label="发送给 Agent"/)
  })

  it("keeps the ordinary composer editable for writable projects", () => {
    const html = renderToStaticMarkup(
      <ComposerBar
        open
        form={form}
        onChange={vi.fn()}
        onSend={vi.fn()}
        onUpload={vi.fn()}
        busy={false}
        uploading={false}
        error={null}
      />,
    )
    const textarea = html.match(/<textarea[^>]*>/)?.[0]

    expect(html).not.toContain('data-testid="agent-read-only"')
    expect(textarea).toBeDefined()
    expect(textarea).not.toContain('disabled=""')
  })

  it("does not announce read-only mode before project access resolves", () => {
    const html = renderToStaticMarkup(
      <ComposerBar
        open
        readOnly
        accessPending
        form={form}
        onChange={vi.fn()}
        onSend={vi.fn()}
        onUpload={vi.fn()}
        busy={false}
        uploading={false}
        error={null}
      />,
    )

    expect(html).not.toContain('data-testid="agent-read-only"')
    expect(html).not.toContain("查看者只能浏览 Agent 记录")
    expect(html).toContain("正在校验项目权限…")
    expect(html).toMatch(/<textarea[^>]*disabled=""/)
  })
})
