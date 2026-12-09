import { fetchWithTimeout } from "./api"

export type HookOnDeny = "warn" | "block"

export interface HookDraft {
  event: string
  command: string
  args: string[]
  name: string
  timeout_sec: number
  on_deny: HookOnDeny
}

export interface HookItem extends HookDraft {
  id: string
  index: number
  notify_only: boolean
  runnable: boolean
  issues: string[]
}

export interface HookListData {
  items: HookItem[]
  events: string[]
  notify_only: string[]
}

export interface HookTestData {
  id: string
  valid: boolean
  runnable: boolean
  notify_only: boolean
  blocking: boolean
  argv: string[]
  executed: false
  would_run: boolean
  issues: string[]
}

async function readHookResponse<T>(res: Response): Promise<T> {
  const text = await res.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (!res.ok) {
    const nested = (data as { error?: { message?: string } } | null)?.error?.message
    const plain = (data as { error?: string } | null)?.error
    throw new Error(nested || plain || `HTTP ${res.status} ${text.slice(0, 120)}`.trim())
  }
  return data as T
}

async function hookAction<T>(body: Record<string, unknown>): Promise<T> {
  return readHookResponse<T>(await fetchWithTimeout("/api/hooks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }))
}

export async function fetchHooks(): Promise<HookListData> {
  return readHookResponse<HookListData>(await fetchWithTimeout("/api/hooks"))
}

export async function createHook(hook: HookDraft): Promise<{ ok: true; data: HookListData }> {
  return hookAction({ action: "create", hook })
}

export async function updateHook(id: string, hook: Partial<HookDraft>): Promise<{ ok: true; data: HookListData }> {
  return hookAction({ action: "update", id, hook })
}

export async function deleteHook(id: string): Promise<{ ok: true; data: HookListData }> {
  return hookAction({ action: "delete", id })
}

/** 静态干跑：后端只校验配置，不执行命令。 */
export async function testHook(payload: { id: string } | { hook: HookDraft }): Promise<{ ok: true; data: HookTestData }> {
  return hookAction({ action: "test", ...payload })
}
