import type {
  ChatEvent,
  SessionEventsPage,
  SessionPending,
  Status,
  ProbeResult,
  SessionRow,
  HistoryMessage,
  FullConfig,
  SettingsPayload,
  ModelProfile,
  ProviderPreset,
  CostReport,
  WorkflowGraphState,
  ChatAttachment,
  GoalState,
} from "./types"
import { useUiStore } from "./store/uiStore"

const DEFAULT_TIMEOUT_MS = 30000
export const REMOTE_TOKEN_KEY = "spark-remote-token"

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
    return await fetch(url, { ...options, headers, signal: controller.signal })
  } finally {
    clearTimeout(timeoutId)
    // 关键：请求结束后移除监听，避免长生命周期 signal 上堆积回调（泄漏）
    options?.signal?.removeEventListener("abort", onCallerAbort)
  }
}

async function readJson<T>(res: Response): Promise<T> {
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
    const fromBody = (data as { error?: string } | null)?.error
    const err = new Error(fromBody || `HTTP ${res.status} ${text.slice(0, 120)}`.trim()) as Error & { status?: number }
    err.status = res.status
    throw err
  }
  return data as T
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

export async function createPairCode(): Promise<{ code: string; expires_at: number; ttl_sec: number }> {
  return readJson(await fetchWithTimeout("/api/pair/code", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }))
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

export type RemoteAuditEntry = {
  at: number
  actor_id: string
  actor_name: string
  action: string
  detail: string
  source: "device" | "local" | string
}

export async function fetchPairDevices(): Promise<{ devices: RemoteDevice[] }> {
  return readJson(await fetchWithTimeout("/api/pair/devices"))
}

export async function revokePairDevice(device_id: string): Promise<{ ok: boolean; devices: RemoteDevice[] }> {
  return readJson(await fetchWithTimeout("/api/pair/revoke", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ device_id }) }))
}

export async function grantRemoteAdmin(
  device_id: string,
  action: "grant" | "revoke",
): Promise<{ ok: boolean; device: RemoteDevice; devices: RemoteDevice[] }> {
  return readJson(
    await fetchWithTimeout("/api/remote/admin", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, device_id }),
    }),
  )
}

export async function fetchRemoteAudit(limit = 20): Promise<{ entries: RemoteAuditEntry[] }> {
  return readJson(await fetchWithTimeout(`/api/remote/audit?limit=${limit}`))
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

export type RemoteAccessStatus = {
  mode: "public" | "lan" | "local"
  public_url: string
  public_configured: boolean
  lan: { running: boolean; url: string }
  server: { host: string; port: number }
  devices: number
  reachable: boolean
  warning: string
}

export type RemoteLink = {
  url: string
  qr_data_url: string
  code: string
  expires_at: number
  ttl_sec: number
  mode: "public" | "lan"
  base_url: string
  lan_url: string
  device_ttl_sec: number
  status: RemoteAccessStatus
}

export async function fetchRemoteStatus(): Promise<RemoteAccessStatus> {
  return readJson(await fetchWithTimeout("/api/remote/status"))
}

export async function createRemoteLink(mode: "auto" | "public" | "lan" = "auto"): Promise<RemoteLink> {
  return readJson(
    await fetchWithTimeout("/api/remote/link", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    }),
  )
}

export async function stopRemoteAccess(): Promise<{ ok: boolean; status: RemoteAccessStatus }> {
  return readJson(
    await fetchWithTimeout("/api/remote/stop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    }),
  )
}

export type QueueTask = {
  id: string
  title: string
  prompt: string
  kind?: string
  options?: Record<string, unknown>
  status: string
  priority: number
  attempts: number
  session_id: string
  result: string
  error: string
  created_at: number
  started_at: number | null
  finished_at: number | null
}

export type QueueState = {
  paused: boolean
  counts: Record<string, number>
  tasks: QueueTask[]
}

export async function fetchQueue(): Promise<QueueState> {
  return readJson(await fetchWithTimeout("/api/queue"))
}

export async function queueAction(body: Record<string, unknown>): Promise<Record<string, unknown>> {
  return readJson(
    await fetchWithTimeout("/api/queue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  )
}

export type DeliveryRecord = {
  id: string
  session_id: string
  task_id: string
  title: string
  status: "review" | "accepted" | "rejected" | "rolled_back" | string
  summary: string
  workdir: string
  files: { code: string; path: string; old_path?: string }[]
  diff_summary?: { repo?: boolean; branch?: string; status_count?: number; truncated?: boolean }
  tests: { name?: string; command?: string; ok?: boolean; returncode?: number; output?: string; created_at?: number }[]
  approvals: { tool?: string; action?: string; created_at?: number }[]
  cost?: Record<string, number | string | null>
  checkpoint_id?: number | null
  metrics?: Record<string, unknown>
  privacy?: Record<string, unknown>
  created_at?: number
  updated_at?: number
}

export type WorkbenchSnapshot = {
  session_id: string
  workdir: string
  session: Record<string, unknown> | null
  queue: { paused: boolean; counts: Record<string, number> }
  tasks: Array<QueueTask & { delivery_id?: string | null; delivery_status?: string | null }>
  deliveries: DeliveryRecord[]
  review: DeliveryRecord[]
  changes: { repo?: boolean; branch?: string; status_count?: number; entries: { code: string; path: string; old_path?: string }[]; truncated?: boolean }
  checkpoints: Array<{ id: number; label: string; message_id: number; created_at: number }>
  metrics: Array<{ id: number; created_at: number; metrics: Record<string, unknown> }>
  privacy: Record<string, unknown>
  cost: Record<string, number | string | null>
}

export async function fetchWorkbench(): Promise<WorkbenchSnapshot> {
  return readJson(await fetchWithTimeout("/api/workbench"))
}

export async function createDelivery(body: Record<string, unknown> = {}): Promise<{ ok: boolean; delivery: DeliveryRecord }> {
  return readJson(
    await fetchWithTimeout("/api/deliveries", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  )
}

export async function updateDelivery(id: string, status: DeliveryRecord["status"]): Promise<{ ok: boolean; delivery: DeliveryRecord }> {
  return readJson(
    await fetchWithTimeout("/api/deliveries/update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, status }),
    }),
  )
}

export async function exportDelivery(id?: string): Promise<{ delivery: DeliveryRecord; markdown: string }> {
  return readJson(await fetchWithTimeout(`/api/deliveries/export${id ? `?id=${encodeURIComponent(id)}` : ""}`))
}

export interface CodeIndexStatus {
  built: boolean
  files: number
  chunks: number
  vectors: number
  built_at: number
  query?: string
  hits?: Array<{ path: string; start_line: number; end_line: number; symbol?: string; score: number; text: string }>
}

export async function fetchCodeIndex(q = ""): Promise<CodeIndexStatus> {
  return readJson(await fetchWithTimeout(`/api/code_index${q ? `?q=${encodeURIComponent(q)}` : ""}`))
}

export async function buildCodeIndex(): Promise<CodeIndexStatus & { ok: boolean }> {
  return readJson(
    await fetchWithTimeout("/api/code_index", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ force: true }),
    }),
  )
}


export interface InlineEditResult {
  ok: boolean
  mode?: string
  text?: string
  latency_ms?: number
  usage?: Record<string, unknown>
  model?: string
  base_sha256?: string | null
  error?: string
}

export async function generateInlineEdit(body: {
  path: string
  selected?: string
  prefix?: string
  suffix?: string
  instruction?: string
  mode?: "edit" | "nes"
  language?: string
}): Promise<InlineEditResult> {
  return readJson(
    await fetchWithTimeout("/api/inline_edit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  )
}

export async function applyInlineEdit(body: {
  path: string
  selected: string
  replacement: string
  base_sha256?: string | null
}): Promise<{ ok: boolean; changed?: boolean; diff?: string; error?: string }> {
  return readJson(
    await fetchWithTimeout("/api/inline_edit/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  )
}

export interface LocalModelInfo {
  id: string
  name: string
  params: string
  filename: string
  size_bytes: number
  size_mb: number
  context: number
  license: string
  languages: string
  languages_en?: string
  summary: string
  summary_en?: string
  strengths: string[]
  strengths_en?: string[]
  recommended: boolean
  note: string
  note_en?: string
  path: string
  installed: boolean
  active: boolean
  download?: {
    status: string
    bytes_done: number
    bytes_total: number
    percent: number
    speed_bps: number
    error: string
  } | null
}

export interface LocalModelsState {
  models: LocalModelInfo[]
  models_dir: string
}

export async function fetchLocalModels(): Promise<LocalModelsState> {
  return readJson(await fetchWithTimeout("/api/local-models"))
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


export async function downloadLocalModel(id: string): Promise<{ id: string; status: string }> {
  return readJson(
    await fetchWithTimeout("/api/local-models/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    }),
  )
}

export async function activateLocalModel(
  id: string,
): Promise<{ config: FullConfig; status: Status; model: LocalModelInfo }> {
  return readJson(
    await fetchWithTimeout("/api/local-models/activate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    }),
  )
}


export async function fetchConfig(): Promise<FullConfig> {
  return readJson<FullConfig>(await fetchWithTimeout("/api/config"))
}

export async function fetchProviderPresets(): Promise<{ presets: ProviderPreset[]; native: string[] }> {
  return readJson(await fetchWithTimeout("/api/provider-presets"))
}

export async function fetchWorkflowGraph(name = "latest.json"): Promise<WorkflowGraphState> {
  const res = await fetchWithTimeout(`/api/workflow/state?name=${encodeURIComponent(name)}`)
  if (!res.ok) throw new Error("no workflow state")
  return readJson<WorkflowGraphState>(res)
}

export async function fetchCostReport(): Promise<CostReport> {
  return readJson(await fetchWithTimeout("/api/cost"))
}

export async function fetchRoutingPreview(tier: string, task: string, budget: string): Promise<Record<string, unknown>> {
  return readJson(await fetchWithTimeout(`/api/routing/preview?tier=${encodeURIComponent(tier)}&task=${encodeURIComponent(task)}&budget=${encodeURIComponent(budget)}`))
}

export async function fetchAgentsMd(): Promise<{
  filename: string
  exists: boolean
  content: string
  chars: number
  max_fragment_chars: number
}> {
  return readJson(await fetchWithTimeout("/api/agents_md"))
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

export async function saveAgentsMd(
  content: string,
): Promise<{ ok: boolean; chars: number; max_fragment_chars: number }> {
  return readJson(
    await fetchWithTimeout("/api/agents_md", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    }),
  )
}

export interface MemoryItem {
  id: number
  type: string
  content: string
  importance: number
  status: string
  access_count: number
  created_at: number
  updated_at: number
  score?: number
}

export interface MemoryStats {
  active: number
  archived: number
  by_type: Record<string, number>
  embedding_available: boolean | null
  embedding_model: string
  capacity?: number
}

export async function fetchMemories(query: string): Promise<{
  items: MemoryItem[]
  search: MemoryItem[]
  stats: MemoryStats
}> {
  const url = query ? `/api/memory?q=${encodeURIComponent(query)}` : "/api/memory"
  return readJson(await fetchWithTimeout(url))
}

export async function memoryAdd(payload: {
  content: string
  type: string
  importance: number
}): Promise<{ ok: boolean; id: number; stats: MemoryStats }> {
  return readJson(
    await fetchWithTimeout("/api/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "add", ...payload }),
    }),
  )
}

export async function memoryDelete(id: number): Promise<{ ok: boolean; stats: MemoryStats }> {
  return readJson(
    await fetchWithTimeout("/api/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "delete", id }),
    }),
  )
}

export async function memoryOptimize(): Promise<{
  ok: boolean
  report: { consolidated_groups: number; archived: number; errors: string[] }
}> {
  return readJson(
    await fetchWithTimeout("/api/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "optimize" }),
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

export async function archiveSession(sessionId: string, archived = true): Promise<void> {
  await fetchWithTimeout("/api/sessions/archive", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, archived }),
  })
}

export interface SessionSearchHit {
  id: string
  workdir: string
  title: string
  updated_at: number
  match: { kind: "title" | "content"; snippet: string }
}

/** 会话全文检索：FTS5 trigram（中文子串友好），搜得到消息正文。 */
export async function searchSessions(q: string, limit = 20): Promise<{ hits: SessionSearchHit[] }> {
  const query = encodeURIComponent(q)
  return readJson(await fetchWithTimeout(`/api/sessions/search?q=${query}&limit=${limit}`))
}

export async function fetchHistory(): Promise<{ session_id: string; messages: HistoryMessage[]; goal?: GoalState | null }> {
  return readJson(await fetchWithTimeout("/api/history"))
}

export async function fetchSessionPending(sessionId: string): Promise<SessionPending> {
  return readJson(
    await fetchWithTimeout(`/api/sessions/${encodeURIComponent(sessionId)}/pending`),
  )
}

export async function fetchSessionEvents(
  sessionId: string,
  afterSeq = 0,
): Promise<SessionEventsPage> {
  return readJson(
    await fetchWithTimeout(
      `/api/sessions/${encodeURIComponent(sessionId)}/events?after_seq=${Math.max(0, afterSeq)}`,
    ),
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

export async function renameSession(sessionId: string, title: string): Promise<{ ok: boolean; status: Status }> {
  return readJson(
    await fetchWithTimeout("/api/sessions/rename", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, title }),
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
): Promise<void> {
  await readJson(
    await fetchWithTimeout("/api/approval", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sessionId ? { decision, session_id: sessionId } : { decision }),
    }),
  )
}

export async function listModelProfiles(): Promise<{ profiles: ModelProfile[] }> {
  return readJson(await fetchWithTimeout("/api/models"))
}

export async function saveModelProfile(payload: {
  id?: string
  name: string
  provider: string
  base_url: string
  model: string
  api_key?: string
  api_key_env?: string
}): Promise<{ ok: boolean; id: string }> {
  return readJson(
    await fetchWithTimeout("/api/models/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  )
}

export async function deleteModelProfile(id: string): Promise<void> {
  await readJson(
    await fetchWithTimeout("/api/models/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    }),
  )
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

export async function testConnection(payload: {
  base_url: string
  model: string
  api_key: string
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

/* ------------------------------------------------------------------ */
/* 内置终端（PTY）                                                     */
/* 架构说明：后端服务器基于标准库 http.server，不支持 WebSocket 升级，  */
/* 实时通道采用 SSE（GET 长连接逐帧推送），与 /api/chat/stream 同构。   */
/* ------------------------------------------------------------------ */

export interface PtyOpenInfo {
  tab_id: string
  cwd: string
  alive: boolean
  rows: number
  cols: number
}

export async function ptyOpen(tabId = "main", cwd?: string): Promise<PtyOpenInfo> {
  return readJson<PtyOpenInfo>(
    await fetchWithTimeout("/api/pty/open", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tab_id: tabId, cwd }),
    }),
  )
}

export async function ptyWrite(tabId: string, data: string): Promise<boolean> {
  const r = await readJson<{ ok: boolean }>(
    await fetchWithTimeout("/api/pty/write", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tab_id: tabId, data }),
    }),
  )
  return r.ok
}

export async function ptyResize(tabId: string, rows: number, cols: number): Promise<void> {
  await readJson(
    await fetchWithTimeout("/api/pty/resize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tab_id: tabId, rows, cols }),
    }),
  )
}

export async function ptyClose(tabId: string): Promise<void> {
  await readJson(
    await fetchWithTimeout("/api/pty/close", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tab_id: tabId }),
    }),
  )
}

export type PtyEvent =
  | { type: "pty_open"; tab_id: string; cwd: string }
  | { type: "pty_data"; data: string }
  | { type: "pty_exit"; tab_id: string }

/** 订阅 PTY 输出 SSE 流（GET 长连接）。返回的 Promise 仅在流结束时 resolve。 */
export async function streamPty(
  tabId: string,
  onEvent: (ev: PtyEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetchWithTimeout(
    `/api/pty/stream?tab_id=${encodeURIComponent(tabId)}`,
    { method: "GET", signal },
    120000,
  )
  if (!res.ok || !res.body) {
    throw new Error(`pty stream HTTP ${res.status}`)
  }
  const reader = res.body.getReader()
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
          if (!payload) continue
          try {
            onEvent(JSON.parse(payload) as PtyEvent)
          } catch {
            /* skip malformed frame */
          }
        }
      }
    }
  } finally {
    try { reader.cancel() } catch { /* ignore */ }
  }
}

/* ------------------------------------------------------------------ */
/* MCP registry 聚合搜索（P1-7）                                        */
/* ------------------------------------------------------------------ */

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
  /** Optional hints for built-in presets; live registry items omit them. */
  suggested_readonly_tools?: string[]
  suggested_allowed_tools?: string[]
  required_env: { name: string; required: boolean; secret: boolean }[]
  glama: { score: number; count: number; source: string } | null
  china: { verdict: "available" | "risk" | "unreachable"; reasons: string[] }
}

export interface McpRegistryResult {
  items: McpRegistryItem[]
  source: "live" | "offline"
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

export interface CheckpointRow {
  id: number
  label: string
  message_id: number
  created_at: number
}

export async function listCheckpoints(): Promise<{ checkpoints: CheckpointRow[] }> {
  return readJson(await fetchWithTimeout("/api/checkpoints"))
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

export interface ReplayToolCall {
  id: string
  name: string
  arguments: unknown
  ok?: boolean | null
  result?: unknown
}

export interface ReplayRecord {
  schema: string
  session_id: string
  model: string
  recorded_at: number
  turn: {
    index: number
    prompt: string
    resumed?: boolean
    duration_ms: number
    status: string
    error?: string | null
    usage?: ReplayTurnSummary["usage"]
    text: string
    reasoning?: string
    tool_calls: ReplayToolCall[]
    approvals?: { tool?: string; summary: string; decision?: string | null }[]
    compaction?: { before_tokens?: number; after_tokens?: number } | null
  }
}

export async function fetchReplays(): Promise<{ session_id: string; turns: ReplayTurnSummary[] }> {
  return readJson(await fetchWithTimeout("/api/replays"))
}

export async function fetchReplayTurn(index: number): Promise<ReplayRecord> {
  return readJson(await fetchWithTimeout(`/api/replays/turn?index=${index}`))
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

export async function saveApprovalProfile(payload: {
  id?: string
  name: string
  approval: string
  tools?: string[]
  system_prompt?: string
  model_profile_id?: string
}): Promise<{ ok: boolean; id: string }> {
  return readJson(
    await fetchWithTimeout("/api/approval_profiles/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  )
}

export async function deleteApprovalProfile(id: string): Promise<{ ok: boolean }> {
  return readJson(
    await fetchWithTimeout("/api/approval_profiles/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    }),
  )
}

export async function activateApprovalProfile(id: string): Promise<{ ok: boolean; status: Status }> {
  return readJson(
    await fetchWithTimeout("/api/approval_profiles/activate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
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

export async function fetchFsRead(
  path: string,
): Promise<{ name?: string; path?: string; content?: string; size?: number; truncated?: boolean; binary?: boolean; error?: string }> {
  return readJson(await fetchWithTimeout(`/api/fs/read?path=${encodeURIComponent(path)}`))
}

export async function browseUrl(
  url: string,
): Promise<{ title?: string; url?: string; content?: string; error?: string }> {
  return readJson(await fetchWithTimeout(`/api/browse?url=${encodeURIComponent(url)}`))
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
    await fetchWithTimeout("/api/browser/navigate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    }),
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
}

/* ------------------------------------------------------------------ */
/* 技能 / 提示词 / 插件 / 知识库                                        */
/* ------------------------------------------------------------------ */

export interface SkillItem {
  name: string
  description: string
  when_to_use: string
  path: string
  chars: number
}

export interface CommandItem {
  name: string
  description: string
  path: string
}

export async function skillsAction(body: Record<string, unknown>): Promise<Record<string, unknown>> {
  return readJson(
    await fetchWithTimeout("/api/skills", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  )
}

export async function promptsAction(body: Record<string, unknown>): Promise<{
  system_prompt?: string
  default_prompt?: string
  commands?: CommandItem[]
  ok?: boolean
  error?: string
}> {
  return readJson(
    await fetchWithTimeout("/api/prompts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  )
}

export interface PluginItem {
  name: string
  description: string
  path: string
  has_manifest: boolean
  entry: string
  version?: string
  enabled?: boolean
  permissions?: string[]
  tools?: number
  commands?: number
  hooks?: number
  error?: string
  legacy?: boolean
  signature_status?: string
  signature_error?: string
  publisher?: string
  key_id?: string
}

export async function fetchPlugins(): Promise<{
  items: PluginItem[]
  hooks: Array<Record<string, unknown>>
  plugins_dir: string
  require_signature?: boolean
}> {
  return readJson(
    await fetchWithTimeout("/api/plugins", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "list" }),
    }),
  )
}

export async function setPluginEnabled(name: string, enabled: boolean): Promise<{ ok: boolean; items?: PluginItem[] }> {
  return readJson(
    await fetchWithTimeout("/api/plugins", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: enabled ? "enable" : "disable", name }),
    }),
  )
}

export async function setPluginRequireSignature(required: boolean): Promise<{
  ok: boolean
  require_signature?: boolean
  items?: PluginItem[]
  error?: string
}> {
  return readJson(
    await fetchWithTimeout("/api/plugins", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "policy", require_signature: required }),
    }),
  )
}


export interface KnowledgeDoc {
  id: string
  name: string
  path: string
  size: number
  chunks: number
  added_at: number
}

export interface KnowledgeHit {
  doc_name: string
  index: number
  text: string
  score: number
}

export async function knowledgeAction(body: Record<string, unknown>): Promise<{
  items?: KnowledgeDoc[]
  added?: KnowledgeDoc[]
  errors?: string[]
  hits?: KnowledgeHit[]
  enabled?: boolean
  top_k?: number
  ok?: boolean
  error?: string
}> {
  return readJson(
    await fetchWithTimeout("/api/knowledge", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  )
}

/** Repo Wiki（`spark wiki` 的 Web 面）：生成 / 读取 / 清理本地项目文档。 */
export async function wikiAction(body: Record<string, unknown>): Promise<{
  exists?: boolean
  index_path?: string
  modules?: number
  out_dir?: string
  max_files?: number
  name?: string
  content?: string
  chars?: number
  truncated?: boolean
  ok?: boolean
  removed?: boolean
  built?: number
  cached?: number
  symbols?: number
  error?: string
}> {
  return readJson(
    await fetchWithTimeout("/api/wiki", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  )
}

/** `!cmd` 内联 shell：直接在工作目录执行一条命令（不进对话历史）。 */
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
}

/** 导入会话 JSON（导出文件原样回灌）。 */
export async function importSession(content: unknown): Promise<{
  ok: boolean
  session_id: string
  imported: number
  skipped: number
}> {
  return readJson(
    await fetchWithTimeout("/api/sessions/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    }),
  )
}

/** 生成单文件 HTML 分享（本地下载，无服务端上传）。 */
export async function exportSessionHtml(): Promise<{ ok: boolean; content: string }> {
  return exportSession("html")
}

/* ------------------------------------------------------------------ */
/* 定时任务（Automations）                                              */
/* ------------------------------------------------------------------ */

export interface AutomationRow {
  id: string
  name: string
  prompt: string
  cron: string
  enabled: boolean
  workdir: string
  created_at: number
  last_run: number
  next_run_at: number
  last_status: string
  last_session_id: string
  last_error: string
  skipped_count: number
}

export async function automationsAction(body: Record<string, unknown>): Promise<{
  ok?: boolean
  automation?: AutomationRow
  automations?: AutomationRow[]
  queued?: boolean
  hint?: string
}> {
  return readJson(
    await fetchWithTimeout("/api/automations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  )
}

export async function cronCheck(cron: string): Promise<{
  valid: boolean
  error?: string
  next_run_at?: number
  next_run_iso?: string
}> {
  return readJson(
    await fetchWithTimeout("/api/automations/cron_check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cron }),
    }),
  )
}

/* ------------------------------------------------------------------ */
/* 调试诊断                                                            */
/* ------------------------------------------------------------------ */

export interface DebugSnapshot {
  ok: boolean
  collected_ms: number
  env: {
    python: string
    platform: string
    cwd: string
    pid: number
    spark_home: string
    env_present: string[]
  }
  runtime: {
    loop_ready: boolean
    loop_session: string | null
    provider_class: string | null
    registry_tools: number
    mcp_servers: string[]
    mcp_errors: string[]
    sandbox_mode: string | null
    extra_roots_count: number
  }
  locks: { turn_locked: boolean | null; settings_locked: boolean | null }
  threads: { count: number; by_name: Record<string, number> }
  scheduler: { running: boolean; tick_sec: number | null }
  store: { available: boolean; sessions?: number; checkpoints_current?: number; automations?: number }
  busy: boolean
  features?: Record<string, boolean | number>
}

export async function fetchDebug(): Promise<DebugSnapshot> {
  return readJson(await fetchWithTimeout("/api/debug"))
}

/** 前端异常上报：服务端日志能看到浏览器里发生了什么。 */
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

export type PushSubscriptionRecord = {
  id: string
  device_id: string
  device_name: string
  events: string[]
  created_at: number
  last_success_at: number
}

export type PushStatus = {
  available: boolean
  public_key: string
  subscriptions: number
  devices: PushSubscriptionRecord[]
}

export async function fetchPushStatus(): Promise<PushStatus> {
  return readJson<PushStatus>(await fetchWithTimeout("/api/push/status"))
}

export async function subscribePush(subscription: PushSubscriptionJSON): Promise<{ status: PushStatus }> {
  return readJson(
    await fetchWithTimeout("/api/push/subscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subscription, events: ["approval"] }),
    }),
  )
}

export async function unsubscribePush(endpoint: string): Promise<{ status: PushStatus }> {
  return readJson(
    await fetchWithTimeout("/api/push/unsubscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ endpoint }),
    }),
  )
}

export async function testPush(): Promise<{ selected: number }> {
  return readJson(
    await fetchWithTimeout("/api/push/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    }),
  )
}
