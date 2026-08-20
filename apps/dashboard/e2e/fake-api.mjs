import http from "node:http"

const port = Number(process.env.BOOMBUBLE_E2E_API_PORT || 18100)
const jobId = "00000000-0000-4000-8000-000000000001"
const projectId = "00000000-0000-4000-8000-000000000002"
const now = () => new Date().toISOString()

const state = {
  graph: { nodes: [], edges: [] },
  revision: 0,
  reason: "legacy",
  versions: [],
  tasks: [],
  createPayloads: [],
  enqueuePayloads: [],
  enqueueGraphSnapshots: [],
  keyframePayloads: [],
  agentMessages: [],
  textNodeLlmChats: [],
  agentGraphSnapshots: [],
  agentSessions: [],
  agentSessionCounter: 0,
  agentLlmSelection: null,
  agentRun: { active: false, status: null, conversation_id: null },
  agentRunFailuresRemaining: 0,
  agentRunRequestCount: 0,
  skills: [],
  skillCounter: 0,
  assets: [],
  generation: 0,
}

function resetState() {
  state.generation += 1
  state.graph = { nodes: [], edges: [] }
  state.revision = 0
  state.reason = "legacy"
  state.versions = []
  state.tasks = []
  state.createPayloads = []
  state.enqueuePayloads = []
  state.enqueueGraphSnapshots = []
  state.keyframePayloads = []
  state.agentMessages = []
  state.textNodeLlmChats = []
  state.agentGraphSnapshots = []
  state.agentSessions = []
  state.agentSessionCounter = 0
  state.agentLlmSelection = null
  state.agentRun = { active: false, status: null, conversation_id: null }
  state.agentRunFailuresRemaining = 0
  state.agentRunRequestCount = 0
  state.skills = []
  state.skillCounter = 0
  state.assets = []
  ensureDefaultCoverAsset()
}

function defaultManifest(name = "未命名 Skill") {
  return {
    schema_version: 1,
    name,
    description: "",
    triggers: [],
    example_requests: [],
    instructions: "描述你的创作方法、镜头语言与禁用规则。",
    allowed_capabilities: [
      "canvas.graph.inspect",
      "canvas.node.create",
      "canvas.node.update",
      "canvas.edge.connect",
      "canvas.node.execute",
      "canvas.media.inspect",
    ],
    allowed_node_kinds: ["gen_image", "gen_video", "text", "tts"],
    defaults: {},
    style: {
      mode: "none",
      style_bible: "",
      prompt_rules: [],
      negative_rules: [],
    },
    shot_rules: [],
    reference_asset_ids: [],
    cost_policy: { max_media_tasks: 1, confirmation_cny: 0 },
  }
}

function skillSummary(skill) {
  return {
    id: skill.id,
    name: skill.draft_manifest.name || skill.name,
    description: skill.draft_manifest.description || "",
    status: skill.status,
    visibility: "private",
    current_version: skill.current_version,
    draft_revision: skill.draft_revision,
    cover_asset_id: skill.cover_asset_id || null,
    reference_asset_count: (skill.draft_manifest.reference_asset_ids || []).length,
    created_at: skill.created_at,
    updated_at: skill.updated_at,
  }
}

function skillDetail(skill) {
  return {
    ...skillSummary(skill),
    draft_manifest: structuredClone(skill.draft_manifest),
    versions: skill.versions.map((version) => ({
      version: version.version,
      content_hash: version.content_hash,
      manifest: structuredClone(version.manifest),
      created_at: version.created_at,
    })),
  }
}

function createSkill(manifest, coverAssetId = null) {
  state.skillCounter += 1
  const suffix = String(state.skillCounter).padStart(12, "0")
  const timestamp = now()
  const draft = structuredClone(manifest || defaultManifest())
  const skill = {
    id: `20000000-0000-4000-8000-${suffix}`,
    name: draft.name || "未命名 Skill",
    status: "draft",
    current_version: 0,
    draft_revision: 1,
    cover_asset_id: coverAssetId || null,
    draft_manifest: draft,
    versions: [],
    deleted: false,
    created_at: timestamp,
    updated_at: timestamp,
  }
  state.skills.unshift(skill)
  return skill
}

function ensureDefaultCoverAsset() {
  if (state.assets.some((item) => item.id === "30000000-0000-4000-8000-000000000001")) {
    return state.assets.find((item) => item.id === "30000000-0000-4000-8000-000000000001")
  }
  const asset = {
    id: "30000000-0000-4000-8000-000000000001",
    uri: "file:///uploads/e2e-skill-cover.png",
    url: "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
    name: "e2e-skill-cover.png",
    kind: "image",
    size_bytes: 68,
    created_at: now(),
    source: "upload",
  }
  state.assets.unshift(asset)
  return asset
}

function findSkill(skillId) {
  return state.skills.find((item) => item.id === skillId && !item.deleted)
}

function contentHash(manifest) {
  const raw = JSON.stringify(manifest)
  let hash = 0
  for (let index = 0; index < raw.length; index += 1) {
    hash = (hash * 31 + raw.charCodeAt(index)) >>> 0
  }
  return `e2e${hash.toString(16).padStart(8, "0")}`
}

function validateSkill(skill) {
  const issues = []
  const manifest = skill.draft_manifest
  if (!skill.cover_asset_id) {
    issues.push({
      level: "error",
      code: "cover_required",
      path: "cover_asset_id",
      message: "必须设置一张封面图后才能校验通过并发布",
    })
  }
  if (!manifest.name || !String(manifest.name).trim()) {
    issues.push({
      level: "error",
      code: "name_required",
      path: "name",
      message: "名称不能为空",
    })
  }
  if (!manifest.instructions || !String(manifest.instructions).trim()) {
    issues.push({
      level: "error",
      code: "instructions_required",
      path: "instructions",
      message: "创作方法不能为空",
    })
  }
  if (!(manifest.allowed_node_kinds || []).length) {
    issues.push({
      level: "warning",
      code: "no_node_kinds",
      path: "allowed_node_kinds",
      message: "未允许任何节点类型",
    })
  }
  const summary = [
    `Skill: ${manifest.name || "(unnamed)"}`,
    manifest.description || "",
    manifest.instructions || "",
  ]
    .filter(Boolean)
    .join("\n")
    .slice(0, 3000)
  return {
    valid: !issues.some((issue) => issue.level === "error"),
    issues,
    context_summary: summary,
    context_character_count: summary.length,
    estimated_context_tokens: Math.ceil(summary.length / 4),
    allowed_capabilities: manifest.allowed_capabilities || [],
    allowed_node_kinds: manifest.allowed_node_kinds || [],
    reference_asset_count: (manifest.reference_asset_ids || []).length,
    will_execute: false,
    media_tasks_created: 0,
  }
}

function bindingSummary(session) {
  if (!session?.skill_binding) return null
  const skill = findSkill(session.skill_binding.skill_id)
  if (!skill) {
    return {
      ...session.skill_binding,
      availability: "deleted",
      name: session.skill_binding.name || null,
    }
  }
  const availability =
    skill.status === "active"
      ? "active"
      : skill.status === "disabled"
        ? "disabled"
        : "invalid_configuration"
  return {
    skill_id: skill.id,
    version: session.skill_binding.version,
    name: skill.draft_manifest.name || skill.name,
    content_hash: session.skill_binding.content_hash,
    availability,
    bound_at: session.skill_binding.bound_at,
    updated_at: session.skill_binding.updated_at,
  }
}

function agentSessionSummary(session) {
  const firstUser = session.messages.find((message) => message.role === "user")
  const lastMessage = session.messages.at(-1)
  return {
    id: session.id,
    title: firstUser?.content || "新会话",
    preview: lastMessage?.content || "",
    message_count: session.messages.length,
    created_at: session.created_at,
    updated_at: session.updated_at,
  }
}

function createSession() {
  state.agentSessionCounter += 1
  const suffix = String(state.agentSessionCounter).padStart(12, "0")
  const timestamp = now()
  const session = {
    id: `10000000-0000-4000-8000-${suffix}`,
    created_at: timestamp,
    updated_at: timestamp,
    messages: [],
    skill_binding: null,
  }
  state.agentSessions.unshift(session)
  return session
}

function touchSession(session) {
  session.updated_at = now()
  state.agentSessions = [session, ...state.agentSessions.filter((item) => item.id !== session.id)]
}

function appendSessionMessage(session, role, content, status = "completed") {
  const timestamp = now()
  const message = {
    id: `message-${session.id}-${session.messages.length + 1}`,
    role,
    content,
    sequence: session.messages.length,
    status,
    created_at: timestamp,
    completed_at: timestamp,
  }
  session.messages.push(message)
  touchSession(session)
  return message
}

function json(response, status, value) {
  const body = JSON.stringify(value)
  response.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(body),
  })
  response.end(body)
}

async function readJson(request) {
  const chunks = []
  for await (const chunk of request) chunks.push(chunk)
  const body = Buffer.concat(chunks).toString("utf8")
  return body ? JSON.parse(body) : {}
}

async function readBuffer(request) {
  const chunks = []
  for await (const chunk of request) chunks.push(chunk)
  return Buffer.concat(chunks)
}

function jobOut() {
  const timestamp = now()
  return {
    project_id: projectId,
    job_id: jobId,
    project_name: "未命名项目",
    status: "READY",
    product_id: "manual-canvas",
    platform: "douyin",
    style: "free",
    duration_sec: 20,
    variant_count: 1,
    current_version: 1,
    error_message: null,
    tasks: [],
    created_at: timestamp,
    updated_at: timestamp,
    metadata: {
      work_mode: "free",
      free_graph_revision: state.revision,
      ...(state.agentLlmSelection
        ? {
            llm_provider: state.agentLlmSelection.provider,
            llm_model: state.agentLlmSelection.model,
          }
        : {}),
    },
  }
}

function taskOut(task) {
  return {
    ...task,
    cancellable: task.status === "pending" || task.status === "running",
    retryable: task.status === "failed" || task.status === "cancelled",
  }
}

function completeTaskIfReady() {
  const task = state.tasks[0]
  if (!task || task.status === "success" || Date.now() < task.completeAfter) return
  const completedAt = now()
  task.status = "success"
  task.progress = 100
  task.stage = "completed"
  task.finished_at = completedAt
  task.output = { message: "文本已就绪" }
  const record = {
    id: task.id,
    createdAt: completedAt,
    status: "success",
    inputFingerprint: "e2e-text-fingerprint",
    provider: "local-text",
    model: "text-pass-through",
    configVersion: 0,
    message: "文本已就绪",
    content: String(state.graph.nodes[0]?.content || ""),
    taskId: task.id,
    durationMs: 180,
    costCny: 0,
    snapshot: { request: { kind: "text", content: state.graph.nodes[0]?.content } },
  }
  state.graph = {
    ...state.graph,
    nodes: state.graph.nodes.map((node) =>
      node.id === task.node_id
        ? {
            ...node,
            status: "success",
            message: "文本已就绪",
            inputFingerprint: record.inputFingerprint,
            runHistory: [record],
          }
        : node,
    ),
  }
  state.revision += 1
  state.reason = "generation_result"
  state.versions.unshift({
    version: state.revision,
    created_at: completedAt,
    node_count: state.graph.nodes.length,
    edge_count: state.graph.edges.length,
    is_head: true,
    reason: "generation_result",
  })
  for (const version of state.versions.slice(1)) version.is_head = false
}

const server = http.createServer(async (request, response) => {
  try {
    const url = new URL(request.url || "/", `http://${request.headers.host}`)
    const path = url.pathname

    if (request.method === "GET" && path === "/healthz") {
      return json(response, 200, { status: "ok", version: "e2e" })
    }
    if (request.method === "GET" && path === "/__e2e/state") {
      completeTaskIfReady()
      return json(response, 200, state)
    }
    if (request.method === "POST" && path === "/__e2e/reset") {
      resetState()
      return json(response, 200, { ok: true })
    }
    if (request.method === "POST" && path === "/__e2e/agent-run") {
      const body = await readJson(request)
      state.agentRunFailuresRemaining = Math.max(
        0,
        Number(body.failures_remaining || 0),
      )
      const { failures_remaining: _failuresRemaining, ...run } = body
      state.agentRun = {
        ...state.agentRun,
        ...run,
      }
      return json(response, 200, state.agentRun)
    }
    if (request.method === "GET" && path === "/api/v1/auth/me") {
      return json(response, 200, {
        authenticated: true,
        user: { id: "e2e-user", username: "e2e", role: "admin" },
      })
    }
    if (request.method === "GET" && path === "/api/v1/templates") {
      return json(response, 200, {
        version: "e2e",
        aspect_ratio: "9:16",
        default_template_id: "",
        hooks: [],
        templates: [],
      })
    }
    if (request.method === "GET" && path === "/api/v1/media-models") {
      return json(response, 200, {
        llm: {
          channels: [
            {
              id: "newapi",
              label: "NewAPI",
              protocol: "openai_compatible",
              capabilities: ["text", "vision"],
              configured: true,
              available: true,
              model: "gpt-4.1-mini",
              models: ["gpt-4.1-mini", "gpt-4.1"],
              is_default: true,
            },
            {
              id: "deepseek",
              label: "DeepSeek",
              protocol: "openai_compatible",
              capabilities: ["text"],
              configured: true,
              available: true,
              model: "deepseek-chat",
              models: ["deepseek-chat", "deepseek-reasoner"],
              is_default: false,
            },
          ],
          default_provider: "newapi",
          default_model: "gpt-4.1-mini",
        },
        image_models: [],
        video_models: [],
        image_channels: [],
        video_channels: [],
        defaults: { image_model: "", video_model: "" },
      })
    }
    if (request.method === "GET" && path === "/api/v1/video-jobs") {
      return json(response, 200, { projects: [], total: 0 })
    }
    if (request.method === "GET" && path === "/api/v1/assets") {
      ensureDefaultCoverAsset()
      return json(response, 200, {
        assets: state.assets,
        total: state.assets.length,
        image_count: state.assets.filter((item) => item.kind === "image").length,
        video_count: state.assets.filter((item) => item.kind === "video").length,
      })
    }
    if (request.method === "POST" && path === "/api/v1/uploads/images") {
      const body = await readBuffer(request)
      const timestamp = now()
      const id = `30000000-0000-4000-8000-${String(state.assets.length + 1).padStart(12, "0")}`
      const uri = `file:///uploads/e2e-cover-${state.assets.length + 1}.png`
      const asset = {
        id,
        uri,
        url: "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M/wHwAF/gL+Wn0YAAAAAElFTkSuQmCC",
        name: /filename="([^"]+)"/i.exec(body.toString("latin1"))?.[1] || "cover.png",
        kind: "image",
        size_bytes: body.length,
        created_at: timestamp,
        source: "upload",
      }
      state.assets.unshift(asset)
      return json(response, 200, {
        uris: [uri],
        urls: [asset.url],
        count: 1,
        storage: "local",
      })
    }
    // ---- Creative Skills (P2-E) ----
    if (request.method === "GET" && path === "/api/v1/skills") {
      const q = (url.searchParams.get("q") || "").trim().toLowerCase()
      const status = url.searchParams.get("status")
      let skills = state.skills.filter((item) => !item.deleted)
      if (status) skills = skills.filter((item) => item.status === status)
      if (q) {
        skills = skills.filter((item) => {
          const name = String(item.draft_manifest.name || "").toLowerCase()
          const description = String(item.draft_manifest.description || "").toLowerCase()
          return name.includes(q) || description.includes(q)
        })
      }
      return json(response, 200, {
        skills: skills.map(skillSummary),
        total: skills.length,
      })
    }
    if (request.method === "POST" && path === "/api/v1/skills") {
      const body = await readJson(request)
      const skill = createSkill(body.manifest, body.cover_asset_id ?? null)
      return json(response, 201, skillDetail(skill))
    }
    // cover helper for e2e already handled via uploads/images + assets
    const skillMatch = path.match(/^\/api\/v1\/skills\/([^/]+)(?:\/(validate|publish|duplicate|disable))?$/)
    if (skillMatch) {
      const skillId = skillMatch[1]
      const action = skillMatch[2] || null
      const skill = findSkill(skillId)
      if (!skill) return json(response, 404, { detail: "Skill not found" })

      if (request.method === "GET" && !action) {
        return json(response, 200, skillDetail(skill))
      }
      if (request.method === "PATCH" && !action) {
        const body = await readJson(request)
        if (
          body.expected_draft_revision != null &&
          body.expected_draft_revision !== skill.draft_revision
        ) {
          return json(response, 409, { detail: "draft_revision conflict" })
        }
        if (body.manifest) {
          skill.draft_manifest = structuredClone(body.manifest)
          skill.name = skill.draft_manifest.name || skill.name
        }
        if (Object.prototype.hasOwnProperty.call(body, "cover_asset_id")) {
          skill.cover_asset_id = body.cover_asset_id
        }
        skill.draft_revision += 1
        skill.updated_at = now()
        return json(response, 200, skillDetail(skill))
      }
      if (request.method === "DELETE" && !action) {
        skill.deleted = true
        skill.updated_at = now()
        response.writeHead(204)
        response.end()
        return
      }
      if (request.method === "POST" && action === "validate") {
        return json(response, 200, validateSkill(skill))
      }
      if (request.method === "POST" && action === "publish") {
        const body = await readJson(request)
        if (
          body.expected_draft_revision != null &&
          body.expected_draft_revision !== skill.draft_revision
        ) {
          return json(response, 409, { detail: "draft_revision conflict" })
        }
        const validation = validateSkill(skill)
        if (!validation.valid) {
          return json(response, 400, { detail: "Skill validation failed", issues: validation.issues })
        }
        const version = skill.current_version + 1
        const timestamp = now()
        const versionOut = {
          version,
          content_hash: contentHash(skill.draft_manifest),
          manifest: structuredClone(skill.draft_manifest),
          created_at: timestamp,
        }
        skill.versions.unshift(versionOut)
        skill.current_version = version
        skill.status = "active"
        skill.updated_at = timestamp
        return json(response, 200, versionOut)
      }
      if (request.method === "POST" && action === "duplicate") {
        const body = await readJson(request)
        const copyManifest = structuredClone(skill.draft_manifest)
        if (body.name) copyManifest.name = body.name
        else copyManifest.name = `${skill.draft_manifest.name || skill.name} 副本`
        const copy = createSkill(copyManifest, skill.cover_asset_id)
        return json(response, 201, skillDetail(copy))
      }
      if (request.method === "POST" && action === "disable") {
        skill.status = "disabled"
        skill.updated_at = now()
        return json(response, 200, skillSummary(skill))
      }
    }
    if (request.method === "POST" && path === "/api/v1/uploads/attachments") {
      const body = await readBuffer(request)
      const text = body.toString("latin1")
      const items = []
      if (/brief\.md|text\/markdown/i.test(text)) {
        items.push({
          uri: "file:///uploads/e2e-brief.md",
          url: "/api/v1/media?uri=file%3A%2F%2F%2Fuploads%2Fe2e-brief.md",
          kind: "document",
          mime_type: "text/markdown",
          name: "brief.md",
        })
      }
      if (/ref\.png|image\/png/i.test(text)) {
        items.push({
          uri: "file:///uploads/e2e-text-ref.png",
          url: "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M/wHwAF/gL+Wn0YAAAAAElFTkSuQmCC",
          kind: "image",
          mime_type: "image/png",
          name: "ref.png",
        })
      }
      return json(response, 200, {
        items,
        count: items.length,
        storage: "local",
      })
    }
    if (request.method === "POST" && path === "/api/v1/uploads/media") {
      const body = await readBuffer(request)
      const text = body.toString("latin1")
      const items = []
      if (/image\/png|\.png/i.test(text)) {
        items.push({
          uri: "file:///uploads/e2e-drop.png",
          url: "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M/wHwAF/gL+Wn0YAAAAAElFTkSuQmCC",
          kind: "image",
          mime_type: "image/png",
          name: "拖入图片.png",
        })
      }
      if (/video\/mp4|\.mp4/i.test(text)) {
        items.push({
          uri: "file:///uploads/e2e-drop.mp4",
          url: "data:video/mp4;base64,AAAAIGZ0eXBpc29t",
          kind: "video",
          mime_type: "video/mp4",
          name: "拖入视频.mp4",
        })
      }
      return json(response, 200, {
        items,
        uris: items.map((item) => item.uri),
        urls: items.map((item) => item.url),
        count: items.length,
        storage: "local",
      })
    }
    if (request.method === "POST" && path === "/api/v1/uploads/video-keyframes") {
      state.keyframePayloads.push(await readJson(request))
      const pixel =
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M/wHwAF/gL+Wn0YAAAAAElFTkSuQmCC"
      const items = [0.1, 2.5, 4.9].map((timestamp, index) => ({
        id: `00000000-0000-4000-8000-00000000001${index}`,
        uri: `file:///keyframes/e2e-${index + 1}.jpg`,
        url: pixel,
        kind: "image",
        mime_type: "image/jpeg",
        name: `关键帧 0${index + 1} · ${timestamp}s.jpg`,
        timestamp_sec: timestamp,
      }))
      return json(response, 200, {
        items,
        count: items.length,
        source_uri: "file:///uploads/e2e-drop.mp4",
      })
    }
    if (request.method === "POST" && path === "/api/v1/video-jobs") {
      const body = await readJson(request)
      state.createPayloads.push(body)
      if (body.llm_provider && body.llm_model) {
        state.agentLlmSelection = {
          provider: body.llm_provider,
          model: body.llm_model,
        }
      }
      return json(response, 201, { project_id: projectId, job_id: jobId, status: "READY" })
    }
    if (request.method === "GET" && path === `/api/v1/video-jobs/${jobId}`) {
      return json(response, 200, jobOut())
    }
    if (request.method === "GET" && path === `/api/v1/video-jobs/${jobId}/artifacts`) {
      return json(response, 200, { job_id: jobId, artifacts: [] })
    }
    if (request.method === "GET" && path === `/api/v1/video-jobs/${jobId}/agent-run`) {
      state.agentRunRequestCount += 1
      if (state.agentRunFailuresRemaining > 0) {
        state.agentRunFailuresRemaining -= 1
        return json(response, 503, { detail: "transient agent-run status failure" })
      }
      return json(response, 200, state.agentRun)
    }
    if (request.method === "GET" && path === `/api/v1/video-jobs/${jobId}/agent-sessions`) {
      return json(response, 200, {
        sessions: state.agentSessions.map(agentSessionSummary),
        latest_session_id: state.agentSessions[0]?.id || null,
      })
    }
    if (request.method === "POST" && path === `/api/v1/video-jobs/${jobId}/agent-sessions`) {
      const session = createSession()
      return json(response, 201, {
        session: agentSessionSummary(session),
        active_skill: bindingSummary(session),
        messages: [],
        runs: [],
      })
    }
    const agentSessionSkillMatch = path.match(
      new RegExp(`^/api/v1/video-jobs/${jobId}/agent-sessions/([^/]+)/skill$`),
    )
    if (agentSessionSkillMatch) {
      const session = state.agentSessions.find((item) => item.id === agentSessionSkillMatch[1])
      if (!session) return json(response, 404, { detail: "Agent session not found" })
      if (request.method === "PUT") {
        const body = await readJson(request)
        const skill = findSkill(body.skill_id)
        if (!skill) return json(response, 404, { detail: "Skill not found" })
        if (skill.status !== "active" || skill.current_version < 1) {
          return json(response, 400, { detail: "Skill is not published" })
        }
        const published = skill.versions.find((item) => item.version === skill.current_version)
        const timestamp = now()
        session.skill_binding = {
          skill_id: skill.id,
          version: skill.current_version,
          name: skill.draft_manifest.name || skill.name,
          content_hash: published?.content_hash || contentHash(skill.draft_manifest),
          availability: "active",
          bound_at: timestamp,
          updated_at: timestamp,
        }
        touchSession(session)
        return json(response, 200, { binding: bindingSummary(session) })
      }
      if (request.method === "DELETE") {
        session.skill_binding = null
        touchSession(session)
        return json(response, 200, { binding: null })
      }
    }
    const agentSessionMatch = path.match(
      new RegExp(`^/api/v1/video-jobs/${jobId}/agent-sessions/([^/]+)$`),
    )
    if (request.method === "GET" && agentSessionMatch) {
      const session = state.agentSessions.find((item) => item.id === agentSessionMatch[1])
      if (!session) return json(response, 404, { detail: "Agent session not found" })
      return json(response, 200, {
        session: agentSessionSummary(session),
        active_skill: bindingSummary(session),
        messages: session.messages,
        runs: [],
      })
    }
    const textNodeLlmMatch = path.match(
      new RegExp(`^/api/v1/video-jobs/${jobId}/free-nodes/([^/]+)/llm-chat$`),
    )
    if (request.method === "POST" && textNodeLlmMatch) {
      const body = await readJson(request)
      state.textNodeLlmChats.push({ node_id: textNodeLlmMatch[1], ...body })
      return json(response, 200, {
        node_id: textNodeLlmMatch[1],
        text: "这是独立 LLM 生成的剧本。",
        provider: body.llm_provider || "newapi",
        model: body.llm_model || "gpt-4.1-mini",
      })
    }
    if (request.method === "POST" && path === `/api/v1/video-jobs/${jobId}/agent-stream`) {
      const streamGeneration = state.generation
      const body = await readJson(request)
      state.agentMessages.push(body)
      if (body.llm_provider && body.llm_model) {
        state.agentLlmSelection = {
          provider: body.llm_provider,
          model: body.llm_model,
        }
      }
      state.agentGraphSnapshots.push(JSON.parse(JSON.stringify(state.graph)))
      const session =
        state.agentSessions.find((item) => item.id === body.session_id) ||
        state.agentSessions[0] ||
        createSession()
      appendSessionMessage(session, "user", body.message)
      const bound = bindingSummary(session)
      const reply = bound?.name
        ? `已按 Skill「${bound.name}」v${bound.version} 继续使用当前画布。`
        : "我会继续使用当前画布。"
      const frame = (event) => `data: ${JSON.stringify(event)}\n\n`
      response.writeHead(200, {
        "Content-Type": "text/event-stream; charset=utf-8",
        "Cache-Control": "no-cache, no-transform",
      })
      response.write(frame({ type: "session", session_id: session.id }))
      if (bound?.skill_id) {
        response.write(
          frame({
            type: "trace",
            stage: "observe",
            status: "success",
            summary: `已加载 active_skill ${bound.name} v${bound.version}`,
            skill: {
              skill_id: bound.skill_id,
              version: bound.version,
              name: bound.name,
              content_hash: bound.content_hash,
              private: true,
            },
          }),
        )
      }
      response.write(
        frame({
          type: "trace",
          stage: "observe",
          status: "success",
          summary: "已读取当前对话、项目素材和可用领域能力。",
        }),
      )
      if (body.message === "生成一张产品图" && body.execution_mode !== "execute") {
        const blocked = "当前为分析模式，画布未修改。"
        response.write(
          frame({
            type: "tool.result",
            id: "mode-boundary",
            name: "canvas_add_node",
            label: "添加节点",
            status: "failed",
            summary: "本轮未授权修改或运行画布",
            output: {
              ok: false,
              error: "agent_execution_mode_forbidden",
            },
          }),
        )
        response.write(frame({ type: "message.start" }))
        response.write(frame({ type: "message.delta", delta: blocked }))
        response.write(frame({ type: "message.done", message: blocked }))
        appendSessionMessage(session, "assistant", blocked)
        response.end(frame({ type: "done", status: "complete", run_status: "completed" }))
        return
      }
      if (body.message === "保持 Agent 等待") return
      setTimeout(() => {
        // Intentionally coalesce multiple SSE frames into one network write.
        // The dashboard must preserve every delta even when React batches state.
        const first = bound?.name ? "已按 Skill" : "我会继续"
        const second = bound?.name ? `「${bound.name}」` : "使用"
        response.write(
          [
            { type: "message.start" },
            { type: "message.delta", delta: first },
            { type: "message.delta", delta: second },
          ]
            .map(frame)
            .join(""),
        )
      }, 100)
      setTimeout(() => {
        response.write(
          frame({
            type: "message.delta",
            delta: bound?.name ? `v${bound.version} 继续使用当前画布。` : "当前画布。",
          }),
        )
      }, 750)
      setTimeout(() => {
        response.write(frame({ type: "message.done", message: reply }))
        if (streamGeneration === state.generation) {
          appendSessionMessage(session, "assistant", reply)
        }
        response.end(frame({ type: "done", status: "complete" }))
      }, 900)
      return
    }
    if (path === `/api/v1/video-jobs/${jobId}/free-graph` && request.method === "PUT") {
      const body = await readJson(request)
      const nextGraph = body.graph || { nodes: [], edges: [] }
      if (JSON.stringify(nextGraph) !== JSON.stringify(state.graph)) {
        state.graph = nextGraph
        state.revision = Math.max(1, state.revision + 1)
        state.reason = "edit"
        state.versions.unshift({
          version: state.revision,
          created_at: now(),
          node_count: state.graph.nodes.length,
          edge_count: state.graph.edges.length,
          is_head: true,
          reason: "edit",
        })
        for (const version of state.versions.slice(1)) version.is_head = false
      }
      return json(response, 200, { ok: true, revision: Math.max(1, state.revision) })
    }
    if (path === `/api/v1/video-jobs/${jobId}/free-graph` && request.method === "GET") {
      completeTaskIfReady()
      return json(response, 200, {
        job_id: jobId,
        ...state.graph,
        revision: state.revision,
        reason: state.reason,
      })
    }
    if (
      path === `/api/v1/video-jobs/${jobId}/free-graph/versions` &&
      request.method === "GET"
    ) {
      completeTaskIfReady()
      return json(response, 200, { job_id: jobId, versions: state.versions })
    }
    if (path === `/api/v1/video-jobs/${jobId}/canvas-tasks` && request.method === "POST") {
      const body = await readJson(request)
      state.enqueuePayloads.push(body)
      state.enqueueGraphSnapshots.push(JSON.parse(JSON.stringify(state.graph)))
      const task = {
        id: "00000000-0000-4000-8000-000000000003",
        source: "manual",
        node_id: body.node_ids[0],
        kind: "text",
        batch_id: "00000000-0000-4000-8000-000000000004",
        batch_sequence: 0,
        run_scope: body.scope,
        status: "running",
        progress: 25,
        stage: "worker-running",
        created_at: now(),
        started_at: now(),
        finished_at: null,
        cancel_requested_at: null,
        cancellation_mode: null,
        retry_of_task_id: null,
        error: null,
        provider: "local-text",
        model: "text-pass-through",
        config_version: 0,
        input_snapshot: { request: { kind: "text" } },
        attempts: [{ attempt_no: 1, status: "running", worker_id: "e2e-worker" }],
        completeAfter: Date.now() + 250,
      }
      state.tasks = [task]
      return json(response, 202, { batch_id: task.batch_id, tasks: [taskOut(task)] })
    }
    if (path === `/api/v1/video-jobs/${jobId}/canvas-tasks` && request.method === "GET") {
      completeTaskIfReady()
      return json(response, 200, { job_id: jobId, tasks: state.tasks.map(taskOut) })
    }

    return json(response, 404, { detail: `unhandled e2e route: ${request.method} ${path}` })
  } catch (error) {
    return json(response, 500, { detail: error instanceof Error ? error.message : String(error) })
  }
})

server.listen(port, "127.0.0.1", () => {
  process.stdout.write(`BoomBuble E2E API listening on http://127.0.0.1:${port}\n`)
})

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => server.close(() => process.exit(0)))
}
