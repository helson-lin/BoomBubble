import { describe, expect, it } from "vitest"
import { renderToStaticMarkup } from "react-dom/server"

import { MarkdownText, normalizeAgentMarkdown } from "./markdown"

describe("normalizeAgentMarkdown", () => {
  it("converts agent HTML blocks into renderable markdown", () => {
    expect(
      normalizeAgentMarkdown(
        "<h3>执行结果</h3><p><strong>完成</strong>，详情如下：</p><ul><li>项目一</li><li>项目二</li></ul><p>查看 <a href=\"https://example.com\">链接</a><br>下一行</p>",
      ),
    ).toBe("### 执行结果\n**完成**，详情如下：\n- 项目一\n- 项目二\n查看 链接\n下一行")
  })

  it("removes unknown tags without exposing the tag text", () => {
    expect(normalizeAgentMarkdown("<custom>正文</custom>")).toBe("正文")
  })

  it("does not alter HTML-looking content inside fenced code", () => {
    expect(normalizeAgentMarkdown("```html\n<h1>保留源码</h1>\n```\n<p>正文</p>")).toBe(
      "```html\n<h1>保留源码</h1>\n```\n正文",
    )
  })

  it("keeps standard markdown tables intact for MarkdownIt", () => {
    expect(
      normalizeAgentMarkdown(
        "| 节点 | 状态 |\n| --- | :---: |\n| 图片 | **完成** |",
      ),
    ).toBe("| 节点 | 状态 |\n| --- | :---: |\n| 图片 | **完成** |")
  })

  it("allows long auto-linked media URLs to wrap inside the message", () => {
    const url = `https://oss.example.com/jobs/${"a".repeat(180)}/generated-image.png`
    const markup = renderToStaticMarkup(<MarkdownText text={`输出：${url}`} />)

    expect(markup).toContain("break-all")
    expect(markup).toContain("[overflow-wrap:anywhere]")
    expect(markup).toContain(`href="${url}"`)
  })
})
