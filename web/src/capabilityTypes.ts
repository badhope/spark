/** 只读能力注册表：后端 /api/capabilities 的脱敏视图。 */
export type CapabilityKind = "tool" | "skill" | "mcp"

export interface CapabilityItem {
  id: string
  kind: CapabilityKind
  name: string
  summary: string
  enabled: boolean
  scope: string
  source: string
  status: string
  config?: {
    parameters?: string[]
    parameter_count?: number
    transport?: string
    tool_count?: number
    readonly_tools?: number
    allowed_tools?: number
  }
  triggers?: string[]
  error?: { code: string; message: string }
}

export interface CapabilityRegistry {
  version: number
  generated_at: string
  counts: Record<CapabilityKind, number>
  items: CapabilityItem[]
}
