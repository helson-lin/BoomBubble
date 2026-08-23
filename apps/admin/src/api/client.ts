const API_BASE = "/api/v1"

export type Page<T> = {
  items: T[]
  pagination: { page: number; page_size: number; total: number }
}

export type AdminUser = {
  id: string
  username: string
  email: string | null
  display_name: string | null
  avatar_url: string | null
  email_verified_at: string | null
  last_login_at: string | null
  auth_providers: string[]
  role: "admin" | "user" | string
  is_active: boolean
  created_at: string
  updated_at: string
}

export type Role = {
  name: string
  label: string
  scope: "system" | "project"
  description: string
  permissions: string[]
  user_count: number
}
export type ProjectMember = {
  user_id: string
  username: string
  email: string | null
  role: "owner" | "admin" | "editor" | "operator" | "viewer"
  joined_at: string | null
}
export type Asset = {
  id: string
  owner_user_id: string | null
  owner_username: string | null
  project_id: string | null
  project_name: string | null
  source: string
  kind: string
  name: string
  original_filename: string | null
  mime_type: string | null
  size_bytes: number
  storage_backend: string
  preview_url: string
  poster_url: string | null
  deleted_at: string | null
  created_at: string
}
export type Project = {
  id: string
  name: string
  status: string
  owner_user_id: string | null
  owner_username: string | null
  member_count: number
  created_at: string
  updated_at: string
}

export type ProviderCapability = "llm" | "image" | "video" | "tts" | "processing"
export type ProviderConfig = {
  provider: string
  label: string
  capability: ProviderCapability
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

export type ProviderConfigPatch = {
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

export async function api<T>(
  path: string,
  init: RequestInit = {},
  options: { redirectOnUnauthorized?: boolean } = {},
): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(init.headers || {}) },
    ...init,
  })
  const payload = (await response.json().catch(() => null)) as { detail?: string } | T | null
  if (!response.ok) {
    if (response.status === 401 && options.redirectOnUnauthorized !== false) {
      window.location.href = "/login"
    }
    throw new Error(typeof payload === "object" && payload && "detail" in payload ? payload.detail : `请求失败（${response.status}）`)
  }
  return payload as T
}

export const authApi = {
  login: (username: string, password: string, turnstileToken?: string) =>
    api<{ user: { id: string; username: string; email?: string | null; display_name?: string | null; avatar_url?: string | null; email_verified?: boolean; auth_providers?: string[]; role: string } }>(
      "/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ username, password, ...(turnstileToken ? { turnstile_token: turnstileToken } : {}) }),
      },
      { redirectOnUnauthorized: false },
    ),
  me: () => api<{ user: { id: string; username: string; email?: string | null; display_name?: string | null; avatar_url?: string | null; email_verified?: boolean; auth_providers?: string[]; role: string } }>("/auth/me"),
  logout: () => api<void>("/auth/logout", { method: "POST" }),
}

export const adminApi = {
  users: (params = "") => api<Page<AdminUser>>(`/admin/users${params}`),
  createUser: (body: unknown) => api<AdminUser>("/admin/users", { method: "POST", body: JSON.stringify(body) }),
  updateUser: (id: string, body: unknown) => api<AdminUser>(`/admin/users/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  roles: () => api<Role[]>("/admin/roles"),
  assets: (params = "") => api<Page<Asset>>(`/admin/assets${params}`),
  updateAsset: (id: string, body: unknown) => api<Asset>(`/admin/assets/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  projects: (params = "") => api<Page<Project>>(`/admin/projects${params}`),
  updateProject: (id: string, body: unknown) => api<Project>(`/admin/projects/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  projectMembers: (id: string, params = "") => api<Page<ProjectMember>>(`/admin/projects/${id}/members${params}`),
  projectMemberCandidates: (id: string, params = "") => api<Page<AdminUser>>(`/admin/projects/${id}/member-candidates${params}`),
  addProjectMember: (id: string, body: unknown) => api<ProjectMember>(`/admin/projects/${id}/members`, { method: "POST", body: JSON.stringify(body) }),
  updateProjectMember: (projectId: string, userId: string, body: unknown) => api<ProjectMember>(`/admin/projects/${projectId}/members/${userId}`, { method: "PATCH", body: JSON.stringify(body) }),
  removeProjectMember: (projectId: string, userId: string) => api<void>(`/admin/projects/${projectId}/members/${userId}`, { method: "DELETE" }),
  providerConfigs: () => api<{ configs: ProviderConfig[] }>("/admin/provider-configs"),
  updateProviderConfig: (provider: string, capability: ProviderCapability, body: ProviderConfigPatch) => api<ProviderConfig>(`/admin/provider-configs/${provider}/${capability}`, { method: "PUT", body: JSON.stringify(body) }),
  testProviderConfig: (provider: string, capability: ProviderCapability) => api<{ status: "success" | "failed"; message: string; config: ProviderConfig }>(`/admin/provider-configs/${provider}/${capability}/test`, { method: "POST", body: "{}" }),
  providerModels: (provider: string, capability: ProviderCapability, body: ProviderConfigPatch) => api<{ models: string[]; source: string }>(`/admin/provider-configs/${provider}/${capability}/models`, { method: "POST", body: JSON.stringify(body) }),
  deleteProviderConfig: (provider: string, capability: ProviderCapability) => api<void>(`/admin/provider-configs/${provider}/${capability}`, { method: "DELETE" }),
}
