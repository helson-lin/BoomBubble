import { describe, expect, it } from "vitest"

import { apiErrorMessageFromText } from "@/lib/api"

describe("apiErrorMessageFromText", () => {
  it("shows FastAPI detail as readable upload copy", () => {
    expect(
      apiErrorMessageFromText(
        '{"detail":"file too large: IMG_2501.png"}',
        "上传失败",
      ),
    ).toBe("文件过大：IMG_2501.png")
  })

  it("flattens validation details instead of showing JSON", () => {
    expect(
      apiErrorMessageFromText(
        '{"detail":[{"loc":["body","files"],"msg":"至少上传一个文件"}]}',
        "请求失败",
      ),
    ).toBe("至少上传一个文件")
  })

  it("keeps plain-text server messages", () => {
    expect(apiErrorMessageFromText("服务暂时不可用", "请求失败")).toBe(
      "服务暂时不可用",
    )
  })
})
