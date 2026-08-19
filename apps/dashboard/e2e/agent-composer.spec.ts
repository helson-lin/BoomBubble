import { expect, test } from "@playwright/test"

test("Agent composer starters and compact tool row match the docked interaction", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")

  const input = page.getByPlaceholder(/描述你想完成的任务/)
  await expect(page.getByRole("button", { name: "优化创作提示" })).toBeVisible()
  await expect(page.getByRole("button", { name: "分析当前画布" })).toBeVisible()
  await expect(page.getByRole("button", { name: "添加附件" })).toBeVisible()
  await expect(page.getByRole("button", { name: "选择 Skill" })).toBeVisible()
  await expect(
    page.getByRole("button", { name: "选择 Agent 模型" }),
  ).toBeVisible()

  const iconButtons = [
    page.getByRole("button", { name: "添加附件" }),
    page.getByRole("button", { name: "选择 Skill" }),
    page.getByRole("button", { name: /选择 Agent 权限/ }),
    page.getByRole("button", { name: "发送给 Agent" }),
  ]
  for (const button of iconButtons) {
    await expect(button).toHaveCSS("width", "40px")
    await expect(button).toHaveCSS("height", "40px")
    await expect(button.locator("svg").first()).toHaveCSS("width", "20px")
    await expect(button.locator("svg").first()).toHaveCSS("height", "20px")
  }

  await page.getByRole("button", { name: "优化创作提示" }).click()
  await expect(input).toHaveValue(
    "帮我把当前创作想法整理成更清晰、可执行的提示词。",
  )
  await expect(page.getByRole("button", { name: "发送给 Agent" })).toBeEnabled()

  await page.getByRole("button", { name: "隐藏快捷建议" }).click()
  await expect(page.getByRole("button", { name: "优化创作提示" })).toHaveCount(
    0,
  )

  await page.getByRole("button", { name: /选择 Agent 权限/ }).click()
  await expect(page.getByText("Agent 权限", { exact: true })).toBeVisible()
  await page.getByText("可执行", { exact: true }).click()
  await expect(page.getByRole("button", { name: /当前可执行/ })).toBeVisible()
})
