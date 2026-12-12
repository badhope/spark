import type {
  ChatEvent,
  SessionPending,
  Status,
  ProbeResult,
  AutoSelectResult,
  ModelDiscoveryResult,
  ModelScoreboard,
  SessionRow,
  HistoryMessage,
  FullConfig,
  SettingsPayload,
  ModelProfile,
  ModelCapabilities,
  ChatAttachment,
  GoalState,
} from "./types"
import type { CheckpointRow } from "./api-types"
import { useUiStore } from "./store/uiStore"

export type { CheckpointRow } from "./api-types"

const DEFAULT_TIMEOUT_MS = 30000
const REMOTE_TOKEN_KEY = "spark-remote-token"

/** Synchronizer token for cookie-authenticated mutations. Kept in memory so
 *  an XSS payload cannot read it from localStorage; /api/auth/me refreshes it
 *  after every page load. */
let csrfToken = ""

export function setCsrfToken(token: string): void {
  csrfToken = token || ""
}

export interface AuthUser {
  id: number
  username: string
  role: "admin" | "member" | string
  disabled?: boolean
}

export interface AuthMe {
  authenticated: boolean
  auth_enabled: boolean
  user?: AuthUser
  role?: string
  csrf?: string
  source?: string
}

export function getRemoteToken(): string {
  try {
    return localStorage.getItem(REMOTE_TOKEN_KEY) || ""
  } catch {
    return ""
  }
}

export function setRemoteToken(token: string): void {
  try {
    if (token) localStorage.setItem(REMOTE_TOKEN_KEY, token)
    else localStorage.removeItem(REMOTE_TOKEN_KEY)
  } catch {
    /* private mode: pairing still works for this page load via URL token */
  }
}

/** A 401 from a non-loopback server means "pair this device", not "app broken". */
export function isAuthError(err: unknown): boolean {
  return !!err && typeof err === "object" && (err as { status?: number }).status === 401
}

export async function fetchWithTimeout(
  url: string,
  options?: RequestInit,
  timeout = DEFAULT_TIMEOUT_MS,
): Promise<Response> {
  const controller = new AbortController()
  const timeoutId = setTimeout(
    () => controller.abort(new DOMException("Request timeout", "TimeoutError")),
    timeout,
  )
  const onCallerAbort = () => controller.abort()
  if (options?.signal) {
    options.signal.addEventListener("abort", onCallerAbort, { once: true })
  }
  try {
    const headers = new Headers(options?.headers)
    const token = getRemoteToken()
    if (token) headers.set("X-Spark-Token", token)
    if (csrfToken && !headers.has("X-Spark-CSRF")) headers.set("X-Spark-CSRF", csrfToken)
    return await fetch(url, { ...options, headers, signal: controller.signal, credentials: "same-origin" })
  } finally {
    clearTimeout(timeoutId)
    // 关键：请求结束后移除监听，避免长生命周期 signal 上堆积回调（泄漏）
    options?.signal?.removeEventListener("abort", onCallerAbort)
  }
}

export async function readJson<T>(res: Response): Promise<T> {
  // Error bodies are not always JSON (a proxy 502, a 413 from the stdlib
  // server). Parsing unconditionally turned those into "Unexpected token" and
  // hid the real status.
  const text = await res.text()
  let data: unknown = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = null
    }
  }
  if (!res.ok) {
    const rawError = (data as { error?: string | { message?: string } } | null)?.error
    const fromBody = typeof rawError === "string" ? rawError : rawError?.message
    const err = new Error(fromBody || `HTTP ${res.status} ${text.slice(0, 120)}`.trim()) as Error & { status?: number }
    err.status = res.status
    throw err
  }
  return data as T
}

export async function fetchAuthMe(): Promise<AuthMe> {
  const data = await readJson<AuthMe>(await fetchWithTimeout("/api/auth/me"))
  setCsrfToken(data.csrf || "")
  return data
}

export async function login(username: string, password: string): Promise<AuthMe> {
  const data = await readJson<AuthMe>(
    await fetchWithTimeout("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    }),
  )
  setCsrfToken(data.csrf || "")
  return data
}

export async function logout(): Promise<void> {
  await readJson(await fetchWithTimeout("/api/auth/logout", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  }))
  setCsrfToken("")
}

export async function changePassword(oldPassword: string, newPassword: string): Promise<void> {
  await readJson(await fetchWithTimeout("/api/auth/password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
  }))
}

export interface AdminUser extends AuthUser {
  created_at?: number
  last_login_at?: number
}

export async function fetchAdminUsers(): Promise<{ users: AdminUser[]; me: AdminUser | null }> {
  return readJson(await fetchWithTimeout("/api/admin/users"))
}

export async function adminUserAction(payload: Record<string, unknown>): Promise<{ ok: boolean; user?: AdminUser }> {
  return readJson(await fetchWithTimeout("/api/admin/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }))
}

export async function fetchStatus(): Promise<Status> {
  return readJson<Status>(await fetchWithTimeout("/api/status"))
}

export async function claimPairing(code: string, name: string): Promise<{ token: string; device: { id: string; name: string } }> {
  return readJson(
    await fetchWithTimeout("/api/pair/claim", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, name }),
    }),
  )
}

export type RemoteDevice = {
  id: string
  name: string
  created_at: number
  expires_at: number
  last_seen_at: number
  last_path: string
  last_session_id: string
  online: boolean
  idle_sec: number | null
  scope: "device" | "device_admin" | string
  admin_expires_in: number
  admin_used: boolean
}

export async function heartbeatPresence(): Promise<{ ok: boolean; device: RemoteDevice }> {
  return readJson(
    await fetchWithTimeout("/api/presence/heartbeat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    }),
  )
}

export interface GoalSummary {
  id: string
  session_id: string
  objective: string
  status: string
  checklist: { item: string; done?: boolean; evidence?: string }[]
  note?: string
  last_run_at?: number
  stop_reason?: string
  auto_turns?: number
}

export async function fetchGoals(): Promise<{ current: GoalSummary | null; resumable: GoalSummary[] }> {
  try {
    const res = await fetchWithTimeout("/api/goals", {}, 15000)
    if (!res.ok) return { current: null, resumable: [] }
    return await readJson(await Promise.resolve(res))
  } catch {
    return { current: null, resumable: [] }
  }
}

export async function continueGoal(sessionId: string): Promise<{ started: boolean; error?: string }> {
  try {
    const res = await fetchWithTimeout(
      "/api/goals/continue",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId }),
      },
      15000,
    )
    const data = (await res.json().catch(() => ({}))) as { started?: boolean; error?: string }
    return { started: Boolean(data.started), error: data.error ?? (res.ok ? undefined : `HTTP ${res.status}`) }
  } catch (err) {
    return { started: false, error: String(err) }
  }
}

export async function setDemoMode(demo: boolean): Promise<{ ok: boolean; demo_mode: boolean; status: Status }> {
  return readJson(
    await fetchWithTimeout("/api/demo", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ demo }),
    }),
  )
}

export async function fetchConfig(): Promise<FullConfig> {
  return readJson<FullConfig>(await fetchWithTimeout("/api/config"))
}

export interface SlashCommandInfo {
  name: string
  description: string
}

/** 项目里定义的自定义斜杠命令（.spark/commands/*.md）。 */
export async function fetchCommands(): Promise<{ commands: SlashCommandInfo[] }> {
  return readJson(await fetchWithTimeout("/api/commands"))
}

/** 导出当前会话（opencode/codex 的 /export 等价物）。 */
export async function exportSession(
  format: "markdown" | "json" | "html" = "markdown",
): Promise<{ ok: boolean; format: string; content: string }> {
  return readJson(
    await fetchWithTimeout("/api/sessions/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ format }),
    }),
  )
}

export async function saveSettings(
  payload: SettingsPayload,
): Promise<{ ok: boolean; status: Status; mcp_errors: string[]; config: FullConfig }> {
  return readJson(
    await fetchWithTimeout("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  )
}

export async function listSessions(includeArchived = false): Promise<{ sessions: SessionRow[]; current: string }> {
  const qs = includeArchived ? "?include_archived=1" : ""
  return readJson(await fetchWithTimeout(`/api/sessions${qs}`))
}

export async function pinSession(sessionId: string, pinned = true): Promise<SessionRow> {
  const res = await fetchWithTimeout("/api/sessions/pin", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, pinned }),
  })
  const body = await readJson<{ session: SessionRow }>(res)
  return body.session
}

export async function archiveSession(
  sessionId: string,
  archived = true,
): Promise<{ ok: boolean; status?: Status; session?: SessionRow }> {
  return readJson(
    await fetchWithTimeout("/api/sessions/archive", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, archived }),
    }),
  )
}

export async function renameSession(
  sessionId: string,
  title: string,
): Promise<{ ok: boolean; status?: Status }> {
  return readJson(
    await fetchWithTimeout("/api/sessions/rename", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, title }),
    }),
  )
}

export async function fetchHistory(): Promise<{ session_id: string; messages: HistoryMessage[]; goal?: GoalState | null }> {
  return readJson(await fetchWithTimeout("/api/history"))
}

export async function fetchSessionPending(sessionId: string): Promise<SessionPending> {
  return readJson(
    await fetchWithTimeout(`/api/sessions/${encodeURIComponent(sessionId)}/pending`),
  )
}

export async function newSession(): Promise<Status> {
  const data = await readJson<{ status: Status }>(
    await fetchWithTimeout("/api/sessions/new", { method: "POST" }),
  )
  return data.status
}

export async function switchSession(
  sessionId: string,
): Promise<{ status: Status; messages: HistoryMessage[]; goal?: GoalState | null }> {
  return readJson(
    await fetchWithTimeout("/api/sessions/switch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    }),
  )
}

/** Tail a running session turn (GET SSE). Returns when the server closes. */
export async function followSessionEvents(
  sessionId: string,
  afterSeq: number,
  onEvent: (ev: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  if (signal?.aborted) throw new DOMException("Aborted", "AbortError")
  const res = await fetchWithTimeout(
    `/api/sessions/${encodeURIComponent(sessionId)}/stream?after_seq=${Math.max(0, afterSeq)}`,
    { method: "GET", signal },
    600_000,
  )
  if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`)
  const reader = res.body.getReader()
  const onAbort = () => {
    try {
      void reader.cancel()
    } catch {
      /* stream already closed */
    }
  }
  signal?.addEventListener("abort", onAbort, { once: true })
  try {
    const decoder = new TextDecoder()
    let buffer = ""
    for (;;) {
      const { done, value } = await reader.read()
      if (done) return
      buffer += decoder.decode(value, { stream: true })
      let idx: number
      while ((idx = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, idx)
        buffer = buffer.slice(idx + 2)
        for (const line of frame.split("\n")) {
          if (!line.startsWith("data: ")) continue
          const payload = line.slice(6)
          if (!payload || payload === "[DONE]") continue
          let parsed: ChatEvent
          try {
            parsed = JSON.parse(payload) as ChatEvent
          } catch {
            // A proxy can inject an HTML error page mid-stream. Skip that
            // frame instead of tearing down an otherwise live session.
            continue
          }
          if ((parsed as { type?: string }).type === "reset_required") {
            throw new Error("session event buffer reset; reload history")
          }
          onEvent(parsed)
        }
      }
    }
  } finally {
    signal?.removeEventListener("abort", onAbort)
  }
}

export async function cancelTurn(sessionId?: string): Promise<void> {
  await readJson(
    await fetchWithTimeout("/api/cancel", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sessionId ? { session_id: sessionId } : {}),
    }),
  )
}

export async function deleteSession(sessionId: string): Promise<{ ok: boolean; status?: Status }> {
  return readJson(
    await fetchWithTimeout("/api/sessions/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    }),
  )
}

export async function forkSession(
  sessionId?: string,
): Promise<{ ok: boolean; status: Status; messages: HistoryMessage[]; goal?: GoalState | null }> {
  return readJson(
    await fetchWithTimeout("/api/sessions/fork", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId ?? "" }),
    }),
  )
}

export async function deleteMessage(messageId: number): Promise<{
  ok: boolean
  status: Status
  messages: HistoryMessage[]
}> {
  return readJson(
    await fetchWithTimeout("/api/messages/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message_id: messageId }),
    }),
  )
}

export async function setMessageFeedback(
  messageId: number,
  rating: "up" | "down" | null,
  comment = "",
): Promise<{ ok: boolean; feedback: { message_id: number; rating: "up" | "down" | null } }> {
  return readJson(
    await fetchWithTimeout("/api/messages/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message_id: messageId, rating, comment }),
    }),
  )
}

export interface HealthRow {
  level: "ok" | "warn" | "bad"
  kind: string
  message: string
  fix: string
  auto_fixable: boolean
}

export async function fetchDiagnostics(): Promise<{
  ok: boolean
  rows: HealthRow[]
  blocking: number
  warnings: number
}> {
  return readJson(await fetchWithTimeout("/api/diagnostics"))
}

export async function runSelfHeal(): Promise<{
  ok: boolean
  actions: Array<{ kind: string; message: string; applied: boolean; detail?: string; error?: string }>
  rows: HealthRow[]
  remaining: HealthRow[]
}> {
  return readJson(await fetchWithTimeout("/api/selfheal", { method: "POST" }))
}

export async function answerQuestion(answer: string, sessionId?: string): Promise<void> {
  await readJson(
    await fetchWithTimeout("/api/question/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sessionId ? { answer, session_id: sessionId } : { answer }),
    }),
  )
}

export async function respondApproval(
  decision: "allow" | "allow_always" | "deny",
  sessionId?: string,
  reason = "",
): Promise<void> {
  await readJson(
    await fetchWithTimeout("/api/approval", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        decision,
        ...(sessionId ? { session_id: sessionId } : {}),
        ...(decision === "deny" && reason.trim() ? { reason: reason.trim() } : {}),
      }),
    }),
  )
}

export async function setSessionApprovalMode(
  sessionId: string,
  mode: string,
): Promise<{ ok: boolean; approval: string; approval_base: string; approval_mode: string }> {
  return readJson(
    await fetchWithTimeout("/api/sessions/approval", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, mode }),
    }),
  )
}

export async function setSessionEffort(
  sessionId: string,
  mode: string,
): Promise<{ ok: boolean; effort_base: string; effort_mode: string }> {
  return readJson(
    await fetchWithTimeout("/api/sessions/effort", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, mode }),
    }),
  )
}

export async function listModelProfiles(): Promise<{ profiles: ModelProfile[] }> {
  return readJson(await fetchWithTimeout("/api/models"))
}

/** 后端唯一的 provider 预设表。前端不再维护第三份名单，只做展示与填充。 */
export interface ProviderPreset {
  id: string
  label: string
  label_en?: string
  provider: string
  base_url: string
  model: string
  api_key_env: string
  native?: boolean
  tier?: string
  note?: string
}

export async function fetchProviderPresets(): Promise<{ providers: string[]; presets: ProviderPreset[] }> {
  return readJson(await fetchWithTimeout("/api/providers/presets"))
}

export async function activateModelProfile(id: string): Promise<{ status: Status }> {
  return readJson(
    await fetchWithTimeout("/api/models/activate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    }),
  )
}

export interface ModelProfilePayload {
  id?: string
  name: string
  provider: string
  base_url: string
  model: string
  api_key?: string
  api_key_env?: string
  api_keys?: string[]
  fallback_models?: string[]
  small_model?: string
  inline_model?: string
  capabilities?: ModelCapabilities
}

export async function saveModelProfile(payload: ModelProfilePayload): Promise<{ ok: boolean; id: string }> {
  return readJson(
    await fetchWithTimeout("/api/models/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  )
}

export async function deleteModelProfile(id: string): Promise<{ ok: boolean }> {
  return readJson(
    await fetchWithTimeout("/api/models/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    }),
  )
}

export async function testModelProfile(id: string, rounds = 1): Promise<ProbeResult> {
  return readJson(
    await fetchWithTimeout(
      "/api/models/test",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, rounds }),
      },
      70000,
    ),
  )
}

export async function discoverModels(payload: {
  base_url: string
  api_key: string
}): Promise<ModelDiscoveryResult> {
  const res = await fetchWithTimeout(
    "/api/models/discover",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    45000,
  )
  if (!res.ok) {
    const text = await res.text()
    let detail = text
    try {
      detail = (JSON.parse(text) as { error?: string }).error || text
    } catch {
      /* non-JSON error body */
    }
    return {
      ok: false,
      error: detail || `HTTP ${res.status}`,
      base_url: payload.base_url,
      models: [],
      latency_ms: 0,
    }
  }
  return (await res.json()) as ModelDiscoveryResult
}

export async function fetchModelScoreboard(window = 200): Promise<ModelScoreboard | null> {
  try {
    const res = await fetchWithTimeout(`/api/models/scoreboard?window=${window}`, {}, 15000)
    if (!res.ok) return null
    return (await res.json()) as ModelScoreboard
  } catch {
    return null
  }
}

export async function autoSelectModels(payload: {
  base_url: string
  api_key: string
  max_candidates?: number
  include_all?: boolean
  max_fallbacks?: number
}): Promise<AutoSelectResult> {
  const res = await fetchWithTimeout(
    "/api/models/auto-select",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    100000,
  )
  if (!res.ok) {
    const text = await res.text()
    let detail = text
    try {
      detail = (JSON.parse(text) as { error?: string }).error || text
    } catch {
      /* non-JSON error body */
    }
    return {
      ok: false,
      error: detail || `HTTP ${res.status}`,
      base_url: payload.base_url,
      selected: null,
      candidates: [],
    }
  }
  return (await res.json()) as AutoSelectResult
}

export async function testConnection(payload: {
  base_url: string
  model: string
  api_key: string
  rounds?: number
}): Promise<ProbeResult> {
  const res = await fetchWithTimeout(
    "/api/test",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    // A probe performs a real streaming round-trip; the 30s default could cut a
    // slow endpoint off before it answers.
    120000,
  )
  if (!res.ok) {
    const text = await res.text()
    let detail = text
    try {
      detail = (JSON.parse(text) as { error?: string }).error || text
    } catch {
      /* non-JSON error body */
    }
    // Surface the failure as a ProbeResult so the UI shows it in place.
    return { ok: false, error: detail || `HTTP ${res.status}`, model: payload.model, base_url: payload.base_url, content: "", stream_content: "", rounds: 0, latency_ms: 0, details: [] }
  }
  return (await res.json()) as ProbeResult
}

export interface McpRegistryItem {
  name: string
  title: string
  title_en?: string
  description: string
  description_en?: string
  version: string
  repository_url: string
  transport: "stdio" | "remote" | "unknown"
  remote_url: string | null
  suggested_command: string | null
  suggested_args: string[]
  suggested_readonly_tools?: string[]
  suggested_allowed_tools?: string[]
  required_env: { name: string; required: boolean; secret: boolean }[]
  glama: { score: number; count: number; source: string } | null
  china: { verdict: "available" | "risk" | "unreachable"; reasons: string[] }
  /** 内置精选：不依赖 registry 网络，可直接一键加入。 */
  builtin?: boolean
}

export interface McpRegistryResult {
  items: McpRegistryItem[]
  source: "builtin" | "live" | "offline"
  error: string | null
  filtered_out: number
}

export async function searchMcpRegistry(
  query: string,
  includeUnavailable = false,
): Promise<McpRegistryResult> {
  const q = encodeURIComponent(query)
  const inc = includeUnavailable ? "1" : "0"
  return readJson<McpRegistryResult>(
    await fetchWithTimeout(`/api/mcp/registry/search?q=${q}&include_unavailable=${inc}`, undefined, 45000),
  )
}

export async function rollbackCheckpoint(checkpointId: number): Promise<{
  ok: boolean
  report: { checkpoint_id: number; label: string; files: { restored_files: number; snapshot_id: string }; removed_messages: number }
  status: Status
  messages: HistoryMessage[]
}> {
  return readJson(
    await fetchWithTimeout("/api/checkpoints/rollback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ checkpoint_id: checkpointId }),
    }),
  )
}

/* ------------------------------------------------------------------ */
/* P2 上下文合同：turn 级重放记录 + 双粒度时间机器                       */
/* ------------------------------------------------------------------ */

export interface ReplayTurnSummary {
  index: number
  prompt: string
  status?: string
  duration_ms?: number
  tools: number
  resumed?: boolean
  text_preview?: string
  usage?: { input_tokens?: number; output_tokens?: number; reasoning_tokens?: number; cache_read_tokens?: number; cache_write_tokens?: number; cost_usd?: number; source?: string }
  model?: string
  recorded_at?: number
}

export async function fetchReplays(): Promise<{ session_id: string; turns: ReplayTurnSummary[] }> {
  return readJson(await fetchWithTimeout("/api/replays"))
}

export interface TimelineMessageBrief {
  id: number
  role: string
  name?: string
  preview: string
  created_at: number
}

export async function fetchTimeline(): Promise<{
  session_id: string
  checkpoints: CheckpointRow[]
  messages: TimelineMessageBrief[]
}> {
  return readJson(await fetchWithTimeout("/api/timeline"))
}

export async function truncateFromMessage(
  messageId: number,
  restoreFiles = false,
): Promise<{
  ok: boolean
  status: Status
  messages: HistoryMessage[]
  files_restored?: boolean
  restore_reason?: string
  restore_counts?: Record<string, unknown>
}> {
  return readJson(
    await fetchWithTimeout("/api/messages/truncate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message_id: messageId, restore_files: restoreFiles }),
    }),
  )
}

/* ------------------------------------------------------------------ */
/* 治理：权限规则 / 审批档案写接口（user 层；project/local 只读）        */
/* ------------------------------------------------------------------ */

export interface PermissionRulePayload {
  action: "allow" | "prompt" | "deny"
  resource: string
  tool?: string
}

export async function savePermissionRules(
  rules: PermissionRulePayload[],
): Promise<{ ok: boolean; permission_rules: PermissionRulePayload[] }> {
  return readJson(
    await fetchWithTimeout("/api/permissions/rules", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scope: "user", rules }),
    }),
  )
}

export async function deletePermissionRule(index: number): Promise<{ ok: boolean; remaining: number }> {
  return readJson(
    await fetchWithTimeout("/api/permissions/rules/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scope: "user", index }),
    }),
  )
}

/* ------------------------------------------------------------------ */
/* 只读工具：文件查看 / 网页阅读（与 agent 工具共用同一套安全边界）      */
/* ------------------------------------------------------------------ */

export interface FsEntry {
  name: string
  type: "dir" | "file"
  size?: number
  mtime?: number
}

export async function fetchGitChanges(): Promise<{
  repo: boolean
  branch?: string
  entries: { code: string; path: string; old_path?: string }[]
  diff: string
  truncated?: boolean
  status_count?: number
}> {
  return readJson(await fetchWithTimeout("/api/git/changes"))
}

export async function fetchFsTree(path: string): Promise<{ path?: string; entries?: FsEntry[]; error?: string }> {
  return readJson(await fetchWithTimeout(`/api/fs/tree?path=${encodeURIComponent(path)}`))
}

/** 工作区图片预览直链（后端只放行栅格图，见 routes.py /api/fs/raw）。 */
export function fsRawUrl(path: string): string {
  return `/api/fs/raw?path=${encodeURIComponent(path)}`
}

export interface SessionSearchHit {
  id: string
  workdir?: string
  title?: string
  updated_at?: number
  match?: { kind: "title" | "content"; snippet: string }
}

/** 消息正文全文检索（FTS5 trigram，中文 2 字起可命中）。 */
export async function searchSessions(q: string, limit = 30): Promise<{ hits: SessionSearchHit[] }> {
  return readJson(await fetchWithTimeout(`/api/sessions/search?q=${encodeURIComponent(q)}&limit=${limit}`))
}

export async function fetchFsRead(
  path: string,
  offset = 0,
): Promise<{
  name?: string
  path?: string
  content?: string
  size?: number
  truncated?: boolean
  has_more?: boolean
  offset?: number
  next_offset?: number
  binary?: boolean
  error?: string
}> {
  const qs = new URLSearchParams({ path })
  if (offset > 0) qs.set("offset", String(offset))
  return readJson(await fetchWithTimeout(`/api/fs/read?${qs.toString()}`))
}

export interface PtyOpenInfo {
  tab_id: string
  cwd: string
  alive: boolean
  rows: number
  cols: number
}

export type BrowserLiveState = {
  active: boolean
  url?: string
  title?: string
  viewport?: { width?: number; height?: number }
  tabs?: number
  home?: string
  search_engine?: string
  search_url?: string
  revision?: number
  engine?: "chromium" | "chrome" | "msedge" | "firefox" | "webkit"
  profile?: string
  remote?: boolean
  configured_engine?: "chromium" | "chrome" | "msedge" | "firefox" | "webkit"
  configured_profile?: string
  configured_remote?: boolean
  headless?: boolean
  restart_required?: boolean
  error?: string
}

/** Sidebar live view state; does not start a browser when idle. */
export async function browserState(): Promise<BrowserLiveState> {
  return readJson(await fetchWithTimeout("/api/browser/state"))
}

export async function browserNavigate(url: string): Promise<{
  ok: boolean
  error?: string
  revision?: number
  url?: string
  title?: string
}> {
  return readJson(
    await fetchWithTimeout(
      "/api/browser/navigate",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      },
      90_000,
    ),
  )
}

export async function browserAction(
  action: "back" | "forward" | "reload" | "click" | "type" | "key",
  payload: { x?: number; y?: number; text?: string; key?: string } = {},
): Promise<{ ok: boolean; error?: string; revision?: number }> {
  return readJson(
    await fetchWithTimeout("/api/browser/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...payload }),
    }),
  )
}

/** Fetch a screenshot with the auth header (an <img src> cannot send it remotely). */
export async function browserShot(): Promise<string> {
  const res = await fetchWithTimeout("/api/browser/shot", { cache: "no-store" })
  if (res.status === 204) return ""
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const blob = await res.blob()
  return URL.createObjectURL(blob)
}

/** Close the shared browser so a failed install/CDP setup can be retried. */
export async function browserViewport(
  width: number,
  height: number,
): Promise<{ ok: boolean; error?: string; revision?: number }> {
  return readJson(
    await fetchWithTimeout("/api/browser/viewport", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ width, height }),
    }),
  )
}

export async function browserClose(): Promise<{ ok: boolean; closed: boolean; revision: number }> {
  return readJson(
    await fetchWithTimeout("/api/browser/close", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    }),
  )
}

export async function ptyOpen(tabId: string, cwd: string, rows: number, cols: number): Promise<PtyOpenInfo> {
  return readJson(
    await fetchWithTimeout("/api/pty/open", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tab_id: tabId, cwd, rows, cols }),
    }),
  )
}

export async function ptyWrite(tabId: string, data: string): Promise<{ ok: boolean }> {
  return readJson(
    await fetchWithTimeout("/api/pty/write", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tab_id: tabId, data }),
    }),
  )
}

export async function ptyResize(tabId: string, rows: number, cols: number): Promise<{ ok: boolean }> {
  return readJson(
    await fetchWithTimeout("/api/pty/resize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tab_id: tabId, rows, cols }),
    }),
  )
}

export async function ptyClose(tabId: string): Promise<{ ok: boolean }> {
  return readJson(
    await fetchWithTimeout("/api/pty/close", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tab_id: tabId }),
    }),
  )
}

/** PTY SSE has no fixed request deadline: it stays open for the shell's life. */
export async function openPtyStream(tabId: string, signal: AbortSignal): Promise<Response> {
  const headers = new Headers({ Accept: "text/event-stream" })
  const token = getRemoteToken()
  if (token) headers.set("X-Spark-Token", token)
  const res = await fetch(`/api/pty/stream?tab_id=${encodeURIComponent(tabId)}`, {
    headers,
    signal,
    cache: "no-store",
  })
  if (!res.ok) {
    const text = await res.text()
    let detail = text.slice(0, 180)
    try {
      detail = (JSON.parse(text) as { error?: string }).error || detail
    } catch {
      /* non-JSON proxy error */
    }
    const err = new Error(detail || `HTTP ${res.status}`) as Error & { status?: number }
    err.status = res.status
    throw err
  }
  return res
}

export async function streamChat(
  prompt: string,
  onEvent: (ev: ChatEvent) => void,
  signal?: AbortSignal,
  images: string[] = [],
  webSearch = true,
  attachments: ChatAttachment[] = [],
): Promise<void> {
  if (signal?.aborted) {
    throw new DOMException("Aborted", "AbortError")
  }

  // 不自动重发：POST /api/chat/stream 一到达服务器就开跑一回合，
  // 断线重发会重复执行同一 prompt（重复工具调用与计费）；失败由用户重发。
  let lastEventId: string | undefined

  {
    try {
      const headers: Record<string, string> = { "Content-Type": "application/json" }
      if (lastEventId) headers["Last-Event-ID"] = lastEventId
      const res = await fetchWithTimeout(
        "/api/chat/stream",
        {
          method: "POST",
          headers,
          body: JSON.stringify({ prompt, images, web_search: webSearch, attachments }),
          signal,
        },
        60000,
      )
      if (!res.ok || !res.body) {
        let msg = `HTTP ${res.status}`
        try {
          const data = await res.json()
          if (data.error) msg = data.error
        } catch {
          /* ignore */
        }
        throw new Error(msg)
      }
      const reader = res.body.getReader()
      // fetchWithTimeout() detaches the caller's abort listener once the
      // response headers arrive, so from here on nothing observes `signal`.
      // Without this hook, Stop only flipped a local flag while the server kept
      // running the turn (and its tools) until it finished on its own.
      const onAbort = () => {
        try {
          void reader.cancel()
        } catch {
          /* stream already closed */
        }
      }
      signal?.addEventListener("abort", onAbort, { once: true })
      try {
        const decoder = new TextDecoder()
        let buffer = ""
        for (;;) {
          const { done, value } = await reader.read()
          if (done) return
          buffer += decoder.decode(value, { stream: true })
          let idx: number
          while ((idx = buffer.indexOf("\n\n")) >= 0) {
            const frame = buffer.slice(0, idx)
            buffer = buffer.slice(idx + 2)
            for (const line of frame.split("\n")) {
              if (line.startsWith("id: ")) { lastEventId = line.slice(4).trim(); continue }
              if (!line.startsWith("data: ")) continue
              const payload = line.slice(6)
              if (!payload || payload === "[DONE]") continue
              try {
                onEvent(JSON.parse(payload) as ChatEvent)
              } catch {
                /* skip malformed frame */
              }
            }
          }
        }
      } finally {
        signal?.removeEventListener("abort", onAbort)
        try { reader.cancel() } catch { /* ignore */ }
      }
    } catch (e) {
      if (signal?.aborted || (e instanceof DOMException && e.name === "AbortError")) {
        throw e
      }
      useUiStore.getState().pushToast("toast.sendFailed", "error")
      throw e
    }
  }
}/** `!cmd` 内联 shell：直接在工作目录执行一条命令（不进对话历史）。 */
export async function runInlineShell(command: string): Promise<{
  ok: boolean
  result: {
    command: string
    exit_code: number
    stdout: string
    stderr: string
    truncated?: boolean
  }
}> {
  return readJson(
    await fetchWithTimeout("/api/shell", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command }),
    }),
  )
}/** 前端异常上报：服务端日志能看到浏览器里发生了什么。 */
export function reportClientError(payload: {
  kind: string
  message: string
  stack?: string
  where?: string
}): void {
  // fire-and-forget；上报失败绝不能影响页面本身（否则错误处理变成新错误源）
  try {
    void fetchWithTimeout("/api/debug/client_log", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }).catch(() => {})
  } catch {
    /* ignore */
  }
}
