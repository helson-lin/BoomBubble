export type JobStatus =
  | "CREATED"
  | "PLANNING"
  | "PLANNED"
  | "VALIDATING"
  | "SCRIPTING"
  | "STORYBOARDING"
  | "ASSET_PROCESSING"
  | "VOICE_SYNTHESIS"
  | "VIDEO_RENDERING"
  | "QA_CHECKING"
  | "EXPERIMENTING"
  | "READY"
  | "PUBLISHED"
  | "FAILED_RETRYABLE"
  | "FAILED_MANUAL_REVIEW"

export type TaskStatus = import("@/lib/runStatus").RunStatus
export type CanvasTaskActivity = import("@/lib/canvasTasks").CanvasTaskActivity

export interface TaskSummary {
  task_name: string
  agent_name: string
  status: TaskStatus
  retry_count: number
  version: number
  error: string | null
  message?: string | null
  output?: Record<string, unknown>
  started_at?: string | null
  ended_at?: string | null
}

export interface JobStatusResponse {
  project_id: string
  job_id: string
  project_name: string
  status: JobStatus
  product_id: string
  platform: string
  style: string
  duration_sec: number
  variant_count: number
  current_version: number
  error_message: string | null
  tasks: TaskSummary[]
  created_at: string
  updated_at: string
  metadata: Record<string, unknown>
}

export interface ArtifactOut {
  id: string
  artifact_type: string
  uri: string
  version: number
  variant_index: number
  metadata: Record<string, unknown>
}

export interface CreateJobPayload {
  project_id?: string
  project_name?: string
  product?: {
    product_id: string
    product_name: string
    category?: string
    price?: number
    currency?: string
    target_audience?: string[]
    pain_points?: string[]
    selling_points?: string[]
    evidence_points?: string[]
    promo?: { discount_text?: string; cta?: string }
    assets?: {
      images?: string[]
      files?: Array<{ uri: string; name: string; mime_type: string }>
      logo?: string
    }
    brand?: { tone?: string; colors?: string[]; name?: string }
    platform?: string
    duration_sec?: number
    style?: string
    /** UGC template id (storyboard-first) */
    template_id?: string
    hook_type?: string
    image_model?: string
    video_model?: string
  }
  platform?: string
  duration_sec?: number
  style?: string
  template_id?: string
  hook_type?: string
  image_model?: string
  video_model?: string
  llm_provider?: string
  llm_model?: string
  variant_count?: number
  /** false = skip TTS, use Seedance native audio; true = external TTS mix */
  tts_enabled?: boolean
  /** Natural-language intake submitted to the creative Agent. */
  agent_message?: string
  /** Simple requests may invoke one real capability directly. */
  agent_action?: "gen_image"
  agent_runtime?: "react"
  /** agent = goal-directed smart canvas; legacy modes remain API-compatible */
  work_mode?: "agent" | "pipeline" | "free"
}

export type AgentStreamUsage = {
  input_tokens?: number
  output_tokens?: number
}

export type AgentExecutionMode = "analyze" | "draft" | "execute"

export type AgentApprovalResponse = {
  approval_id: string
  decision: "approve" | "reject"
}

export type AgentApprovalRequest = {
  id: string
  operation: string
  target: string
  revision: number
  expires_at: number
  max_cost_cny?: number | null
}

export type AgentStreamEvent = {
  type:
    | "session"
    | "heartbeat"
    | "trace"
    | "tool.call"
    | "tool.result"
    | "task.pending"
    | "task.waiting"
    | "task.done"
    | "message.start"
    | "message.delta"
    | "message.done"
    | "question"
    | "done"
    | "error"
  id?: string
  stage?: string
  name?: string
  label?: string
  status?: string
  summary?: string
  message?: string
  delta?: string
  options?: string[]
  question_kind?: "clarification" | "approval" | "continuation"
  approval?: AgentApprovalRequest
  arguments?: Record<string, unknown>
  output?: Record<string, unknown>
  artifact_ids?: string[]
  session_id?: string
  code?: string
  failure_stage?: string
  usage?: AgentStreamUsage
  media_budget?: {
    runs_started?: number
    outputs_started?: number
    task_count?: number
    known_cost_cny?: number
    has_unknown_cost?: boolean
  }
  persisted?: boolean
  run_id?: string
  run_status?: string
  wait_reason?: string
  task_id?: string
  node_id?: string
}

export type AgentRunStatus = {
  active: boolean
  run_id?: string | null
  conversation_id?: string | null
  status?: string | null
  wait_reason?: string | null
  started_at?: string | null
  finished_at?: string | null
  provider?: string | null
  model?: string | null
  input_tokens?: number | null
  output_tokens?: number | null
  media_cost_cny?: number | null
  media_cost_unknown?: boolean
  media_task_count?: number
  media_output_count?: number
  media_estimated_cost_cny?: number | null
  media_settled_cost_cny?: number | null
  llm_estimated_cost_cny?: number | null
  llm_cost_unknown?: boolean
  unknown_cost_sources?: string[]
  failure_stage?: string | null
  error_message?: string | null
}

export type AgentRunReleaseResult = {
  released: number
  run_ids: string[]
  preserved_task_count?: number
  message: string
}

export interface AgentSessionSummary {
  id: string
  title: string
  preview: string
  message_count: number
  created_at: string
  updated_at: string
}

export interface AgentSessionMessage {
  id: string
  role: "user" | "assistant" | string
  content: string
  sequence: number
  status: string
  created_at: string
  completed_at: string | null
  question_kind?: "clarification" | "approval" | "continuation" | null
  question_options?: string[]
  pending_approval?: AgentApprovalRequest | null
}

export interface AgentSessionListResponse {
  sessions: AgentSessionSummary[]
  latest_session_id: string | null
}

export interface AgentSessionDetailResponse {
  session: AgentSessionSummary
  active_skill?: CreativeSkillBindingSummary | null
  messages: AgentSessionMessage[]
  runs: AgentRunHistory[]
  events_truncated?: boolean
}

export interface AgentEventSummary {
  sequence: number
  event_type: string
  tool_name?: string | null
  input: Record<string, unknown>
  output: Record<string, unknown>
  created_at: string
}

export interface AgentRunHistory {
  id: string
  trigger_message_id?: string | null
  assistant_message_id?: string | null
  execution_mode: AgentExecutionMode | string
  status: string
  wait_reason?: string | null
  started_at: string
  finished_at?: string | null
  failure_stage?: string | null
  error_message?: string | null
  input_tokens?: number | null
  output_tokens?: number | null
  media_task_count: number
  media_output_count: number
  media_estimated_cost_cny?: number | null
  media_settled_cost_cny?: number | null
  media_cost_unknown: boolean
  llm_estimated_cost_cny?: number | null
  llm_cost_unknown: boolean
  unknown_cost_sources: string[]
  skill?: CreativeSkillRunSnapshotSummary | null
  events: AgentEventSummary[]
}

export interface CreativeSkillBindingSummary {
  skill_id?: string | null
  version?: number | null
  name?: string | null
  content_hash?: string | null
  availability:
    | "active"
    | "disabled"
    | "deleted"
    | "invalid_assets"
    | "invalid_configuration"
    | "private"
  bound_at: string
  updated_at: string
}

export interface CreativeSkillRunSnapshotSummary {
  skill_id?: string | null
  version?: number | null
  name?: string | null
  content_hash?: string | null
  private: boolean
}

export interface CreativeSkillBindingResponse {
  binding: CreativeSkillBindingSummary | null
}

export type CreativeSkillStatus = "draft" | "active" | "disabled"
export type CreativeSkillCapabilityId =
  | "canvas.graph.initialize"
  | "canvas.node.create"
  | "canvas.node.update"
  | "canvas.edge.connect"
  | "canvas.node.delete"
  | "canvas.edge.disconnect"
  | "canvas.revision.restore"
  | "canvas.node.execute"
  | "canvas.graph.inspect"
  | "canvas.media.inspect"
export type CreativeSkillNodeKind =
  | "gen_image"
  | "gen_video"
  | "tts"
  | "text"
  | "subtitle"
  | "bgm"
  | "timeline"
  | "remove_background"
  | "outpaint"
  | "upscale"
  | "inpaint"
  | "media_qa"
  | "variant_experiment"
  | "publish_video"

export interface CreativeSkillModelDefault {
  provider: "volcengine" | "tencent" | "minimax" | "newapi" | "apimart"
  model: string
}

export interface CreativeSkillDefaults {
  image?: CreativeSkillModelDefault | null
  video?: CreativeSkillModelDefault | null
  aspect_ratio?: string | null
  video_resolution?: "720p" | "1080p" | null
  duration_sec?: number | null
}

export interface CreativeSkillStyle {
  mode: "none" | "suggested" | "locked"
  style_bible?: string
  prompt_rules?: string[]
  negative_rules?: string[]
}

export interface CreativeSkillCostPolicy {
  max_media_tasks: number
  confirmation_cny: number
}

export interface CreativeSkillManifestV1 {
  schema_version: 1
  name: string
  description?: string
  triggers?: string[]
  example_requests?: string[]
  instructions: string
  allowed_capabilities: CreativeSkillCapabilityId[]
  allowed_node_kinds: CreativeSkillNodeKind[]
  defaults?: CreativeSkillDefaults
  style?: CreativeSkillStyle
  shot_rules?: string[]
  reference_asset_ids?: string[]
  cost_policy?: CreativeSkillCostPolicy
}

export interface CreativeSkillSummary {
  id: string
  name: string
  description: string
  status: CreativeSkillStatus
  visibility: "private"
  current_version: number
  draft_revision: number
  cover_asset_id?: string | null
  reference_asset_count: number
  created_at: string
  updated_at: string
}

export interface CreativeSkillVersionOut {
  version: number
  content_hash: string
  manifest: CreativeSkillManifestV1
  created_at: string
}

export interface CreativeSkillDetail extends CreativeSkillSummary {
  draft_manifest: CreativeSkillManifestV1
  versions: CreativeSkillVersionOut[]
}

export interface CreativeSkillListResponse {
  skills: CreativeSkillSummary[]
  total: number
}

export interface CreativeSkillValidationIssue {
  level: "error" | "warning"
  code: string
  path: string
  message: string
}

export interface CreativeSkillValidationResponse {
  valid: boolean
  issues: CreativeSkillValidationIssue[]
  context_summary: string
  context_character_count: number
  estimated_context_tokens: number
  allowed_capabilities: CreativeSkillCapabilityId[]
  allowed_node_kinds: CreativeSkillNodeKind[]
  reference_asset_count: number
  will_execute: false
  media_tasks_created: 0
}

/** Sensible draft for “new Skill” forms. */
export function emptyCreativeSkillManifest(
  name = "未命名 Skill",
): CreativeSkillManifestV1 {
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

export function listCreativeSkills(params?: {
  q?: string
  status?: CreativeSkillStatus
  limit?: number
  offset?: number
}) {
  const query = new URLSearchParams()
  if (params?.q) query.set("q", params.q)
  if (params?.status) query.set("status", params.status)
  if (params?.limit != null) query.set("limit", String(params.limit))
  if (params?.offset != null) query.set("offset", String(params.offset))
  const suffix = query.toString() ? `?${query}` : ""
  return request<CreativeSkillListResponse>(`/api/v1/skills${suffix}`)
}

export function createCreativeSkill(body: {
  manifest: CreativeSkillManifestV1
  cover_asset_id?: string | null
}) {
  return request<CreativeSkillDetail>("/api/v1/skills", {
    method: "POST",
    body: JSON.stringify(body),
  })
}

export function getCreativeSkill(skillId: string) {
  return request<CreativeSkillDetail>(`/api/v1/skills/${skillId}`)
}

export function updateCreativeSkillDraft(
  skillId: string,
  body: {
    expected_draft_revision: number
    manifest: CreativeSkillManifestV1
    cover_asset_id?: string | null
  },
) {
  return request<CreativeSkillDetail>(`/api/v1/skills/${skillId}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  })
}

export function validateCreativeSkill(skillId: string) {
  return request<CreativeSkillValidationResponse>(
    `/api/v1/skills/${skillId}/validate`,
    { method: "POST" },
  )
}

export function publishCreativeSkill(
  skillId: string,
  expected_draft_revision: number,
) {
  return request<CreativeSkillVersionOut>(`/api/v1/skills/${skillId}/publish`, {
    method: "POST",
    body: JSON.stringify({ expected_draft_revision }),
  })
}

export function duplicateCreativeSkill(skillId: string, name?: string) {
  return request<CreativeSkillDetail>(`/api/v1/skills/${skillId}/duplicate`, {
    method: "POST",
    body: JSON.stringify(name ? { name } : {}),
  })
}

export function disableCreativeSkill(skillId: string) {
  return request<CreativeSkillSummary>(`/api/v1/skills/${skillId}/disable`, {
    method: "POST",
  })
}

export function deleteCreativeSkill(skillId: string) {
  return request<void>(`/api/v1/skills/${skillId}`, { method: "DELETE" })
}

export interface TemplateItem {
  id: string
  label: string
  best_use: string
  mvp_mode: string
  shot_count: number
  script_beats: string[]
  compliance_flags: string[]
  /** Path B: free-canvas gen_video master prompt with [placeholders] */
  master_prompt_en?: string
}

export interface HookItem {
  id: string
  zh: string
  en: string
}

export interface TemplatesResponse {
  version: string
  aspect_ratio: string
  default_template_id: string
  free_canvas_mode?: string
  hooks: HookItem[]
  templates: TemplateItem[]
}

export function listTemplates() {
  return request<TemplatesResponse>("/api/v1/templates")
}

export type ApplyTemplateBody = {
  template_id: string
  product_name?: string
  pain_points?: string[]
  selling_points?: string[]
  category?: string
  extra?: Record<string, string>
}

export type ApplyTemplateResult = {
  template_id: string
  label: string
  best_use: string
  aspect_ratio: string
  master_prompt_en: string
  prompt: string
  slots: Record<string, string>
  compliance_flags: string[]
}

/** Server-side fill of UGC master prompt for free-canvas gen_video. */
export function applyUgcTemplate(body: ApplyTemplateBody) {
  return request<ApplyTemplateResult>("/api/v1/templates/apply", {
    method: "POST",
    body: JSON.stringify(body),
  })
}

export interface MediaModelItem {
  id: string
  label: string
  provider?: string
  family?: string
  tier?: string
  best_for?: string
  is_default?: boolean
  duration_min?: number
  duration_max?: number
  /** Exact durations supported by this model. */
  duration_options?: number[]
  default_duration?: number
  /** Image quality tiers or pixel sizes, e.g. "2K" or "1440x2560". */
  resolutions?: string[]
  default_resolution?: string
  /** Exact duration choices for each video resolution. */
  resolution_duration_options?: Record<string, number[]>
  /** Empty means the current generation mode follows its reference image. */
  aspect_ratios?: string[]
  /** Video: supported i2v modes e.g. "first_frame" | "last_frame" */
  modes?: string[]
  /** Whether this image/video model accepts reference images. */
  supports_reference_images?: boolean
  /** Maximum total image references, including upstream images. */
  max_reference_images?: number
}

export interface MediaModelsResponse {
  llm: {
    channels: LlmChannelItem[]
    default_provider: string
    default_model: string
  }
  image_models: MediaModelItem[]
  video_models: MediaModelItem[]
  image_channels?: MediaChannelItem[]
  video_channels?: MediaChannelItem[]
  processing_channels?: MediaChannelItem[]
  defaults: {
    image_model: string
    video_model: string
  }
}

export interface LlmChannelItem extends MediaChannelItem {
  model: string
  models: string[]
  is_default: boolean
}

export interface AgentLlmSelection {
  provider: string
  model: string
}

export interface AgentAttachment {
  uri: string
  url: string
  name: string
  mime_type: string
  kind: "image" | "document"
}

export interface AgentStreamOptions {
  signal?: AbortSignal
  firstEventTimeoutMs?: number
  idleTimeoutMs?: number
  referenceImages?: string[]
  attachments?: AgentAttachment[]
  executionMode?: AgentExecutionMode
  approval?: AgentApprovalResponse
  clientRequestId?: string
}

export interface MediaChannelItem {
  id: string
  label: string
  protocol: string
  capabilities: string[]
  configured: boolean
  available: boolean
}

export interface AuthUser {
  id: string
  username: string
  role: string
}

export interface AuthResponse {
  authenticated: boolean
  user: AuthUser
}

export interface ProviderConfigItem {
  provider: string
  label: string
  capability: "llm" | "image" | "video" | "tts" | "processing"
  version: number
  enabled: boolean
  is_default: boolean
  configured: boolean
  available: boolean
  source: "database" | "environment"
  base_url: string
  default_model: string
  models: string[]
  api_key_masked: string
  secret_id_masked: string
  secret_key_masked: string
  config: Record<string, unknown>
  last_test_status?: "success" | "failed" | null
  last_test_message?: string | null
  last_test_at?: string | null
  updated_at?: string | null
}

export interface ProviderConfigPatch {
  enabled: boolean
  is_default: boolean
  base_url: string
  default_model: string
  models: string[]
  api_key?: string
  secret_id?: string
  secret_key?: string
  config?: Record<string, unknown>
}

export function getCurrentUser(options?: { notifyOnUnauthorized?: boolean }) {
  return request<AuthResponse>("/api/v1/auth/me", undefined, options)
}

export function login(
  username: string,
  password: string,
  turnstileToken?: string,
) {
  return request<AuthResponse>(
    "/api/v1/auth/login",
    {
      method: "POST",
      body: JSON.stringify({
        username,
        password,
        ...(turnstileToken ? { turnstile_token: turnstileToken } : {}),
      }),
    },
    { notifyOnUnauthorized: false },
  )
}

export async function logout() {
  await request<void>("/api/v1/auth/logout", { method: "POST" })
}

export function listMediaModels() {
  return request<MediaModelsResponse>("/api/v1/media-models")
}

export function listProviderConfigs() {
  return request<{ configs: ProviderConfigItem[] }>(
    "/api/v1/admin/provider-configs",
  )
}

export function updateProviderConfig(
  capability: ProviderConfigItem["capability"],
  provider: string,
  body: ProviderConfigPatch,
) {
  return request<ProviderConfigItem>(
    `/api/v1/admin/provider-configs/${provider}/${capability}`,
    { method: "PUT", body: JSON.stringify(body) },
  )
}

export function testProviderConfig(
  capability: ProviderConfigItem["capability"],
  provider: string,
) {
  return request<{
    status: "success" | "failed"
    message: string
    config: ProviderConfigItem
  }>(`/api/v1/admin/provider-configs/${provider}/${capability}/test`, {
    method: "POST",
    body: JSON.stringify({}),
  })
}

export function deleteProviderConfig(
  capability: ProviderConfigItem["capability"],
  provider: string,
) {
  return request<void>(
    `/api/v1/admin/provider-configs/${provider}/${capability}`,
    { method: "DELETE" },
  )
}

function humanizeApiDetail(detail: string): string {
  const translations: Array<[RegExp, string]> = [
    [/^file too large:\s*(.+)$/i, "文件过大：$1"],
    [/^unsupported type:\s*(.+)$/i, "不支持的文件类型：$1"],
    [/^invalid image:\s*(.+)$/i, "图片文件无效：$1"],
    [/^invalid video:\s*(.+)$/i, "视频文件无效：$1"],
    [/^invalid audio:\s*(.+)$/i, "音频文件无效：$1"],
    [/^empty uploads$/i, "没有可上传的文件"],
    [/^no files$/i, "请选择要上传的文件"],
  ]
  for (const [pattern, replacement] of translations) {
    if (pattern.test(detail)) return detail.replace(pattern, replacement)
  }
  return detail
}

export function apiErrorMessageFromText(text: string, fallback: string): string {
  if (!text.trim()) return fallback
  try {
    const payload = JSON.parse(text) as {
      detail?: unknown
      message?: unknown
    }
    const detail = payload.detail ?? payload.message
    if (typeof detail === "string") return humanizeApiDetail(detail)
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) =>
          item && typeof item === "object" && "msg" in item
            ? String((item as { msg: unknown }).msg)
            : String(item),
        )
        .filter(Boolean)
      if (messages.length) return messages.join("；")
    }
    if (detail && typeof detail === "object") {
      const record = detail as {
        code?: unknown
        message?: unknown
        issues?: Array<{ message?: unknown; code?: unknown }>
      }
      const issueMessages = (record.issues || [])
        .map((item) =>
          item && typeof item === "object" && item.message
            ? String(item.message)
            : "",
        )
        .filter(Boolean)
      if (issueMessages.length) return issueMessages.join("；")
      if (record.message != null && String(record.message).trim()) {
        return String(record.message)
      }
      if (record.code != null && String(record.code).trim()) {
        return String(record.code)
      }
    }
  } catch {
    return text
  }
  return fallback
}

async function responseErrorMessage(res: Response): Promise<string> {
  const fallback = `${res.status} ${res.statusText}`.trim()
  return apiErrorMessageFromText(await res.text(), fallback)
}

async function request<T>(
  path: string,
  init?: RequestInit,
  options: { notifyOnUnauthorized?: boolean } = {},
): Promise<T> {
  const res = await fetch(path, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  })
  if (res.status === 401 && options.notifyOnUnauthorized !== false) {
    window.dispatchEvent(new Event("boombuble:auth-required"))
  }
  if (!res.ok) {
    throw new Error(await responseErrorMessage(res))
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export interface ProjectSummary {
  project_id: string
  job_id: string
  name: string
  product_id: string
  status: JobStatus
  duration_sec: number
  platform: string
  cover_uri: string | null
  cover_url: string | null
  image_count: number
  created_at: string
  updated_at: string
}

export interface AssetItem {
  id?: string
  uri: string
  url: string
  name: string
  kind: string
  size_bytes: number
  created_at?: string | null
  source?: string
  job_id?: string | null
  project_name?: string | null
  label?: string | null
  artifact_id?: string | null
}

export function chatTextNodeLlm(
  jobId: string,
  nodeId: string,
  body: {
    message: string
    current_text?: string
    llm_provider?: string
    llm_model?: string
    reference_images?: string[]
    attachments?: Array<{ uri: string; name: string; mime_type: string }>
  },
) {
  return request<{
    node_id: string
    text: string
    provider: string
    model: string
  }>(`/api/v1/video-jobs/${jobId}/free-nodes/${nodeId}/llm-chat`, {
    method: "POST",
    body: JSON.stringify(body),
  })
}

export function createVideoJob(body: CreateJobPayload) {
  return request<{ project_id: string; job_id: string; status: JobStatus }>("/api/v1/video-jobs", {
    method: "POST",
    body: JSON.stringify(body),
  })
}

export function listAgentSessions(jobId: string) {
  return request<AgentSessionListResponse>(
    `/api/v1/video-jobs/${jobId}/agent-sessions`,
  )
}

export function createAgentSession(jobId: string) {
  return request<AgentSessionDetailResponse>(
    `/api/v1/video-jobs/${jobId}/agent-sessions`,
    { method: "POST" },
  )
}

export function getAgentSession(jobId: string, sessionId: string) {
  return request<AgentSessionDetailResponse>(
    `/api/v1/video-jobs/${jobId}/agent-sessions/${sessionId}`,
  )
}

export function bindAgentSessionSkill(jobId: string, sessionId: string, skillId: string) {
  return request<CreativeSkillBindingResponse>(
    `/api/v1/video-jobs/${jobId}/agent-sessions/${sessionId}/skill`,
    {
      method: "PUT",
      body: JSON.stringify({ skill_id: skillId }),
    },
  )
}

export function unbindAgentSessionSkill(jobId: string, sessionId: string) {
  return request<CreativeSkillBindingResponse>(
    `/api/v1/video-jobs/${jobId}/agent-sessions/${sessionId}/skill`,
    { method: "DELETE" },
  )
}

export function getAgentRunStatus(jobId: string) {
  return request<AgentRunStatus>(`/api/v1/video-jobs/${jobId}/agent-run`)
}

export function releaseAgentRun(jobId: string) {
  return request<AgentRunReleaseResult>(
    `/api/v1/video-jobs/${jobId}/agent-run/release`,
    { method: "POST" },
  )
}

export async function streamAgentMessage(
  jobId: string,
  message: string,
  sessionId: string | null,
  onEvent: (event: AgentStreamEvent) => void,
  llmSelection?: AgentLlmSelection,
  options?: AgentStreamOptions,
) {
  const requestController = new AbortController()
  const firstEventTimeoutMs = options?.firstEventTimeoutMs ?? 15_000
  const idleTimeoutMs = options?.idleTimeoutMs ?? 45_000
  let watchdog: number | null = null
  let timeoutMessage = ""
  let reader: ReadableStreamDefaultReader<Uint8Array> | null = null
  const abortFromCaller = () => requestController.abort(options?.signal?.reason)
  const armWatchdog = (delay: number, message: string) => {
    if (watchdog !== null) window.clearTimeout(watchdog)
    watchdog = window.setTimeout(() => {
      timeoutMessage = message
      requestController.abort()
    }, delay)
  }

  if (options?.signal?.aborted) abortFromCaller()
  else options?.signal?.addEventListener("abort", abortFromCaller, { once: true })
  armWatchdog(firstEventTimeoutMs, "Agent 连接超时，请检查服务状态后重试。")

  try {
    const response = await fetch(`/api/v1/video-jobs/${jobId}/agent-stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify(
        buildAgentMessagePayload(
          message,
          sessionId,
          llmSelection,
          options,
        ),
      ),
      credentials: "include",
      signal: requestController.signal,
    })
    if (response.status === 401) {
      window.dispatchEvent(new Event("boombuble:auth-required"))
    }
    if (!response.ok) throw new Error(await responseErrorMessage(response))
    if (!response.body) throw new Error("Agent 流式响应不可用")

    reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ""
    let terminalEventReceived = false
    while (true) {
      const { value, done } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      const frames = buffer.split("\n\n")
      buffer = frames.pop() || ""
      for (const frame of frames) {
        const data = frame
          .split("\n")
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trim())
          .join("")
        if (!data) continue
        const event = JSON.parse(data) as AgentStreamEvent
        terminalEventReceived ||= event.type === "done" || event.type === "error"
        armWatchdog(idleTimeoutMs, "Agent 响应中断，请检查所选模型后重试。")
        onEvent(event)
      }
      if (done) break
    }
    if (!terminalEventReceived) {
      throw new Error("Agent 连接提前结束，请重试本轮对话。")
    }
  } catch (error) {
    if (timeoutMessage) throw new Error(timeoutMessage)
    if (options?.signal?.aborted) throw new Error("已停止本轮 Agent")
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new Error("Agent 连接已中断，请重试。")
    }
    throw error
  } finally {
    if (watchdog !== null) window.clearTimeout(watchdog)
    options?.signal?.removeEventListener("abort", abortFromCaller)
    if (requestController.signal.aborted) await reader?.cancel().catch(() => undefined)
  }
}

export function buildAgentMessagePayload(
  message: string,
  sessionId: string | null,
  llmSelection?: AgentLlmSelection,
  options?: AgentStreamOptions,
) {
  return {
    message,
    execution_mode: options?.executionMode ?? "analyze",
    ...(options?.approval ? { approval: options.approval } : {}),
    ...(options?.clientRequestId
      ? { client_request_id: options.clientRequestId }
      : {}),
    ...(sessionId ? { session_id: sessionId } : {}),
    ...(llmSelection
      ? {
          llm_provider: llmSelection.provider,
          llm_model: llmSelection.model,
        }
      : {}),
    ...(options?.referenceImages?.length
      ? { reference_images: options.referenceImages }
      : {}),
    ...(options?.attachments?.length
      ? {
          attachments: options.attachments.map(({ uri, name, mime_type }) => ({
            uri,
            name,
            mime_type,
          })),
        }
      : {}),
  }
}

export function listProjects(limit = 50, offset = 0) {
  return request<{ projects: ProjectSummary[]; total: number }>(
    `/api/v1/video-jobs?limit=${limit}&offset=${offset}`,
  )
}

export function deleteVideoJob(jobId: string) {
  return request<void>(`/api/v1/video-jobs/${jobId}`, { method: "DELETE" })
}

export function listAssets(limit = 120, kind: "all" | "image" | "video" = "all") {
  const q = new URLSearchParams({ limit: String(limit) })
  if (kind !== "all") q.set("kind", kind)
  return request<{
    assets: AssetItem[]
    total: number
    video_count?: number
    image_count?: number
  }>(`/api/v1/assets?${q}`)
}

export function deleteAsset(assetId: string) {
  return request<void>(`/api/v1/assets/${assetId}`, { method: "DELETE" })
}

export function getVideoJob(jobId: string) {
  return request<JobStatusResponse>(`/api/v1/video-jobs/${jobId}`)
}

export function renameVideoJob(jobId: string, name: string) {
  return request<JobStatusResponse>(`/api/v1/video-jobs/${jobId}`, {
    method: "PATCH",
    body: JSON.stringify({ name }),
  })
}

export function getJobArtifacts(jobId: string) {
  return request<{ job_id: string; artifacts: ArtifactOut[] }>(
    `/api/v1/video-jobs/${jobId}/artifacts`,
  )
}

/** Stream URL for local storage artifact preview (image / video / audio). */
export function artifactContentUrl(jobId: string, artifactId: string) {
  return `/api/v1/video-jobs/${jobId}/artifacts/${artifactId}/content`
}

/** Fallback: serve by storage URI (file:// or relative key). */
export function mediaUriUrl(uri: string) {
  return `/api/v1/media?uri=${encodeURIComponent(uri)}`
}

/**
 * Convert a persisted storage reference into something a browser can load.
 *
 * Object-storage URIs such as `s3://…` are backend references, not URLs that
 * can be assigned to an <img>, <video>, or <audio> element. Keep public
 * browser URLs intact and route every other storage/key-shaped value through
 * the authenticated same-origin media endpoint.
 */
export function browserMediaUrl(value: unknown): string | null {
  const raw = typeof value === "string" ? value.trim() : ""
  if (!raw) return null
  // The configured OSS custom domain is an object address, not proof that the
  // bucket ACL allows anonymous reads. Keep it on the authenticated proxy.
  try {
    const parsed = new URL(raw)
    if (
      /^https?:$/i.test(parsed.protocol) &&
      ["oss.helson-lin.cn", "boombubble.oss-cn-shanghai.aliyuncs.com"].includes(
        parsed.hostname.toLowerCase(),
      )
    ) {
      return mediaUriUrl(raw)
    }
  } catch {
    // Fall through to the normal storage-reference handling below.
  }
  if (/^(https?:|data:|blob:|\/)/i.test(raw)) return raw
  return mediaUriUrl(raw)
}

export function isPreviewableMedia(
  art: ArtifactOut,
): "video" | "audio" | "image" | null {
  const uri = (art.uri || "").toLowerCase()
  const ext = uri.split("?")[0].split(".").pop() || ""
  // Prefer file extension so timeline/cover/manifest image paths still preview
  if (["mp4", "webm", "mov"].includes(ext)) return "video"
  if (["wav", "mp3", "m4a", "aac", "ogg"].includes(ext)) return "audio"
  if (["png", "jpg", "jpeg", "webp", "gif"].includes(ext)) return "image"
  return null
}

export function rerunVideoJob(
  jobId: string,
  body: {
    note?: string
    from_status?: JobStatus
    script?: Record<string, unknown>
    image_prompt?: string
    image_prompts?: Record<string, string>
    video_prompt?: string
    video_prompts?: Record<string, string>
  } = {},
) {
  return request<JobStatusResponse>(`/api/v1/video-jobs/${jobId}/rerun`, {
    method: "POST",
    body: JSON.stringify(body),
  })
}

export function runFreeNode(
  jobId: string,
  body: {
    node_id: string
    kind:
      | "gen_image"
      | "gen_video"
      | "tts"
      | "text"
      | "subtitle"
      | "bgm"
      | "timeline"
      | "remove_background"
      | "outpaint"
      | "upscale"
      | "inpaint"
      | "media_qa"
      | "variant_experiment"
      | "publish_video"
    prompt?: string
    content?: string
    force?: boolean
    variant_count?: number
    agent_message?: string
    parent_uris?: string[]
    parent_artifact_ids?: string[]
    reference_uris?: string[]
    input_media?: Array<{
      uri: string
      port?: string
      kind?: string
      node_id?: string
    }>
    operation_config?: Record<string, unknown>
    image_model?: string
    video_model?: string
    model_provider?: string
    duration_sec?: number
    aspect_ratio?: string
    image_size?: string
    style_lock?: string
    video_resolution?: string
    video_mode?: string
    camera_control?: {
      horizontal_angle: number
      vertical_angle: number
      distance: number
      preset?: string
    }
    provider?: string
    voice?: string
  },
  options: { signal?: AbortSignal } = {},
) {
  return request<{
    job_id: string
    node_id: string
    kind: string
    ok: boolean
    message: string
    output: Record<string, unknown>
    artifact_ids: string[]
  }>(`/api/v1/video-jobs/${jobId}/free-nodes/run`, {
    method: "POST",
    body: JSON.stringify(body),
    signal: options.signal,
  })
}

export function enqueueCanvasTasks(
  jobId: string,
  body: {
    node_ids: string[]
    root_node_ids?: string[]
    scope: "all" | "downstream" | "selected"
    force: boolean
    client_request_id: string
  },
) {
  return request<{
    batch_id: string
    tasks: CanvasTaskActivity[]
  }>(`/api/v1/video-jobs/${jobId}/canvas-tasks`, {
    method: "POST",
    body: JSON.stringify(body),
  })
}

export function listCanvasTasks(jobId: string) {
  return request<{ job_id: string; tasks: CanvasTaskActivity[] }>(
    `/api/v1/video-jobs/${jobId}/canvas-tasks`,
  )
}

export function getCanvasTask(jobId: string, taskId: string) {
  return request<CanvasTaskActivity>(
    `/api/v1/video-jobs/${jobId}/canvas-tasks/${taskId}`,
  )
}

export function cancelCanvasTask(jobId: string, taskId: string) {
  return request<CanvasTaskActivity>(
    `/api/v1/video-jobs/${jobId}/canvas-tasks/${taskId}/cancel`,
    { method: "POST", body: JSON.stringify({}) },
  )
}

export function retryCanvasTask(
  jobId: string,
  taskId: string,
  clientRequestId: string,
) {
  return request<CanvasTaskActivity>(
    `/api/v1/video-jobs/${jobId}/canvas-tasks/${taskId}/retry`,
    {
      method: "POST",
      body: JSON.stringify({ client_request_id: clientRequestId }),
    },
  )
}

export function saveFreeGraph(
  jobId: string,
  graph: { nodes: unknown[]; edges: unknown[]; styleLock?: string },
  baseRevision?: number,
) {
  return request<{ ok: boolean; revision: number }>(`/api/v1/video-jobs/${jobId}/free-graph`, {
    method: "PUT",
    body: JSON.stringify({ graph, base_revision: baseRevision }),
  })
}

export type CanvasGraphVersion = {
  version: number
  created_at: string
  node_count: number
  edge_count: number
  is_head: boolean
  reason?: "bootstrap" | "backfill" | "edit" | "autosave" | "restore" | string
  created_by_user_id?: string | null
}

export function getFreeGraph(jobId: string) {
  return request<{
    job_id: string
    nodes: unknown[]
    edges: unknown[]
    styleLock?: string
    revision: number
    reason?: string
    access_role: "owner" | "admin" | "editor" | "operator" | "viewer"
    can_write: boolean
  }>(`/api/v1/video-jobs/${jobId}/free-graph`)
}

export function listFreeGraphVersions(jobId: string) {
  return request<{ job_id: string; versions: CanvasGraphVersion[] }>(
    `/api/v1/video-jobs/${jobId}/free-graph/versions`,
  )
}

export function getFreeGraphVersion(jobId: string, version: number) {
  return request<{
    job_id: string
    nodes: unknown[]
    edges: unknown[]
    styleLock?: string
    revision: number
  }>(`/api/v1/video-jobs/${jobId}/free-graph/versions/${version}`)
}

export function restoreFreeGraphVersion(jobId: string, version: number, baseRevision: number) {
  return request<{
    ok: boolean
    job_id: string
    nodes: unknown[]
    edges: unknown[]
    styleLock?: string
    revision: number
  }>(`/api/v1/video-jobs/${jobId}/free-graph/versions/${version}/restore`, {
    method: "POST",
    body: JSON.stringify({ base_revision: baseRevision }),
  })
}

export function estimateFreeNodes(jobId: string, nodeIds: string[], nodes?: unknown[]) {
  return request<{
    node_count: number
    cost_cny: number | null
    known_cost_cny: number
    seconds: number | null
    known_seconds: number
    unknown_cost_nodes: number
    unknown_time_nodes: number
    approximate: true
  }>(`/api/v1/video-jobs/${jobId}/free-nodes/estimate`, {
    method: "POST",
    body: JSON.stringify({ node_ids: nodeIds, nodes }),
  })
}

export function healthz() {
  return request<{
    status: string
    version: string
  }>("/healthz")
}

export async function uploadProductImages(files: FileList | File[]) {
  const form = new FormData()
  const list = Array.from(files)
  for (const f of list) {
    form.append("files", f)
  }
  const res = await fetch("/api/v1/uploads/images", {
    method: "POST",
    body: form,
    credentials: "include",
  })
  if (res.status === 401) {
    window.dispatchEvent(new Event("boombuble:auth-required"))
  }
  if (!res.ok) {
    throw new Error(await responseErrorMessage(res))
  }
  return res.json() as Promise<{
    uris: string[]
    /** Consumable URLs (CDN / API proxy) for LLM / Agent / external APIs. */
    urls: string[]
    count: number
  }>
}

export async function uploadAgentAttachments(
  files: FileList | File[],
  projectId?: string,
) {
  const form = new FormData()
  for (const file of Array.from(files)) form.append("files", file)
  if (projectId) form.append("project_id", projectId)
  const res = await fetch("/api/v1/uploads/attachments", {
    method: "POST",
    body: form,
    credentials: "include",
  })
  if (res.status === 401) {
    window.dispatchEvent(new Event("boombuble:auth-required"))
  }
  if (!res.ok) throw new Error(await responseErrorMessage(res))
  return res.json() as Promise<{
    items: AgentAttachment[]
    count: number
    storage: string
  }>
}

export async function uploadCanvasMedia(
  files: FileList | File[],
  projectId?: string,
) {
  const form = new FormData()
  for (const file of Array.from(files)) form.append("files", file)
  if (projectId) form.append("project_id", projectId)
  const res = await fetch("/api/v1/uploads/media", {
    method: "POST",
    body: form,
    credentials: "include",
  })
  if (res.status === 401) {
    window.dispatchEvent(new Event("boombuble:auth-required"))
  }
  if (!res.ok) {
    throw new Error(await responseErrorMessage(res))
  }
  return res.json() as Promise<{
    items: Array<{
      uri: string
      url: string
      kind: "image" | "video" | "audio"
      mime_type: string
      name: string
    }>
    uris: string[]
    urls: string[]
    count: number
  }>
}

export async function extractVideoKeyframes(
  uri: string,
  projectId?: string,
  maxFrames = 6,
) {
  return request<{
    items: Array<{
      id: string
      uri: string
      url: string
      kind: "image"
      mime_type: "image/jpeg"
      name: string
      timestamp_sec: number
    }>
    count: number
    source_uri: string
  }>("/api/v1/uploads/video-keyframes", {
    method: "POST",
    body: JSON.stringify({
      uri,
      project_id: projectId || null,
      max_frames: maxFrames,
    }),
  })
}
