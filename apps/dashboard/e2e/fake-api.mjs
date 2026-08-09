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
  agentGraphSnapshots: [],
  agentSessions: [],
  agentSessionCounter: 0,
  agentLlmSelection: null,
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
  state.agentGraphSnapshots = []
  state.agentSessions = []
  state.agentSessionCounter = 0
  state.agentLlmSelection = null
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
        messages: [],
      })
    }
    const agentSessionMatch = path.match(
      new RegExp(`^/api/v1/video-jobs/${jobId}/agent-sessions/([^/]+)$`),
    )
    if (request.method === "GET" && agentSessionMatch) {
      const session = state.agentSessions.find((item) => item.id === agentSessionMatch[1])
      if (!session) return json(response, 404, { detail: "Agent session not found" })
      return json(response, 200, {
        session: agentSessionSummary(session),
        messages: session.messages,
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
      const reply = "我会继续使用当前画布。"
      const frame = (event) => `data: ${JSON.stringify(event)}\n\n`
      response.writeHead(200, {
        "Content-Type": "text/event-stream; charset=utf-8",
        "Cache-Control": "no-cache, no-transform",
      })
      response.write(frame({ type: "session", session_id: session.id }))
      response.write(
        frame({
          type: "trace",
          stage: "observe",
          status: "success",
          summary: "已读取当前对话、项目素材和可用领域能力。",
        }),
      )
      if (body.message === "保持 Agent 等待") return
      setTimeout(() => {
        // Intentionally coalesce multiple SSE frames into one network write.
        // The dashboard must preserve every delta even when React batches state.
        response.write(
          [
            { type: "message.start" },
            { type: "message.delta", delta: "我会继续" },
            { type: "message.delta", delta: "使用" },
          ]
            .map(frame)
            .join(""),
        )
      }, 100)
      setTimeout(() => {
        response.write(frame({ type: "message.delta", delta: "当前画布。" }))
      }, 300)
      setTimeout(() => {
        response.write(frame({ type: "message.done", message: reply }))
      }, 500)
      setTimeout(() => {
        if (streamGeneration === state.generation) {
          appendSessionMessage(session, "assistant", reply)
        }
        response.end(frame({ type: "done", status: "complete" }))
      }, 600)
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
