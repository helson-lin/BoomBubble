import { expect, test } from "@playwright/test"

test("create → publish → bind → agent turn → unbind Skill", async ({
  page,
  request,
}) => {
  const resetResponse = await request.post("http://127.0.0.1:18100/__e2e/reset")
  expect(resetResponse.ok()).toBe(true)

  const skillName = "E2E 广告短片 Skill"

  await page.goto("/skills")
  await expect(
    page.getByRole("heading", { name: "Skill", exact: true }),
  ).toBeVisible()
  await page.getByRole("button", { name: "新建", exact: true }).click()
  await expect(page.getByText("已创建草稿", { exact: false })).toBeVisible()

  const nameInput = page.locator("label", { hasText: "名称" }).getByRole("textbox")
  await nameInput.fill(skillName)
  const instructions = page
    .locator("label", { hasText: "说明与约束" })
    .getByRole("textbox")
  await instructions.fill("先锁定主体，再出三镜短片；禁用文字水印。")

  // Cover is required: upload an image (library pick is not offered).
  await expect(page.getByRole("heading", { name: /封面图/ })).toBeVisible()
  const coverSection = page.locator("section").filter({ hasText: "封面图" })
  await coverSection.locator('input[type="file"]').setInputFiles({
    name: "e2e-skill-cover.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO5W2XQAAAAASUVORK5CYII=",
      "base64",
    ),
  })
  await expect(coverSection.getByRole("button", { name: "重新上传" })).toBeVisible({
    timeout: 8_000,
  })

  await page.getByRole("button", { name: "校验预览" }).click()
  await expect(page.getByText("校验通过", { exact: false })).toBeVisible()
  await expect(page.getByText("will_execute=false")).toBeVisible()
  await expect(page.getByText("media_tasks=0")).toBeVisible()

  await page.getByRole("button", { name: "发布版本" }).click()
  await expect(page.getByText("已发布 v1。", { exact: true })).toBeVisible()
  // Back to asset-style grid list
  await page.getByRole("button", { name: "关闭编辑" }).click()
  await expect(
    page.getByRole("heading", { name: "Skill", exact: true }),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: `编辑 ${skillName}` }),
  ).toBeVisible()

  // Manual canvas still works without Agent / Skill.
  await page.goto("/projects/new")
  await expect(page.getByRole("button", { name: "添加文本节点" })).toBeVisible()
  await page.getByRole("button", { name: "添加文本节点" }).click()
  await page.locator("[data-free-node]").first().dblclick()
  await page.getByRole("textbox", { name: "编辑文本节点内容" }).fill("无 Skill 手动画布仍可运行")
  await page.getByRole("button", { name: "发送生成请求" }).click()
  await expect(
    page.getByRole("status").filter({ hasText: "已提交 1 个画布任务" }),
  ).toBeVisible()
  await expect(page).toHaveURL(/\/projects\/00000000-0000-4000-8000-000000000001$/)

  // Open Agent, create session, bind published Skill.
  await page.getByRole("button", { name: "新建 Agent 会话" }).click()
  const skillPicker = page.getByRole("button", { name: "选择 Skill" })
  await expect(skillPicker).toBeEnabled({ timeout: 8_000 })
  await skillPicker.click()
  await expect(page.getByText("已发布 Skill")).toBeVisible()
  await page.getByRole("button", { name: skillName }).click()
  await expect(skillPicker).toContainText(skillName)
  await expect(skillPicker).toHaveAttribute(
    "title",
    new RegExp(`${skillName}.*v1`),
  )

  // Agent turn with bound Skill still streams a reply (optional assistant path).
  const agentInput = page.getByPlaceholder("描述你想完成的任务，例如：帮我整理这份会议记录，输出行动项和负责人…")
  await expect(agentInput).toBeVisible()
  await agentInput.fill("按绑定 Skill 继续")
  await page.getByRole("button", { name: "发送给 Agent" }).click()
  await expect(page.getByText(/已按 Skill|继续使用当前画布/)).toBeVisible({
    timeout: 10_000,
  })

  // Unbind — chip returns to icon-only (aria-label stays 选择 Skill)
  await skillPicker.click()
  await page.getByRole("button", { name: "取消绑定" }).click()
  await expect(skillPicker).not.toContainText(skillName)
  await expect(skillPicker).toHaveAttribute(
    "title",
    "选择已发布的 Creative Skill",
  )

  const stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  expect(stateResponse.ok()).toBe(true)
  const state = await stateResponse.json()
  expect(state.skills).toHaveLength(1)
  expect(state.skills[0].status).toBe("active")
  expect(state.skills[0].current_version).toBe(1)
  expect(state.skills[0].draft_manifest.name).toBe(skillName)
  expect(state.agentSessions[0].skill_binding).toBeNull()
  expect(state.agentMessages.length).toBeGreaterThanOrEqual(1)
  expect(state.createPayloads[0]).toMatchObject({ work_mode: "free" })
  expect(state.createPayloads[0]).not.toHaveProperty("agent_message")
})
