// 本文件由 scripts/gen_api_types.py 生成，请勿手改。
// 事实来源：src/spark/web/api_spec.py → GET /api/openapi.json


export interface CheckpointRow {
  "id": number
  "label": string
  "message_id": number
  "created_at": number
  [key: string]: unknown
}

export interface CheckpointsResponse {
  "checkpoints": CheckpointRow[]
}

export interface HTTPValidationError {
  "detail"?: ValidationError[]
}

export interface MemoryItem {
  "id": number
  "content": string
  [key: string]: unknown
}

export interface MemoryResponse {
  "items": MemoryItem[]
  "search"?: (Record<string, unknown>)[]
  "stats"?: Record<string, unknown>
}

export interface ModelCapabilities {
  "reasoning_levels"?: ("low" | "medium" | "high")[]
  "default_reasoning"?: "low" | "medium" | "high"
  "native_tools"?: boolean
  "structured_output"?: "json" | "json_schema" | "tool" | "none"
  "context_window"?: number | null
}

export interface ModelProfile {
  "id": string
  "name": string
  "provider": string
  "base_url": string
  "model": string
  "api_key_env"?: string
  "has_api_key"?: boolean
  "api_keys_count"?: number
  "fallback_models"?: string[]
  "small_model"?: string
  "capabilities"?: ModelCapabilities
  "testable"?: boolean
  "active"?: boolean
}

export interface ModelsResponse {
  "profiles": ModelProfile[]
}

export interface SessionRow {
  "id": string
  "title"?: string
  "keywords"?: string[]
  "workdir"?: string
  "model"?: string
  "created_at"?: number | null
  "updated_at"?: number | null
}

export interface SessionSearchHit {
  "id": string
  "workdir": string
  "title": string
  "updated_at": number
  "match": Record<string, string>
}

export interface SessionSearchResponse {
  "hits"?: SessionSearchHit[]
}

export interface SessionsResponse {
  "sessions": SessionRow[]
  "current"?: string | null
}

export type StatusInfo = Record<string, unknown>

export interface ValidationError {
  "loc": (string | number)[]
  "msg": string
  "type": string
  "input"?: unknown
  "ctx"?: Record<string, unknown>
}

/** 端点 → 成功响应类型（operationId 来自 OpenAPI）。 */
export const API_ROUTES = {
  "_get_checkpoints_api_checkpoints_get": { method: "GET", path: "/api/checkpoints", response: null as unknown as CheckpointsResponse },
  "_get_config_api_config_get": { method: "GET", path: "/api/config", response: null as unknown as Record<string, unknown> },
  "_get_history_api_history_get": { method: "GET", path: "/api/history", response: null as unknown as (Record<string, unknown>)[] },
  "_get_memory_api_memory_get": { method: "GET", path: "/api/memory", response: null as unknown as MemoryResponse },
  "_get_models_api_models_get": { method: "GET", path: "/api/models", response: null as unknown as ModelsResponse },
  "_get_session_search_api_sessions_search_get": { method: "GET", path: "/api/sessions/search", response: null as unknown as SessionSearchResponse },
  "_get_sessions_api_sessions_get": { method: "GET", path: "/api/sessions", response: null as unknown as SessionsResponse },
  "_get_status_api_status_get": { method: "GET", path: "/api/status", response: null as unknown as StatusInfo },
} as const
