export interface PendingApproval {
  summary: string
  diff?: string | null
  tool: string
  arguments: Record<string, unknown>
  tool_call_id: string
}

export interface PendingQuestion {
  question: string
  options: string[]
}

/** GET /api/sessions/{id}/pending：刷新/切会话后恢复挂起交互。 */
export interface SessionPending {
  session_id: string
  approval: PendingApproval | null
  question: PendingQuestion | null
  /** True while the runtime is executing a turn (survives a page reload). */
  busy?: boolean
  /** Monotonic SSE cursor of this session. */
  last_seq?: number
}/** Structured provider failure shown in chat and on the configuration banner. */
export interface ModelErrorInfo {
  code: string
  title: string
  message: string
  hint: string
  retryable?: boolean
  action?: "settings" | "retry" | "none"
  provider?: string
  model?: string
  endpoint?: string
  status_code?: number | null
  detail?: string
  params?: Record<string, string>
}

export type ReasoningLevel = "low" | "medium" | "high"
export type StructuredOutputMode = "json" | "json_schema" | "tool" | "none"

/** M1 model capability table shared by provider, context and UI. */
export interface ModelCapabilities {
  reasoning_levels: ReasoningLevel[]
  default_reasoning: ReasoningLevel
  native_tools: boolean
  structured_output: StructuredOutputMode
  context_window?: number | null
}

export interface ContextSegmentView {
  kind: string
  tokens: number
  limit?: number
  dropped?: number
  truncated?: number
}

export interface Status {
  session_id: string
  workdir: string
  role?: "admin" | "member" | string
  user?: { id: number; username: string; role: string; disabled?: boolean } | null
  sandbox_mode?: string
  approval_base?: string
  approval_mode?: string
  effort_base?: "low" | "medium" | "high"
  effort_mode?: "" | "low" | "medium" | "high"
  last_effort?: "low" | "medium" | "high" | ""
  last_effort_reason?: string
  env?: Record<string, string>
  display?: DisplayFlags
  model: string
  model_actual?: string
  model_fallback_from?: string | null
  provider: string
  capabilities?: ModelCapabilities
  approval: string
  base_url: string
  api_key_masked: string
  has_api_key: boolean
  mcp_servers?: string[]
  mcp_errors?: string[]
  context?: {
    used: number
    limit: number
    percent: number
    window?: number
    usable?: number
    output_reserve?: number
    tool_tokens?: number
    compact_at?: number
    input_limit?: number
    tool_count?: number
    tool_total?: number
    segments?: ContextSegmentView[]
    dropped?: string[]
    overflow?: boolean
  }
  plan?: PlanStep[]
  /** True when the configured provider degraded to the scripted mock. */
  demo_mode?: boolean
  demo_reason?: string
  session_tokens?: {
    input_tokens: number
    output_tokens: number
    reasoning_tokens: number
    cache_read_tokens?: number
    cache_write_tokens?: number
    cache_hit_rate?: number
    cache_savings_tokens?: number
    total_tokens: number
    calls: number
    priced_calls?: number
    cost_usd: number | null
  }
  session_cost?: {
    spent_usd: number | null
    budget_usd: number | null
    remaining_usd: number | null
    by_model: CostBreakdownRow[]
    by_profile?: ProfileBreakdownRow[]
  }
  model_runtime?: ModelRuntime
  routing?: Record<string, unknown>
  /** Configuration check computed before the next turn. */
  model_status?: { ready: boolean; issue?: ModelErrorInfo | null }
  /** Last failed turn, persisted so reload still explains what happened. */
  last_error?: ModelErrorInfo | null
}

export interface DisplayFlags {
  show_thinking: boolean
  show_tools: boolean
  show_plan: boolean
  show_context: boolean
  show_keywords: boolean
  show_notices: boolean
}

export interface PlanStep {
  title: string
  status: "pending" | "in_progress" | "completed"
}

export interface McpServer {
  name: string
  command: string
  args: string[]
  env?: Record<string, string>
  readonly_tools: string[]
  transport?: "stdio" | "sse" | "streamable_http"
  allowed_tools?: string[]
  max_calls_per_minute?: number
  failure_threshold?: number
  cooldown_sec?: number
  http?: { url: string; headers: Record<string, string>; timeout_sec: number } | null
}

export interface FullConfig {
  workdir: string
  provider: {
    name: string
    base_url: string
    model: string
    api_key_env: string
    api_key_masked: string
    has_api_key: boolean
    api_keys: string[]
    api_keys_count: number
    fallback_models: string[]
    small_model: string
    inline_model: string
    capabilities?: ModelCapabilities
  }
  agent: {
    approval: string
    sandbox_mode: string
    protected_paths: string[]
    shell_timeout_sec: number
    max_tool_rounds: number
    goal_auto_turns?: number
    queue_daily_limit?: number
    queue_daily_cost_usd?: number
    queue_task_timeout_sec?: number
    queue_workers?: number
    tool_preset?: "full" | "coding"
    max_repeat_calls: number
    max_turn_tokens: number
    max_session_cost_usd: number
    max_output_chars: number
    browser_engine?: "chromium" | "chrome" | "msedge" | "firefox" | "webkit"
    browser_profile?: string
    browser_cdp_endpoint?: string
    browser_headless?: boolean
    browser_site_rules?: string[]
    effort: "low" | "medium" | "high"
    show_thinking: boolean
    show_tools: boolean
    show_plan: boolean
    show_context: boolean
    show_keywords: boolean
    show_notices: boolean
    system_prompt: string
    auto_review?: boolean
    network_access?: boolean
    format_on_write?: boolean
    extra_dirs?: string[]
  }
  context: {
    agents_md: string
    max_fragment_chars: number
    history_budget_chars: number
    max_context_tokens?: number
    compact_threshold?: number
    keep_recent_messages?: number
    repo_map_enabled?: boolean
    repo_map_max_chars?: number
    knowledge_enabled?: boolean
    knowledge_top_k?: number
    knowledge_max_chars?: number
  }
  mcp_servers: McpServer[]
  mcp_errors: string[]
  mcp_status?: {
    name: string
    connected: boolean
    tools: number
    runtime?: {
      calls?: number
      failures?: number
      denied?: number
      calls_last_minute?: number
      quota_per_minute?: number
      circuit_open?: boolean
      retry_after_sec?: number
      last_error?: string
    }
  }[]
  mcp_boot?: { last_ms: number | null; p50_ms: number | null; p95_ms: number | null; samples: number }
  /** 钩子改由 /api/hooks 独立保存；这里保留可选键兼容旧调用方。 */
  hooks?: HookEntry[]
  memory?: {
    enabled: boolean
    top_k: number
    capacity: number
    retention_days?: number
    procedure_enabled?: boolean
    embedding_model: string
    auto_extract: boolean
    embedding_enabled?: boolean
    embedding_base_url?: string
    /** Masked echo only; the raw key never leaves the backend. */
    embedding_api_key_masked?: string
    has_embedding_api_key?: boolean
    rerank_model?: string
  }
  replay?: { enabled: boolean }
  updater?: { mode: "notify" | "off" }
  permission_rules?: PermissionRule[]
  approval_profiles?: ApprovalProfile[]
  active_approval_profile_id?: string
  env_probe?: Array<{ name: string; path: string; version: string }>
}

export interface MemoryEntry {
  id: number
  content: string
  type?: string
  scope?: string
  importance?: number
  status?: string
  updated_at?: number
}

export interface MemoryList {
  items: MemoryEntry[]
  stats?: Record<string, unknown>
  scope?: string
  current_scope?: string
  global_scope?: string
}

export interface PermissionRule {
  action: "allow" | "prompt" | "deny"
  resource: string
  tool?: string
}

export interface ApprovalProfile {
  id: string
  name: string
  approval: string
  tools?: string[]
  system_prompt?: string
}

export interface HookEntry {
  event: string
  command: string
  args: string[]
  name: string
  timeout_sec: number
  /** Optional until the hook API exposes it; omitted values keep the stored default. */
  on_deny?: "warn" | "block"
}

export interface SettingsPayload {
  provider: {
    name: string
    base_url: string
    model: string
    api_key?: string
    api_keys?: string[]
    fallback_models?: string[]
    small_model?: string
    inline_model?: string
    /** Only sent when the backend exposes it in /api/config. */
    api_key_env?: string
  }
  agent: {
    approval: string
    sandbox_mode: string
    protected_paths: string[]
    shell_timeout_sec: number
    max_tool_rounds: number
    goal_auto_turns?: number
    queue_daily_limit?: number
    queue_daily_cost_usd?: number
    queue_task_timeout_sec?: number
    queue_workers?: number
    tool_preset?: "full" | "coding"
    max_repeat_calls?: number
    max_turn_tokens?: number
    max_session_cost_usd?: number
    max_output_chars: number
    browser_engine?: "chromium" | "chrome" | "msedge" | "firefox" | "webkit"
    browser_profile?: string
    browser_cdp_endpoint?: string
    browser_headless?: boolean
    browser_site_rules?: string[]
    show_thinking?: boolean
    show_tools?: boolean
    show_plan?: boolean
    show_context?: boolean
    show_keywords?: boolean
    show_notices?: boolean
    effort?: "low" | "medium" | "high"
    system_prompt?: string
    auto_review?: boolean
    network_access?: boolean
    format_on_write?: boolean
  }
  context?: {
    compact_threshold?: number
    max_context_tokens?: number
    keep_recent_messages?: number
    history_budget_chars?: number
    max_fragment_chars?: number
    repo_map_enabled?: boolean
    repo_map_max_chars?: number
    knowledge_enabled?: boolean
    knowledge_top_k?: number
    knowledge_max_chars?: number
    agents_md?: string
  }
  memory?: {
    enabled?: boolean
    top_k?: number
    capacity?: number
    retention_days?: number
    procedure_enabled?: boolean
    embedding_model?: string
    auto_extract?: boolean
    embedding_enabled?: boolean
    embedding_base_url?: string
    /** Empty string = keep the stored key. */
    embedding_api_key?: string
    rerank_model?: string
  }
  mcp_servers?: McpServer[]
  hooks?: HookEntry[]
  replay?: { enabled?: boolean }
  updater?: { mode?: "notify" | "off" }
}

export interface ToolCall {
  id: string
  name: string
  arguments: unknown
}

export interface ChatEnvelope {
  /** Protocol version; 1 for the current backend. */
  v?: number
  session_id?: string
  turn_id?: string
  /** Monotonic within one turn/stream; also used as the SSE `id:`. */
  seq?: number
}

export type ChatEvent = ChatEnvelope &
  (
  | { type: "text_delta"; text: string }
  | { type: "reasoning_delta"; text: string }
  | { type: "tool_start"; tool: ToolCall; data?: { subtask_index?: number } }
  | { type: "subtask_start"; data: { index: number; prompt: string; total: number; agent?: string; team_id?: string } }
  | { type: "subtask_end"; text?: string; data: { index: number; summary: string; agent?: string; team_id?: string } }
  | { type: "subtask_progress"; data: { index: number; phase: "thinking" | "answering"; chars: number } }
  | { type: "subtask_retry"; text?: string; data?: { index?: number; attempt?: number; from_model?: string; to_model?: string; reason?: string; error_code?: string } }
  | { type: "subtask_trace"; data: { index: number; thinking_chars: number; answer_chars: number; tools: number } }
  | { type: "team_start"; data: { team_id: string; goal: string; mode: "parallel" | "sequential"; members: { index: number; agent: string; brief: string }[] } }
  | { type: "team_end"; data: { team_id: string; mode: "parallel" | "sequential"; members: { index: number; agent: string; ok: boolean }[]; ledger: string; errors: string[] } }
  | { type: "review"; data: { verdict: string; reason?: string; degraded?: boolean } }
  | { type: "question"; data: { question: string; options: string[]; tool_id: string } }
  | { type: "tool_end"; tool: ToolCall; ok: boolean; result: unknown; approval_action?: string; data?: { subtask_index?: number } }
  | { type: "approval_needed"; approval: ApprovalInfo; tool: ToolCall }
  | { type: "approval_changed"; data: { approval: string; base: string; mode: "plan" | "build"; label?: string } }
  | { type: "side_answer"; data: { question: string; answer: string; model: string; ok: boolean } }
  | { type: "goal_status"; data: { goal?: GoalState | null; label?: string } }
  | { type: "goal_auto_continue"; data: { turn: number; max: number; goal?: { id?: string; objective?: string } } }
  | { type: "compaction"; data: { before_tokens?: number; after_tokens?: number; limit?: number; summarized_messages?: number; usage?: ContextUsage } }
  | { type: "context"; data: { usage: ContextUsage } }
  | { type: "metrics"; data: Record<string, unknown> }
  | { type: "plan"; data: { steps: PlanStep[] } }
  | { type: "turn_end"; text?: string }
  | { type: "turn_error"; text?: string; data?: { error?: ModelErrorInfo } }
  | { type: "done" }
  )

/** Goal 长程模式的目标状态（/goal 设立，goal_update 工具回报） */
export interface GoalState {
  id: string
  objective: string
  status: "active" | "done" | "cancelled"
  checklist: { item: string; done: boolean; evidence?: string }[]
  note?: string
}

export interface ContextUsage {
  used: number
  limit: number
  percent: number
}

export interface ProbeResult {
  ok: boolean
  error?: string
  base_url?: string
  model?: string
  latency_ms?: number
  rounds?: number
  content?: string
  stream_content?: string
  details?: string[]
}

export interface DiscoveredModel {
  id: string
  name?: string
  owned_by?: string
  context_length?: number | null
  max_output_tokens?: number | null
  created?: number | null
}

export interface AutoModelCandidate {
  id: string
  ok: boolean
  latency_ms?: number
  error?: string
}

export interface AutoSelectResult {
  ok: boolean
  base_url?: string
  selected?: string | null
  fallback_models?: string[]
  candidates?: AutoModelCandidate[]
  error?: string
  needs_api_key?: boolean
}

export interface ModelScoreRow {
  model: string
  provider: string
  samples: number
  ttft_samples: number
  ttft_p50_ms: number | null
  ttft_p95_ms: number | null
  latency_p50_ms: number | null
  latency_p95_ms: number | null
  avg_total_tokens: number | null
  cost_usd: number | null
  priced_calls: number
}

export interface ModelScoreboard {
  version: number
  window_per_model: number
  calls: number
  models: ModelScoreRow[]
}

export interface ModelDiscoveryResult {
  ok: boolean
  error?: string
  base_url?: string
  models: DiscoveredModel[]
  latency_ms?: number
  details?: string[]
  needs_api_key?: boolean
}

export interface SessionRow {
  id: string
  title: string
  keywords?: string | null
  workdir: string
  model: string
  model_profile_id?: string
  created_at: number
  updated_at: number
  /** 0/undefined = active; epoch seconds = archived. */
  archived_at?: number
  /** 0/undefined = not pinned; epoch seconds = pinned at. */
  pinned_at?: number
  /** True while a runtime is actively working on this session. */
  busy?: boolean
}

export interface ChatAttachment {
  name: string
  /** 文本附件正文；二进制附件为空。 */
  content?: string
  /** 二进制附件 base64（不含 data: 前缀）。 */
  data?: string
  mime?: string
  size?: number
  /** 前端展示用：pdf/docx/xlsx/pptx/binary/text。 */
  kind?: string
}

export interface HistoryMessage {
  role: "user" | "assistant" | "tool"
  content: string
  name?: string
  images?: string[]
  /** 用户消息附件文件名（正文已在服务端剥离）。 */
  attachments?: string[]
  /** Database row id; present when the backend could align rows with history. */
  id?: number
  tool_call_id?: string
  /** Present when an assistant turn only requested tools (no text). */
  tool_calls?: Array<{ id: string; name: string; arguments: unknown }>
  /** 历史回填的赞/踩状态。 */
  feedback?: "up" | "down"
}

export interface ApprovalInfo {
  summary: string
  diff?: string | null
  id?: string
  /** Tool name that requested approval (present on approval_needed). */
  tool?: string
  /** Exact arguments the tool will run with. */
  arguments?: Record<string, unknown>
}

export interface ProfileBreakdownRow {
  profile_id: string
  calls: number
  input_tokens: number
  output_tokens: number
  reasoning_tokens: number
  cache_read_tokens: number
  cache_write_tokens: number
  total_tokens: number
  cost_usd: number | null
  avg_latency_ms: number
  max_latency_ms: number
  p95_latency_ms: number
}

export interface ModelCallReceipt {
  model?: string
  effort?: "low" | "medium" | "high"
  effort_reason?: string
  provider?: string
  profile_id?: string
  configured_model?: string
  actual_model?: string
  fallback_from?: string
  key_slot?: number
  key_pool_size?: number
  latency_ms?: number
  input_tokens?: number
  output_tokens?: number
  reasoning_tokens?: number
  total_tokens?: number
  cost_usd?: number | null
  created_at?: number
  at?: number
  error?: string
}

export interface ModelRuntime {
  profile_id: string
  profile_name: string
  configured_model: string
  actual_model: string
  fallback_from?: string | null
  capabilities?: ModelCapabilities
  key_pool_size: number
  last_key_slot: number
  session_profile_id: string
  session_profile_name: string
  profile_drift: boolean
  last_call?: ModelCallReceipt | null
  last_call_persisted?: ModelCallReceipt | null
}

export interface CostBreakdownRow {
  model: string
  provider: string
  calls: number
  input_tokens: number
  output_tokens: number
  reasoning_tokens: number
  cache_read_tokens: number
  cache_write_tokens: number
  total_tokens: number
  cost_usd: number | null
}

export interface ModelProfile {
  id: string
  name: string
  provider: string
  base_url: string
  model: string
  api_key_env?: string
  has_api_key: boolean
  api_keys_count?: number
  fallback_models?: string[]
  small_model?: string
  capabilities?: ModelCapabilities
  testable?: boolean
  active: boolean
}
/** 知识库：用户显式导入项目文档后的索引条目（/api/knowledge list/add/delete）。 */
export interface KnowledgeDoc {
  id: string
  name: string
  path: string
  size: number
  chunks: number
  added_at: number
}

/** 知识库检索命中块；score 为 BM25/向量混合后的排序分。 */
export interface KnowledgeHit {
  doc_name: string
  index: number
  text: string
  score: number
}
