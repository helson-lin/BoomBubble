import { expect, test } from "@playwright/test"

test("empty project runs and restores a text node without Agent", async ({ page, request }) => {
  const content = "E2E：空项目无需 Agent 也能可靠运行文本节点"
  const resetResponse = await request.post("http://127.0.0.1:18100/__e2e/reset")
  expect(resetResponse.ok()).toBe(true)

  await page.goto("/projects/new")
  await expect(page.getByRole("button", { name: "添加文本节点" })).toBeVisible()

  await page.getByRole("button", { name: "添加文本节点" }).click()
  // A meaningful edit materializes a stable project before any node runs.
  await expect(page).toHaveURL(/\/projects\/00000000-0000-4000-8000-000000000001$/)
  await page.locator("[data-free-node]").first().dblclick()
  const editor = page.getByRole("textbox", { name: "编辑文本节点内容" })
  await expect(editor).toBeVisible()
  await editor.fill(content)
  await page.getByRole("button", { name: "发送生成请求" }).click()

  await expect(
    page.getByRole("status").filter({ hasText: "已提交 1 个画布任务" }),
  ).toBeVisible()
  await expect(page).toHaveURL(/\/projects\/00000000-0000-4000-8000-000000000001$/)

  await page.getByRole("button", { name: /运行队列/ }).click()
  await expect(page.getByRole("heading", { name: "运行队列" })).toBeVisible()
  await expect(page.getByText("已完成", { exact: true })).toBeVisible({ timeout: 8_000 })
  await expect(page.getByRole("alertdialog", { name: "画布版本冲突" })).toHaveCount(0)
  await expect(page.getByText("服务器画布已有更新", { exact: false })).toHaveCount(0)

  await page.reload()
  await expect(page.getByText(content, { exact: true })).toBeVisible()
  await page.getByRole("button", { name: /运行队列/ }).click()
  await expect(page.getByText("已完成", { exact: true })).toBeVisible()

  await page.locator("[data-free-node]").first().click()
  await page.getByRole("button", { name: "版本与生成历史" }).click()
  await expect(page.getByRole("heading", { name: "版本与生成历史" })).toBeVisible()
  await expect(page.getByText("文本 · 生成历史", { exact: true })).toBeVisible()
  await expect(page.getByText(/v\d+ · 1 节点/).first()).toBeVisible()

  const stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  expect(stateResponse.ok()).toBe(true)
  const state = await stateResponse.json()
  expect(state.createPayloads).toHaveLength(1)
  expect(state.createPayloads[0]).toMatchObject({ work_mode: "free" })
  expect(state.createPayloads[0]).not.toHaveProperty("agent_message")
  expect(state.enqueuePayloads).toHaveLength(1)
  expect(state.enqueuePayloads[0]).toMatchObject({ scope: "selected", force: true })
  expect(state.graph.nodes[0]).toMatchObject({ kind: "text", content, status: "success" })
})

test("text node assistant can choose an LLM and attach a file", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")
  await page.getByRole("button", { name: "添加文本节点" }).click()
  await expect(page).toHaveURL(/\/projects\/00000000-0000-4000-8000-000000000001$/)

  await page.locator("[data-free-node]").first().click()
  const assistant = page.getByRole("dialog", { name: "AI 填写文本" })
  await expect(assistant).toBeVisible()
  const modelSelect = assistant.getByLabel("生成渠道与模型")
  await expect(modelSelect).toContainText("gpt-4.1-mini")
  await modelSelect.click({ force: true })
  await page.getByRole("option", { name: "DeepSeek / deepseek-reasoner" }).click()
  await expect(modelSelect).toContainText("deepseek-reasoner")

  await assistant.locator("[data-text-node-attachments]").setInputFiles({
    name: "ref.png",
    mimeType: "image/png",
    buffer: Buffer.from("fake-png"),
  })
  await expect(assistant.getByLabel("1 张参考图")).toBeVisible()

  await assistant.getByPlaceholder("描述你想生成的文本内容...").fill("根据附件写一句卖点")
  await assistant.getByRole("button", { name: "生成文本" }).click()
  await expect(assistant.getByText("这是独立 LLM 生成的剧本。", { exact: true })).toBeVisible()

  const stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  const state = await stateResponse.json()
  expect(state.agentMessages).toHaveLength(0)
  expect(state.textNodeLlmChats).toHaveLength(1)
  expect(state.textNodeLlmChats[0]).toMatchObject({
    message: "根据附件写一句卖点",
    llm_provider: "deepseek",
    llm_model: "deepseek-reasoner",
    reference_images: ["file:///uploads/e2e-text-ref.png"],
  })
})

test("text node inline editor fills the card body", async ({ page, request }) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")
  await page.getByRole("button", { name: "添加文本节点" }).click()
  await expect(page).toHaveURL(/\/projects\/00000000-0000-4000-8000-000000000001$/)

  const node = page.locator("[data-free-node]").first()
  await expect(node).toBeVisible()
  await node.locator(".node-empty-surface").dblclick()

  const editor = page.getByRole("textbox", { name: "编辑文本节点内容" })
  await expect(editor).toBeVisible()

  const plate = node.locator(".glass-node")
  const header = plate.locator(".cursor-grab").first()
  const [plateBox, headerBox, editorBox] = await Promise.all([
    plate.boundingBox(),
    header.boundingBox(),
    editor.boundingBox(),
  ])
  expect(plateBox && headerBox && editorBox).toBeTruthy()
  if (!plateBox || !headerBox || !editorBox) return

  const headerBottom = headerBox.y + headerBox.height
  const plateRight = plateBox.x + plateBox.width
  const plateBottom = plateBox.y + plateBox.height
  const editorRight = editorBox.x + editorBox.width
  const editorBottom = editorBox.y + editorBox.height

  expect(Math.abs(editorBox.y - headerBottom)).toBeLessThan(6)
  expect(Math.abs(editorBox.x - plateBox.x)).toBeLessThan(6)
  expect(Math.abs(editorRight - plateRight)).toBeLessThan(6)
  expect(Math.abs(editorBottom - plateBottom)).toBeLessThan(6)
  expect(editorBox.height).toBeGreaterThan(plateBox.height * 0.7)
})

test("an edited draft survives refresh before any node runs", async ({ page, request }) => {
  const content = "E2E：未运行草稿已自动落库"
  await request.post("http://127.0.0.1:18100/__e2e/reset")

  await page.goto("/projects/new")
  await page.getByRole("button", { name: "添加文本节点" }).click()
  await expect(page).toHaveURL(/\/projects\/00000000-0000-4000-8000-000000000001$/)

  const node = page.locator("[data-free-node]").first()
  await node.dblclick()
  await page.getByRole("textbox", { name: "编辑文本节点内容" }).fill(content)
  await page.keyboard.press("Escape")

  await expect.poll(async () => {
    const response = await request.get("http://127.0.0.1:18100/__e2e/state")
    const current = await response.json()
    return current.graph.nodes[0]?.content
  }).toBe(content)

  await page.reload()
  await expect(page.getByText(content, { exact: true })).toBeVisible()
  const stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  const state = await stateResponse.json()
  expect(state.createPayloads).toHaveLength(1)
  expect(state.enqueuePayloads).toHaveLength(0)
})

test("mobile starts with Agent collapsed and preserves its draft across toggles", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto("/projects/new")

  await expect(page.getByRole("button", { name: "展开创作 Agent" })).toBeVisible()
  await expect(page.getByRole("button", { name: "添加文本节点" })).toBeVisible()
  await page.getByRole("button", { name: "展开创作 Agent" }).click()
  const input = page.getByPlaceholder(/描述你想完成的任务/)
  await input.fill("移动端尚未发送的 Agent 草稿")
  await page.getByRole("button", { name: "收起 Agent" }).click()
  await page.getByRole("button", { name: "展开创作 Agent" }).click()
  await expect(input).toHaveValue("移动端尚未发送的 Agent 草稿")
})

test("analyze mode can continue the same goal with one explicit execute action", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")

  await page.getByPlaceholder(/描述你想完成的任务/).fill("生成一张产品图")
  await page.getByRole("button", { name: "发送给 Agent" }).click()
  await expect(page.getByText("当前模式未授权执行，画布没有被修改")).toBeVisible()
  await expect(page.locator("[data-free-node]")).toHaveCount(0)
  await page.getByRole("button", { name: "切换为执行并继续" }).click()
  await expect(page.getByText("我会继续使用当前画布。", { exact: true })).toBeVisible()

  const stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  const state = await stateResponse.json()
  expect(state.agentMessages).toHaveLength(2)
  expect(state.agentMessages[0]).toMatchObject({
    message: "生成一张产品图",
    execution_mode: "analyze",
  })
  expect(state.agentMessages[1]).toMatchObject({
    message: "生成一张产品图",
    execution_mode: "execute",
  })
})

test("background Agent lifecycle restores after refresh and advances visibly", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")
  await page.getByRole("button", { name: "添加文本节点" }).click()
  await expect(page).toHaveURL(/\/projects\/00000000-0000-4000-8000-000000000001$/)
  await request.post("http://127.0.0.1:18100/__e2e/agent-run", {
    data: { active: true, status: "waiting_task" },
  })

  await page.reload()
  await expect(page.getByRole("status").filter({ hasText: "后台生成" })).toBeVisible()
  await request.post("http://127.0.0.1:18100/__e2e/agent-run", {
    data: { active: true, status: "resume_pending" },
  })
  await expect(page.getByRole("status").filter({ hasText: "恢复中" })).toBeVisible({
    timeout: 5_000,
  })
  await request.post("http://127.0.0.1:18100/__e2e/agent-run", {
    data: { active: false, status: "completed" },
  })
  await expect(page.getByRole("status").filter({ hasText: "完成" })).toBeVisible({
    timeout: 5_000,
  })
})

test("Agent status polling retries a transient failure and clears on project switch", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")
  await page.getByRole("button", { name: "添加文本节点" }).click()
  await expect(page).toHaveURL(/\/projects\/00000000-0000-4000-8000-000000000001$/)
  await request.post("http://127.0.0.1:18100/__e2e/agent-run", {
    data: {
      active: true,
      status: "waiting_task",
      failures_remaining: 2,
    },
  })

  await page.reload()
  await expect(page.getByRole("status").filter({ hasText: "后台生成" })).toBeVisible({
    timeout: 8_000,
  })
  await expect.poll(async () => {
    const response = await request.get("http://127.0.0.1:18100/__e2e/state")
    return (await response.json()).agentRunRequestCount
  }).toBeGreaterThanOrEqual(3)

  await page.goto("/projects/new")
  await expect(page.getByRole("status").filter({ hasText: "后台生成" })).toHaveCount(0)
  await expect(page.getByPlaceholder(/描述你想完成的任务/)).toBeEnabled()
})

test("timeline node exposes an inline trim track and persists edits", async ({ page, request }) => {
  const resetResponse = await request.post("http://127.0.0.1:18100/__e2e/reset")
  expect(resetResponse.ok()).toBe(true)

  await page.goto("/projects/new")
  await page.getByRole("button", { name: "添加生视频节点" }).click()
  const videoNode = page.getByRole("group", {
    name: "生视频节点，按 Enter 打开配置",
  })
  await videoNode.press("Enter")
  await page
    .getByRole("toolbar", { name: "生视频快捷工具" })
    .getByRole("button", { name: "剪辑成片" })
    .click()

  const editor = page.getByRole("region", { name: "画布视频剪辑台" })
  await expect(editor).toBeVisible()
  const trimStart = editor.getByRole("slider", { name: "调整片段入点" })
  await expect(trimStart).toHaveAttribute("aria-valuenow", "0")
  await trimStart.press("ArrowRight")
  await expect(trimStart).toHaveAttribute("aria-valuenow", "0.1")
  await editor.getByRole("button", { name: "保存剪辑并合成" }).click()
  await expect(
    page.getByRole("status").filter({ hasText: "已提交 1 个画布任务" }),
  ).toBeVisible()

  const firstStateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  const firstState = await firstStateResponse.json()
  const firstTimeline = firstState.enqueueGraphSnapshots[0].nodes.find(
    (node: { kind: string }) => node.kind === "timeline",
  )
  const firstSourceId =
    firstTimeline.operationConfig.timeline_segments?.[0]?.source_id ||
    firstTimeline.operationConfig.clip_order[0]
  expect(firstTimeline.operationConfig.timeline_segments?.[0]).toMatchObject({
    source_id: firstSourceId,
    trim_start_sec: 0.1,
  })
  expect(firstTimeline.operationConfig.clip_edits).toMatchObject({
    [firstSourceId]: { trim_start_sec: 0.1 },
  })

  const timelineNode = page.getByRole("group", {
    name: "时间线成片节点，可直接裁剪",
  })
  await expect(timelineNode).toBeVisible()
  // Editor stays embedded on the node — re-select and continue trimming.
  await timelineNode.click()
  const existingEditor = page.getByRole("region", { name: "画布视频剪辑台" })
  const existingTrimStart = existingEditor.getByRole("slider", {
    name: "调整片段入点",
  })
  await expect(existingTrimStart).toHaveAttribute("aria-valuenow", "0.1")
  await existingTrimStart.press("ArrowRight")
  await expect(existingTrimStart).toHaveAttribute("aria-valuenow", "0.2")
  await existingEditor.getByRole("button", { name: "保存剪辑并合成" }).click()
  await expect.poll(async () => {
    const response = await request.get("http://127.0.0.1:18100/__e2e/state")
    const state = await response.json()
    return state.enqueueGraphSnapshots.length
  }).toBe(2)
  const secondStateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  const secondState = await secondStateResponse.json()
  const secondTimeline = secondState.enqueueGraphSnapshots[1].nodes.find(
    (node: { kind: string }) => node.kind === "timeline",
  )
  const secondSourceId =
    secondTimeline.operationConfig.timeline_segments?.[0]?.source_id ||
    secondTimeline.operationConfig.clip_order[0]
  expect(secondTimeline.operationConfig.timeline_segments?.[0]).toMatchObject({
    source_id: secondSourceId,
    trim_start_sec: 0.2,
  })
  expect(secondTimeline.operationConfig.clip_edits).toMatchObject({
    [secondSourceId]: { trim_start_sec: 0.2 },
  })

  // Deselect then reselect — trim state remains on the inline editor.
  await page.keyboard.press("Escape")
  await timelineNode.click()
  await expect(
    page.getByRole("slider", { name: "调整片段入点" }),
  ).toHaveAttribute("aria-valuenow", "0.2")
})

test("Agent conversation stays on the populated manual canvas", async ({ page, request }) => {
  const content = "Agent 对话必须保留当前画布"
  const editedContent = "Agent 必须读取刚刚修改的当前画布"
  const resetResponse = await request.post("http://127.0.0.1:18100/__e2e/reset")
  expect(resetResponse.ok()).toBe(true)

  await page.goto("/projects/new")
  await page.getByRole("button", { name: "添加文本节点" }).click()
  const node = page.locator("[data-free-node]").first()
  await node.dblclick()
  await page.getByRole("textbox", { name: "编辑文本节点内容" }).fill(content)
  await page.getByRole("button", { name: "发送生成请求" }).click()
  await expect(page).toHaveURL(/\/projects\/00000000-0000-4000-8000-000000000001$/)

  await node.dblclick()
  await page.getByRole("textbox", { name: "编辑文本节点内容" }).fill(editedContent)
  await page.keyboard.press("Escape")
  await expect(page.locator("[data-free-inspector]")).toHaveCount(0)

  const projectUrl = page.url()
  await page.getByRole("button", { name: "收起 Agent" }).click()
  await page.getByRole("button", { name: "展开创作 Agent" }).click()
  await page
    .getByPlaceholder(/描述你想完成的任务/)
    .fill("请继续处理当前画布，不要创建新项目")
  await page.getByRole("button", { name: "发送给 Agent" }).click()

  await expect(page.getByText("我会继续使用当前画布。", { exact: true })).toBeVisible()
  await expect(page).toHaveURL(projectUrl)
  await expect(page.locator("[data-free-node]")).toHaveCount(1)
  await expect(node).toContainText(editedContent)

  const stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  expect(stateResponse.ok()).toBe(true)
  const state = await stateResponse.json()
  expect(state.createPayloads).toHaveLength(1)
  expect(state.agentMessages).toHaveLength(1)
  expect(state.agentMessages[0]).toMatchObject({
    message: "请继续处理当前画布，不要创建新项目",
    llm_provider: "newapi",
    llm_model: "gpt-4.1-mini",
    execution_mode: "analyze",
  })
  expect(state.agentMessages[0].client_request_id).toMatch(
    /^[0-9a-f]{8}-[0-9a-f-]{27}$/,
  )
  expect(state.agentGraphSnapshots[0].nodes[0]).toMatchObject({
    kind: "text",
    content: editedContent,
  })
})

test("Agent sessions persist, switch, continue, and default to the latest", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")
  const chatMessage = (text: string) =>
    page.getByRole("paragraph").filter({ hasText: text })

  const input = page.getByPlaceholder(/描述你想完成的任务/)
  await expect(page.getByRole("button", { name: "查看配置摘要" })).toHaveCount(0)
  await input.fill("第一会话：分析当前项目")
  await page.getByRole("button", { name: "发送给 Agent" }).click()
  await expect(page.getByText("我会继续使用", { exact: true })).toBeVisible()
  await expect(page.getByText("我会继续使用当前画布。", { exact: true })).toBeVisible()

  let stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  let state = await stateResponse.json()
  const firstSessionId = state.agentSessions[0].id

  await page.getByRole("button", { name: "新建 Agent 会话" }).click()
  await expect(chatMessage("第一会话：分析当前项目")).toHaveCount(0)
  await input.fill("第二会话：给出另一套方案")
  await page.getByRole("button", { name: "发送给 Agent" }).click()
  await expect(chatMessage("第二会话：给出另一套方案")).toBeVisible()
  await expect(page.getByText("我会继续使用当前画布。", { exact: true })).toBeVisible()

  stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  state = await stateResponse.json()
  expect(state.agentSessions).toHaveLength(2)

  await page.getByRole("button", { name: "选择 Agent 会话" }).click()
  await expect(page.getByText("当前项目的会话", { exact: true })).toBeVisible()
  await expect(page.getByRole("button", { name: /第一会话：分析当前项目/ })).toBeVisible()
  await expect(page.getByRole("button", { name: /第二会话：给出另一套方案/ })).toBeVisible()
  await page.getByRole("button", { name: /第一会话：分析当前项目/ }).click()

  await expect(chatMessage("第一会话：分析当前项目")).toBeVisible()
  await expect(chatMessage("第二会话：给出另一套方案")).toHaveCount(0)
  await input.fill("继续第一会话")
  await page.getByRole("button", { name: "发送给 Agent" }).click()
  await expect(chatMessage("继续第一会话")).toBeVisible()
  await expect(page.getByText("我会继续使用当前画布。", { exact: true })).toBeVisible()

  stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  state = await stateResponse.json()
  expect(state.agentMessages.at(-1)).toMatchObject({
    message: "继续第一会话",
    session_id: firstSessionId,
  })

  await page.reload()
  await expect(chatMessage("第一会话：分析当前项目")).toBeVisible()
  await expect(chatMessage("继续第一会话")).toBeVisible()
  await expect(chatMessage("第二会话：给出另一套方案")).toHaveCount(0)
})

test("Agent conversation materializes a populated draft without blanking it", async ({
  page,
  request,
}) => {
  const content = "尚未运行的草稿节点也必须保留"
  const resetResponse = await request.post("http://127.0.0.1:18100/__e2e/reset")
  expect(resetResponse.ok()).toBe(true)

  await page.goto("/projects/new")
  await page.getByRole("button", { name: "添加文本节点" }).click()
  const node = page.locator("[data-free-node]").first()
  await node.dblclick()
  await page.getByRole("textbox", { name: "编辑文本节点内容" }).fill(content)
  await page.keyboard.press("Escape")
  await expect(page.locator("[data-free-inspector]")).toHaveCount(0)

  await page.getByRole("button", { name: "收起 Agent" }).click()
  await page.getByRole("button", { name: "展开创作 Agent" }).click()
  await page
    .getByPlaceholder(/描述你想完成的任务/)
    .fill("基于当前草稿继续，不要清空节点")
  await page.getByRole("button", { name: "发送给 Agent" }).click()

  await expect(page).toHaveURL(/\/projects\/00000000-0000-4000-8000-000000000001$/)
  await expect(page.getByText("我会继续使用当前画布。", { exact: true })).toBeVisible()
  await expect(page.locator("[data-free-node]")).toHaveCount(1)
  await expect(node).toContainText(content)

  const stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  expect(stateResponse.ok()).toBe(true)
  const state = await stateResponse.json()
  expect(state.createPayloads).toHaveLength(1)
  expect(state.createPayloads[0]).toMatchObject({ work_mode: "free" })
  expect(state.graph.nodes[0]).toMatchObject({ kind: "text", content })
  expect(state.agentMessages).toHaveLength(1)
  expect(state.agentMessages[0]).toMatchObject({
    message: "基于当前草稿继续，不要清空节点",
    llm_provider: "newapi",
    llm_model: "gpt-4.1-mini",
    execution_mode: "analyze",
  })
  expect(state.agentMessages[0].client_request_id).toMatch(
    /^[0-9a-f]{8}-[0-9a-f-]{27}$/,
  )
})

test("Agent uses a configured LLM model selected in the composer", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")

  const modelSelect = page.getByLabel("选择 Agent 模型")
  await expect(modelSelect).toContainText("gpt-4.1-mini")
  await modelSelect.click()
  await page.getByRole("option", { name: "deepseek-reasoner" }).click()
  await page.getByPlaceholder(/描述你想完成的任务/).fill("使用所选模型分析当前项目")
  await page.getByRole("button", { name: "发送给 Agent" }).click()
  await expect(page.getByText("我会继续使用当前画布。", { exact: true })).toBeVisible()

  const stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  const state = await stateResponse.json()
  expect(state.createPayloads[0]).toMatchObject({
    llm_provider: "deepseek",
    llm_model: "deepseek-reasoner",
  })
  expect(state.agentMessages[0]).toMatchObject({
    message: "使用所选模型分析当前项目",
    llm_provider: "deepseek",
    llm_model: "deepseek-reasoner",
  })

  await page.reload()
  await expect(modelSelect).toContainText("deepseek-reasoner")
})

test("Agent accepts document attachments and sends them as project context", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")

  await expect(page.getByRole("button", { name: "添加附件" })).toBeVisible()
  await page.locator('input[type="file"][accept*=".md"]').setInputFiles({
    name: "brief.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("# 产品说明\n突出全天续航与轻量设计"),
  })
  await expect(page.getByText("brief.md", { exact: true })).toBeVisible()

  await page.getByPlaceholder(/描述你想完成的任务/).fill("根据附件整理产品卖点")
  await page.getByRole("button", { name: "发送给 Agent" }).click()
  await expect(page.getByText("我会继续使用当前画布。", { exact: true })).toBeVisible()

  const stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  const state = await stateResponse.json()
  expect(state.createPayloads[0].product.assets.files).toEqual([
    {
      uri: "file:///uploads/e2e-brief.md",
      name: "brief.md",
      mime_type: "text/markdown",
    },
  ])
  expect(state.agentMessages[0].attachments).toEqual([
    {
      uri: "file:///uploads/e2e-brief.md",
      name: "brief.md",
      mime_type: "text/markdown",
    },
  ])
})

test("a stalled Agent turn can be stopped and the composer recovers", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")

  await page.getByPlaceholder(/描述你想完成的任务/).fill("保持 Agent 等待")
  await page.getByRole("button", { name: "发送给 Agent" }).click()

  await expect(page.getByRole("button", { name: "停止 Agent" })).toBeVisible()
  await expect(page.getByText("提交任务…", { exact: true })).toHaveCount(0)
  await expect(
    page.getByText("已读取当前对话、项目素材和可用领域能力。", { exact: true }),
  ).toHaveCount(0)
  await page.getByRole("button", { name: "停止 Agent" }).click()

  await expect(page.getByText("已停止本轮 Agent", { exact: true })).toHaveCount(0)
  await expect(page.getByPlaceholder(/描述你想完成的任务/)).toBeEnabled()
  await page.getByPlaceholder(/描述你想完成的任务/).fill("继续对话")
  await expect(page.getByRole("button", { name: "发送给 Agent" })).toBeEnabled()
})

test("professional editing and media-processing nodes are available on an empty canvas", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")

  await page.getByRole("button", { name: "添加时间线成片节点" }).click()
  await expect(
    page.locator("[data-free-node]").filter({ hasText: "时间线成片" }),
  ).toBeVisible()
  await expect(
    page.getByRole("group", { name: "时间线成片节点，可直接裁剪" }),
  ).toBeVisible()
  await expect(
    page.getByText("连接一个或多个视频节点后，可直接在这里裁剪。"),
  ).toBeVisible()

  await page.keyboard.press("Escape")
  await expect(page.locator("[data-free-inspector]")).toHaveCount(0)
  await page.getByRole("button", { name: "打开素材处理节点菜单" }).click()
  await page.getByRole("button", { name: /超分/ }).click()
  await page.locator("[data-free-node]").filter({ hasText: "超分" }).click()
  await expect(page.getByRole("button", { name: "素材处理渠道" })).toHaveText(
    "本地处理",
  )
  await expect(page.getByRole("button", { name: "超分倍率" })).toBeVisible()

  const toolbar = page.getByRole("toolbar", { name: "超分快捷工具" })
  await expect(toolbar).toBeVisible()
  await toolbar.getByRole("button", { name: "扩图" }).click()
  await expect(page.locator("[data-free-node]").filter({ hasText: "扩图" })).toBeVisible()
  await expect(page.getByRole("button", { name: "扩图像素" })).toBeVisible()
  await expect(page.locator("[data-free-edge]")).toHaveCount(1)
})

test("dropping image and video files creates ready nodes at the canvas", async ({
  page,
  request,
}) => {
  await request.post("http://127.0.0.1:18100/__e2e/reset")
  await page.goto("/projects/new")

  const dataTransfer = await page.evaluateHandle(() => {
    const transfer = new DataTransfer()
    transfer.items.add(
      new File([new Uint8Array([137, 80, 78, 71])], "拖入图片.png", {
        type: "image/png",
      }),
    )
    transfer.items.add(
      new File([new Uint8Array([0, 0, 0, 24, 102, 116, 121, 112])], "拖入视频.mp4", {
        type: "video/mp4",
      }),
    )
    return transfer
  })
  const canvas = page.locator("[data-canvas-viewport]")
  await canvas.dispatchEvent("dragenter", { dataTransfer })
  await expect(page.getByText("松开即可创建素材节点")).toBeVisible()
  await canvas.dispatchEvent("drop", {
    dataTransfer,
    clientX: 640,
    clientY: 420,
  })

  await expect(page.locator("[data-free-node]").filter({ hasText: "拖入图片" })).toBeVisible()
  await expect(page.locator("[data-free-node]").filter({ hasText: "拖入视频" })).toBeVisible()
  await expect(page.getByRole("status")).toContainText("已在画布创建 2 个素材节点")
  await expect(
    page.getByRole("toolbar", { name: "拖入视频快捷工具" }),
  ).toBeVisible()
  await expect(page.locator("[data-free-inspector]")).toHaveCount(0)

  const videoNode = page
    .locator("[data-free-node]")
    .filter({ hasText: "拖入视频" })
  await videoNode.locator("video").evaluate((video) => {
    Object.defineProperty(video, "duration", {
      configurable: true,
      value: 7.25,
    })
    video.dispatchEvent(new Event("loadedmetadata"))
  })
  await expect(videoNode.getByText("7.3s", { exact: true })).toBeVisible()

  await page.getByRole("button", { name: "提取关键帧" }).click()
  await expect(
    page.getByRole("status").filter({ hasText: "已提取 3 张关键帧" }),
  ).toBeVisible()
  await expect(
    page.locator("[data-free-node]").filter({ hasText: /关键帧 0[1-3]/ }),
  ).toHaveCount(3)

  const stateResponse = await request.get("http://127.0.0.1:18100/__e2e/state")
  const state = await stateResponse.json()
  expect(state.keyframePayloads).toEqual([
    {
      uri: "file:///uploads/e2e-drop.mp4",
      project_id: null,
      max_frames: 6,
    },
  ])
})
