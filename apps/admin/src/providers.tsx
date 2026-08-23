import type { AuthProvider, DataProvider } from "@refinedev/core"
import { authApi, adminApi } from "./api/client"

export const authProvider: AuthProvider = {
  login: async ({ username, password, turnstile_token }) => {
    const result = await authApi.login(String(username), String(password), turnstile_token)
    if (result.user.role !== "admin") return { success: false, error: { name: "Forbidden", message: "仅管理员可进入管理端" } }
    return { success: true, redirectTo: "/users" }
  },
  logout: async () => {
    await authApi.logout()
    return { success: true, redirectTo: "/login" }
  },
  check: async () => {
    try {
      const result = await authApi.me()
      return result.user.role === "admin" ? { authenticated: true } : { authenticated: false, redirectTo: "/login" }
    } catch {
      return { authenticated: false, redirectTo: "/login" }
    }
  },
  getPermissions: async () => {
    const result = await authApi.me()
    return [result.user.role]
  },
  getIdentity: async () => {
    const result = await authApi.me()
    return { id: result.user.id, name: result.user.username, role: result.user.role }
  },
  onError: async () => ({ redirectTo: "/login", logout: true }),
}

function queryString(params: Record<string, unknown> | undefined) {
  if (!params) return ""
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => value !== undefined && value !== "" && query.set(key, String(value)))
  const encoded = query.toString()
  return encoded ? `?${encoded}` : ""
}

export const dataProvider = {
  getApiUrl: () => "/api/v1/admin",
  getList: async ({ resource, pagination, filters }: any) => {
    if (resource === "roles") {
      const items = await adminApi.roles()
      return { data: items, total: items.length }
    }
    const params: Record<string, unknown> = { page: pagination?.currentPage || 1, page_size: pagination?.pageSize || 20 }
    filters?.forEach((filter: any) => {
      if ("field" in filter && "value" in filter) params[filter.field] = filter.value
    })
    const result = resource === "users" ? await adminApi.users(queryString(params)) : resource === "assets" ? await adminApi.assets(queryString(params)) : await adminApi.projects(queryString(params))
    return { data: result.items, total: result.pagination.total }
  },
  getOne: async ({ resource, id }: any) => {
    const list = resource === "users" ? await adminApi.users(`?q=${encodeURIComponent(String(id))}`) : resource === "assets" ? await adminApi.assets(`?q=${encodeURIComponent(String(id))}&include_deleted=true`) : await adminApi.projects(`?q=${encodeURIComponent(String(id))}`)
    const item = list.items.find((entry) => entry.id === id)
    if (!item) throw new Error("资源不存在")
    return { data: item }
  },
  create: async ({ resource, variables }: any) => {
    if (resource !== "users") throw new Error("当前资源不支持创建")
    return { data: await adminApi.createUser(variables) }
  },
  update: async ({ resource, id, variables }: any) => {
    const data = resource === "users" ? await adminApi.updateUser(String(id), variables) : resource === "assets" ? await adminApi.updateAsset(String(id), variables) : await adminApi.updateProject(String(id), variables)
    return { data }
  },
  deleteOne: async ({ resource, id }: any) => {
    if (resource !== "assets") throw new Error("当前资源不支持删除")
    return { data: await adminApi.updateAsset(String(id), { deleted: true }) }
  },
} as unknown as DataProvider
