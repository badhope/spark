import { fetchWithTimeout } from "./api"
import type { TranslationKey } from "./i18n"

/** One audit line; fields vary by kind (all values are already redacted server-side). */
export interface AuditEntry {
  ts: string
  epoch?: number
  kind: string
  [key: string]: unknown
}

export interface AuditPage {
  ok: true
  enabled: boolean
  limit: number
  items: AuditEntry[]
}

export const AUDIT_KIND_LABEL: Record<string, TranslationKey> = {
  tool_denied: "audit.kind.toolDenied",
  approval_denied: "audit.kind.approvalDenied",
  sandbox_blocked: "audit.kind.sandboxBlocked",
  hook_blocked: "audit.kind.hookBlocked",
  question_dismissed: "audit.kind.questionDismissed",
  config_recovered: "audit.kind.configRecovered",
  selfheal_applied: "audit.kind.selfhealApplied",
  permission_rules_written: "audit.kind.permissionRules",
  approval_profile_written: "audit.kind.approvalProfileWritten",
  approval_profile_deleted: "audit.kind.approvalProfileDeleted",
  approval_profile_activated: "audit.kind.approvalProfileActivated",
  review_blocked: "audit.kind.reviewBlocked",
  mcp_server_started: "audit.kind.mcpStarted",
  mcp_server_failed: "audit.kind.mcpFailed",
  mcp_settings_changed: "audit.kind.mcpSettings",
  mcp_tool_called: "audit.kind.mcpCalled",
  mcp_tool_denied: "audit.kind.mcpDenied",
  hooks_changed: "audit.kind.hooksChanged",
}

async function readAuditResponse<T>(res: Response): Promise<T> {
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

export async function fetchAudit(limit = 200): Promise<AuditPage> {
  const qs = new URLSearchParams({ limit: String(limit) })
  return readAuditResponse<AuditPage>(await fetchWithTimeout(`/api/audit?${qs.toString()}`))
}
